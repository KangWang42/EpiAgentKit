#!/usr/bin/env python3
"""Validate structure, editorial styling, and portability of an SVG diagram."""

from __future__ import annotations

import argparse
import math
import re
import statistics
import struct
import sys
import unicodedata
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path


SEMANTIC_CATEGORIES = {
    "biology",
    "exposure",
    "covariate",
    "risk",
    "outcome",
    "nonlinear",
}
TONES = {"primary", "secondary", "accent", "critical", "neutral"}
FLOW_NODE_ROLES = {"flow-main", "flow-exclusion", "flow-terminal", "flow-note"}
COLOR_RE = re.compile(r"#[0-9A-Fa-f]{3,8}\b")
NUMBER_RE = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?")
PATH_TOKEN_RE = re.compile(r"[A-Za-z]|[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?")
SEMANTIC_NODE_ROLES = {
    "card",
    "nested-layer",
    "flow-main",
    "flow-exclusion",
    "flow-terminal",
    "flow-note",
}
BOX_ROLES = FLOW_NODE_ROLES | {"card", "flow-stage"}
GEOMETRY_TOLERANCE = 1e-6
# Both limits are multiples of font size, so they hold at any canvas scale.
MIN_TEXT_PADDING_EM = 0.4
MIN_NODE_GAP_EM = 0.75
# Advance widths of Arial and Times New Roman for ASCII 32 to 126, in 1/1000 em.
SANS_WIDTHS = (
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
)
SERIF_WIDTHS = (
    250, 333, 408, 500, 500, 833, 778, 180, 333, 333, 500, 564, 250, 333, 250, 278,
    500, 500, 500, 500, 500, 500, 500, 500, 500, 500, 278, 278, 564, 564, 564, 444,
    921, 722, 667, 667, 722, 611, 556, 722, 722, 333, 389, 722, 611, 889, 722, 722,
    556, 722, 667, 556, 611, 722, 722, 944, 722, 722, 611, 333, 278, 333, 469, 500,
    333, 444, 500, 444, 500, 444, 333, 500, 500, 278, 278, 500, 278, 778, 500, 500,
    500, 500, 333, 389, 278, 500, 500, 722, 500, 500, 444, 480, 200, 480, 541,
)


Box = tuple[float, float, float, float]


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_viewbox(root: ET.Element) -> tuple[float, float, float, float]:
    raw = root.get("viewBox")
    if not raw:
        raise ValueError("root <svg> must define viewBox")
    values = [float(value) for value in re.split(r"[\s,]+", raw.strip())]
    if len(values) != 4 or values[2] <= 0 or values[3] <= 0:
        raise ValueError(f"invalid viewBox: {raw!r}")
    return values[0], values[1], values[2], values[3]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg", type=Path)
    parser.add_argument("--profile", choices=("editorial", "journal-flow"))
    parser.add_argument("--purpose", choices=("ppt", "paper", "report"))
    parser.add_argument("--expected-ratio", type=float)
    parser.add_argument("--ratio-tolerance", type=float, default=0.03)
    parser.add_argument("--require-text", action="append", default=[])
    parser.add_argument("--forbid-text", action="append", default=[])
    parser.add_argument("--require-node", action="append", default=[])
    parser.add_argument("--require-edge", action="append", default=[])
    parser.add_argument("--require-semantic-graph", action="store_true")
    parser.add_argument("--single-title", action="store_true")
    parser.add_argument("--max-circles", type=int)
    parser.add_argument("--min-font-size", type=float)
    parser.add_argument("--max-semantic-categories", type=int)
    parser.add_argument("--allow-gradient", action="store_true")
    parser.add_argument("--allow-filter", action="store_true")
    parser.add_argument("--allow-image", action="store_true")
    parser.add_argument("--allow-diagonal-connectors", action="store_true")
    parser.add_argument("--preview-png", type=Path)
    parser.add_argument("--target-width-mm", type=float)
    parser.add_argument("--target-ppi", type=float)
    parser.add_argument("--dpi-tolerance", type=float, default=2.0)
    return parser.parse_args()


def parse_required_edge(raw: str) -> tuple[str, str]:
    if raw.count("->") != 1:
        raise ValueError(f"required edge must use SOURCE->TARGET: {raw!r}")
    source, target = (value.strip() for value in raw.split("->", 1))
    if not source or not target:
        raise ValueError(f"required edge must use non-empty SOURCE->TARGET: {raw!r}")
    return source, target


def parse_png(path: Path) -> tuple[int, int, float | None, float | None]:
    signature = b"\x89PNG\r\n\x1a\n"
    with path.open("rb") as handle:
        if handle.read(8) != signature:
            raise ValueError(f"preview is not a PNG file: {path}")
        width = height = None
        dpi_x = dpi_y = None
        while True:
            raw_length = handle.read(4)
            if not raw_length:
                break
            if len(raw_length) != 4:
                raise ValueError(f"truncated PNG chunk header: {path}")
            length = struct.unpack(">I", raw_length)[0]
            chunk_type = handle.read(4)
            data = handle.read(length)
            crc = handle.read(4)
            if len(chunk_type) != 4 or len(data) != length or len(crc) != 4:
                raise ValueError(f"truncated PNG chunk: {path}")
            if chunk_type == b"IHDR":
                if length != 13:
                    raise ValueError(f"invalid PNG IHDR: {path}")
                width, height = struct.unpack(">II", data[:8])
            elif chunk_type == b"pHYs" and length == 9:
                pixels_x, pixels_y, unit = struct.unpack(">IIB", data)
                if unit == 1:
                    dpi_x = pixels_x * 0.0254
                    dpi_y = pixels_y * 0.0254
            elif chunk_type == b"IEND":
                break
    if width is None or height is None or width <= 0 or height <= 0:
        raise ValueError(f"PNG lacks a valid IHDR: {path}")
    return width, height, dpi_x, dpi_y


def style_map(element: ET.Element) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in (element.get("style") or "").split(";"):
        if ":" not in item:
            continue
        key, value = item.split(":", 1)
        result[key.strip()] = value.strip()
    return result


def prop(element: ET.Element, name: str) -> str | None:
    return element.get(name) or style_map(element).get(name)


def number(value: str | None) -> float | None:
    if value is None:
        return None
    match = NUMBER_RE.search(value)
    return float(match.group()) if match else None


def color(value: str | None) -> str | None:
    if value is None:
        return None
    match = COLOR_RE.fullmatch(value.strip())
    if not match or len(match.group()) != 7:
        return None
    return match.group().upper()


def element_label(element: ET.Element) -> str:
    identifier = element.get("id")
    role = element.get("data-role")
    suffix = identifier or role or "unnamed"
    return f"<{local_name(element.tag)}> {suffix}"


def point_pairs(raw: str) -> list[tuple[float, float]] | None:
    values = [float(value) for value in NUMBER_RE.findall(raw)]
    if len(values) < 4 or len(values) % 2:
        return None
    return list(zip(values[0::2], values[1::2]))


def orthogonal_points(points: list[tuple[float, float]]) -> bool:
    return all(
        abs(x1 - x2) < 1e-9 or abs(y1 - y2) < 1e-9
        for (x1, y1), (x2, y2) in zip(points, points[1:])
    )


def orthogonal_path(raw: str) -> bool:
    tokens = PATH_TOKEN_RE.findall(raw)
    if not tokens:
        return False
    index = 0
    command = ""
    current: tuple[float, float] | None = None
    start: tuple[float, float] | None = None
    while index < len(tokens):
        token = tokens[index]
        if token.isalpha():
            command = token
            index += 1
            if command not in {"M", "L", "H", "V"}:
                return False
        if not command:
            return False
        try:
            if command in {"M", "L"}:
                x = float(tokens[index])
                y = float(tokens[index + 1])
                index += 2
                point = (x, y)
                if command == "M":
                    current = point
                    start = point
                    command = "L"
                else:
                    if current is None or not orthogonal_points([current, point]):
                        return False
                    current = point
            elif command == "H":
                x = float(tokens[index])
                index += 1
                if current is None:
                    return False
                current = (x, current[1])
            elif command == "V":
                y = float(tokens[index])
                index += 1
                if current is None:
                    return False
                current = (current[0], y)
        except (IndexError, ValueError):
            return False
    return current is not None and start is not None


def connector_is_orthogonal(element: ET.Element) -> bool:
    name = local_name(element.tag)
    if name == "line":
        x1, y1 = number(element.get("x1")), number(element.get("y1"))
        x2, y2 = number(element.get("x2")), number(element.get("y2"))
        return None not in {x1, y1, x2, y2} and (
            abs(x1 - x2) < 1e-9 or abs(y1 - y2) < 1e-9
        )
    if name in {"polyline", "polygon"}:
        points = point_pairs(element.get("points") or "")
        return bool(points and orthogonal_points(points))
    if name == "path":
        return orthogonal_path(element.get("d") or "")
    return False


def validate_semantic_graph(
    root: ET.Element,
    required_nodes: list[str],
    required_edges: list[str],
    require_complete: bool,
) -> tuple[list[str], int, int]:
    problems: list[str] = []
    node_elements: dict[str, str] = {}
    edges: list[tuple[str, str, str, str]] = []
    trunk_sources: list[tuple[str, str]] = []

    for element in root.iter():
        role = element.get("data-role")
        label = element_label(element)
        if role in SEMANTIC_NODE_ROLES:
            node_id = (element.get("data-node-id") or "").strip()
            if require_complete and not node_id:
                problems.append(f"semantic node lacks data-node-id: {label}")
            if node_id:
                if node_id in node_elements:
                    problems.append(
                        f"duplicate data-node-id {node_id!r}: "
                        f"{node_elements[node_id]}, {label}"
                    )
                else:
                    node_elements[node_id] = label

        if role == "connector":
            source = (element.get("data-source") or "").strip()
            target = (element.get("data-target") or "").strip()
            relation = (element.get("data-relation") or "").strip()
            if relation == "branch-trunk":
                # A shared arrowless trunk before a fork carries no fact of its own; the arrows into
                # each branch node carry the relations. It still names the node it leaves from.
                if element.get("data-arrow") != "false":
                    problems.append(f"branch-trunk connector must set data-arrow='false' on {label}")
                if not source:
                    problems.append(f"branch-trunk connector lacks data-source on {label}")
                else:
                    trunk_sources.append((source, label))
                continue
            has_any = bool(source or target or relation)
            if require_complete or has_any:
                missing = [
                    name
                    for name, value in (
                        ("data-source", source),
                        ("data-target", target),
                        ("data-relation", relation),
                    )
                    if not value
                ]
                if missing:
                    problems.append(
                        f"connector has incomplete semantic metadata on {label}: "
                        + ", ".join(missing)
                    )
                else:
                    edges.append((source, target, relation, label))

    if require_complete and not node_elements:
        problems.append("semantic graph requires at least one data-node-id")
    if require_complete and not edges:
        problems.append("semantic graph requires at least one fully described connector")

    for source, label in trunk_sources:
        if source not in node_elements:
            problems.append(f"branch-trunk source {source!r} is not a semantic node on {label}")

    for source, target, _, label in edges:
        if source not in node_elements:
            problems.append(f"connector source {source!r} has no matching node: {label}")
        if target not in node_elements:
            problems.append(f"connector target {target!r} has no matching node: {label}")
        if source == target:
            problems.append(f"connector cannot point from a node to itself: {label}")

    for node_id in required_nodes:
        if node_id not in node_elements:
            problems.append(f"required node missing: {node_id!r}")

    edge_pairs = {(source, target) for source, target, _, _ in edges}
    for raw in required_edges:
        try:
            edge = parse_required_edge(raw)
        except ValueError as error:
            problems.append(str(error))
            continue
        if edge not in edge_pairs:
            problems.append(f"required edge missing: {edge[0]}->{edge[1]}")

    return problems, len(node_elements), len(edges)


def validate_preview(
    png_path: Path | None,
    svg_ratio: float,
    ratio_tolerance: float,
    target_width_mm: float | None,
    target_ppi: float | None,
    dpi_tolerance: float,
) -> tuple[list[str], str | None]:
    problems: list[str] = []
    if png_path is None:
        if target_width_mm is not None or target_ppi is not None:
            problems.append("physical-size checks require --preview-png")
        return problems, None
    if not png_path.is_file():
        return [f"preview PNG not found: {png_path}"], None
    if target_width_mm is not None and target_width_mm <= 0:
        problems.append("--target-width-mm must be positive")
    if target_ppi is not None and target_ppi <= 0:
        problems.append("--target-ppi must be positive")
    if target_ppi is not None and target_width_mm is None:
        problems.append("--target-ppi requires --target-width-mm")
    if dpi_tolerance < 0:
        problems.append("--dpi-tolerance cannot be negative")

    try:
        width, height, dpi_x, dpi_y = parse_png(png_path)
    except (OSError, ValueError) as error:
        problems.append(str(error))
        return problems, None

    png_ratio = width / height
    if math.isfinite(svg_ratio):
        delta = abs(png_ratio - svg_ratio) / svg_ratio
        if delta > ratio_tolerance:
            problems.append(
                f"preview ratio {png_ratio:.6f} differs from SVG ratio "
                f"{svg_ratio:.6f} by {delta:.2%}"
            )

    effective_ppi = None
    if target_width_mm is not None and target_width_mm > 0:
        effective_ppi = width / (target_width_mm / 25.4)
    if (
        target_width_mm is not None
        and target_width_mm > 0
        and target_ppi is not None
        and target_ppi > 0
    ):
        required_width = math.ceil(target_width_mm / 25.4 * target_ppi)
        if width < required_width:
            problems.append(
                f"preview width {width}px is below {required_width}px required for "
                f"{target_width_mm:g}mm at {target_ppi:g}ppi"
            )
        if dpi_x is None or dpi_y is None:
            problems.append("preview PNG lacks physical-resolution metadata")
        elif abs(dpi_x - target_ppi) > dpi_tolerance or abs(dpi_y - target_ppi) > dpi_tolerance:
            problems.append(
                f"preview DPI metadata {dpi_x:.2f}x{dpi_y:.2f} differs from "
                f"target {target_ppi:g} by more than {dpi_tolerance:g}"
            )

    dpi_label = "missing" if dpi_x is None or dpi_y is None else f"{dpi_x:.2f}x{dpi_y:.2f}"
    effective_label = "n/a" if effective_ppi is None else f"{effective_ppi:.1f}"
    summary = (
        f"preview={width}x{height}px | target_width="
        f"{target_width_mm if target_width_mm is not None else 'n/a'}mm | "
        f"effective_ppi={effective_label} | dpi_metadata={dpi_label}"
    )
    return problems, summary


def style_conflicts(styles: dict[str, set[tuple[str | None, ...]]]) -> list[str]:
    """Report roles or tones that change color within one figure."""
    return [
        f"{key} uses inconsistent colors: {sorted(map(str, values))}"
        for key, values in styles.items()
        if len(values) > 1
    ]


def size_group_problems(
    size_groups: dict[str, list[tuple[float, float, str]]],
) -> list[str]:
    problems: list[str] = []
    for size_group, nodes in size_groups.items():
        if len({(round(width, 6), round(height, 6)) for width, height, _ in nodes}) > 1:
            labels = ", ".join(label for _, _, label in nodes)
            problems.append(
                f"nodes in data-size-group={size_group!r} are not equal-sized: {labels}"
            )
    return problems


def text_width(text: str, size: float, weight: float, family: str) -> float:
    """Estimate rendered width from font metrics; fallback fonts can differ by a few percent."""
    widths = SANS_WIDTHS if "sans" in family.lower() else SERIF_WIDTHS
    bold = 1.06 if weight >= 600 else 1.0
    units = 0.0
    for char in text:
        if " " <= char <= "~":
            units += widths[ord(char) - 32] * bold
        elif unicodedata.east_asian_width(char) in {"W", "F"}:
            units += 1000
        elif not unicodedata.combining(char):
            units += 550
    return units / 1000 * size


def text_lines(root: ET.Element) -> list[tuple[str, Box, float]]:
    """Return (text, estimated bounds, font size) per visual line, skipping transformed groups."""
    lines: list[tuple[str, Box, float]] = []

    def styled(element: ET.Element, inherited: dict[str, str]) -> dict[str, str]:
        names = ("font-size", "font-weight", "font-family", "text-anchor", "dominant-baseline")
        return inherited | {name: value for name in names if (value := prop(element, name))}

    def add(text: str, x: float, y: float, style: dict[str, str]) -> None:
        text = " ".join(text.split())
        size = number(style.get("font-size"))
        if not text or not size:
            return
        raw_weight = style.get("font-weight", "400")
        weight = 700.0 if raw_weight == "bold" else number(raw_weight) or 400.0
        width = text_width(text, size, weight, style.get("font-family", ""))
        left = x - width * {"middle": 0.5, "end": 1.0}.get(style.get("text-anchor", ""), 0.0)
        if style.get("dominant-baseline") in {"middle", "central"}:
            y += 0.35 * size
        lines.append((text, (left, y - 0.72 * size, left + width, y + 0.21 * size), size))

    def walk(element: ET.Element, inherited: dict[str, str]) -> None:
        if element.get("transform") or local_name(element.tag) == "defs":
            return
        style = styled(element, inherited)
        if local_name(element.tag) != "text":
            for child in element:
                walk(child, style)
            return
        x, y = number(element.get("x")) or 0.0, number(element.get("y")) or 0.0
        text, line_style = element.text or "", style
        for child in element:
            # A <tspan> with its own position starts a line; otherwise it continues the current one.
            if any(child.get(name) for name in ("x", "y", "dy")):
                add(text, x, y, line_style)
                text, line_style = "", styled(child, style)
                size = number(line_style.get("font-size")) or 0.0
                x = number(child.get("x")) if child.get("x") else x
                y = number(child.get("y")) if child.get("y") else y
                shift = number(child.get("dy")) or 0.0
                y += shift * size if (child.get("dy") or "").strip().endswith("em") else shift
            text += "".join(child.itertext()) + (child.tail or "")
        add(text, x, y, line_style)

    walk(root, {})
    return lines


def rect_bounds(element: ET.Element) -> Box | None:
    x, y = number(element.get("x")) or 0.0, number(element.get("y")) or 0.0
    width, height = number(element.get("width")), number(element.get("height"))
    if local_name(element.tag) != "rect" or width is None or height is None:
        return None
    return x, y, x + width, y + height


def validate_spacing(root: ET.Element, profile: str) -> list[str]:
    """Report text crowding its box border and boxes crowding each other."""
    problems: list[str] = []
    nodes = [
        (bounds, element_label(element))
        for element in root.iter()
        if element.get("data-role") in BOX_ROLES
        and (bounds := rect_bounds(element)) is not None
    ]
    lines = text_lines(root)

    for text, (left, top, right, bottom), size in lines:
        center_y = (top + bottom) / 2
        for box, label in nodes:
            overlap = min(right, box[2]) - max(left, box[0])
            if not box[1] <= center_y <= box[3] or overlap < (right - left) / 2:
                continue
            padding = min(left - box[0], box[2] - right, top - box[1], box[3] - bottom)
            if padding < MIN_TEXT_PADDING_EM * size:
                problems.append(
                    f"text too close to box edge: {text!r} in {label} has about {padding:.1f} px, "
                    f"needs {MIN_TEXT_PADDING_EM * size:.1f}; widen the box or shorten the text"
                )

    if not lines:
        return problems
    min_gap = MIN_NODE_GAP_EM * statistics.median(size for _, _, size in lines)
    for i, (first, label_a) in enumerate(nodes):
        for second, label_b in nodes[i + 1 :]:
            gap_x = max(first[0], second[0]) - min(first[2], second[2])
            gap_y = max(first[1], second[1]) - min(first[3], second[3])
            gap = max(gap_x, gap_y)
            # Editorial cards may be nested, and grid cells may share an edge.
            if profile == "editorial" and gap <= GEOMETRY_TOLERANCE:
                continue
            if gap < -GEOMETRY_TOLERANCE:
                problems.append(f"flow boxes overlap: {label_a}, {label_b}")
                continue
            if gap < min_gap - GEOMETRY_TOLERANCE:
                problems.append(
                    f"boxes too close: {label_a}, {label_b} are {gap:.1f} px apart, "
                    f"need {min_gap:.1f}"
                )
    return problems


def validate_editorial(
    root: ET.Element,
    purpose: str | None,
    min_font_size: float | None,
    max_categories: int | None,
    allow_gradient: bool,
    allow_filter: bool,
    allow_image: bool,
    allow_diagonal: bool,
) -> list[str]:
    problems: list[str] = []
    categories: set[str] = set()
    size_groups: dict[str, list[tuple[float, float, str]]] = defaultdict(list)
    styles: dict[str, set[tuple[str | None, ...]]] = defaultdict(set)
    node_titles: dict[str, float] = {}
    semantic_nodes = 0
    canvases = 0
    inherited_font = prop(root, "font-family") or ""

    for element in root.iter():
        name = local_name(element.tag)
        role = element.get("data-role")
        category = element.get("data-category")
        tone = element.get("data-tone")
        label = element_label(element)

        if name in {"linearGradient", "radialGradient"} and not allow_gradient:
            problems.append(f"gradient is not allowed in editorial profile: {label}")
        if name == "filter" and not allow_filter:
            problems.append(f"filter is not allowed in editorial profile: {label}")
        if name == "image" and not allow_image:
            problems.append(f"embedded image is not allowed in editorial profile: {label}")
        if name == "style":
            problems.append("<style> is not allowed; use inline semantic attributes")
        if prop(element, "filter") and not allow_filter:
            problems.append(f"filter attribute is not allowed: {label}")

        for attribute in ("fill", "stroke", "color", "stop-color"):
            raw = prop(element, attribute)
            if not raw:
                continue
            for match in COLOR_RE.findall(raw):
                if len(match) != 7:
                    problems.append(f"color must use #RRGGBB on {label}: {match}")
            if re.search(r"\b(?:rgb|rgba|hsl|hsla)\s*\(", raw, re.I):
                problems.append(f"non-hex color is not allowed on {label}: {raw}")

        if category:
            if category not in SEMANTIC_CATEGORIES:
                problems.append(f"unknown data-category on {label}: {category}")
            else:
                categories.add(category)

        if tone:
            if tone not in TONES:
                problems.append(f"unknown data-tone on {label}: {tone}")

        if role == "canvas":
            canvases += 1
            if color(prop(element, "fill")) != "#FFFFFF":
                problems.append(f"canvas fill must be #FFFFFF: {label}")

        if role in {"card", "nested-layer"}:
            semantic_nodes += 1
            if category not in SEMANTIC_CATEGORIES:
                problems.append(f"semantic node lacks valid data-category: {label}")
                continue
            if tone not in TONES:
                problems.append(f"semantic node lacks valid data-tone: {label}")
                continue
            styles[f"data-tone={tone!r}"].add(
                (color(prop(element, "fill")), color(prop(element, "stroke")))
            )
            stroke_width = number(prop(element, "stroke-width"))
            if stroke_width is None or not 0.8 <= stroke_width <= 1.5:
                problems.append(f"card border must be 0.8 to 1.5 px on {label}")
            width = number(element.get("width"))
            height = number(element.get("height"))
            radius = number(element.get("rx"))
            if None in {width, height}:
                problems.append(f"semantic node needs numeric width and height: {label}")
            elif radius is None or radius < 0 or radius > (4 if purpose == "paper" else 10):
                problems.append(f"semantic node radius is missing or excessive: {label}")
            if role == "card":
                layer = element.get("data-layer")
                if not layer:
                    problems.append(f"card lacks data-layer: {label}")
                size_group = element.get("data-size-group")
                if size_group and width is not None and height is not None:
                    size_groups[size_group].append((width, height, label))

        if role == "node-title":
            if category not in SEMANTIC_CATEGORIES:
                problems.append(f"node title lacks valid data-category: {label}")
            elif tone not in TONES:
                problems.append(f"node title lacks valid data-tone: {label}")
            else:
                styles[f"node titles with data-tone={tone!r}"].add(
                    (color(prop(element, "fill")),)
                )
            weight = number(prop(element, "font-weight"))
            if weight is None or not 550 <= weight <= 700:
                problems.append(f"node title weight must be 550 to 700 on {label}")
            size = number(prop(element, "font-size"))
            if size is None:
                problems.append(f"node title lacks numeric font-size: {label}")
            node_id = element.get("data-node")
            if node_id and size is not None:
                node_titles[node_id] = size
            if not "".join(element.itertext()).strip():
                problems.append(f"node title is empty: {label}")

        if role == "node-subtitle":
            styles["node subtitles"].add((color(prop(element, "fill")),))
            weight = number(prop(element, "font-weight"))
            if weight is not None and not 350 <= weight <= 450:
                problems.append(f"subtitle weight must be regular on {label}")
            size = number(prop(element, "font-size"))
            node_id = element.get("data-node")
            if node_id and size is not None and node_id in node_titles:
                if size >= node_titles[node_id]:
                    problems.append(f"subtitle must be smaller than title on {label}")

        if name == "text":
            size = number(prop(element, "font-size"))
            if min_font_size is not None and (size is None or size < min_font_size):
                problems.append(f"font size below {min_font_size:g} on {label}")
            family = prop(element, "font-family") or inherited_font
            if "serif" not in family.lower():
                problems.append(f"text does not declare a serif or sans-serif fallback: {label}")

        if role in {"connector", "axis", "axis-tick"}:
            styles["connectors and axes"].add((color(prop(element, "stroke")),))
            stroke_width = number(prop(element, "stroke-width"))
            if stroke_width is None or not 1.0 <= stroke_width <= 2.5:
                problems.append(f"connector width must be 1 to 2.5 px on {label}")
            if not allow_diagonal and not connector_is_orthogonal(element):
                problems.append(f"connector is not orthogonal: {label}")
            arrow_default = role in {"connector", "axis"}
            has_arrow = element.get("data-arrow", str(arrow_default).lower()).lower() == "true"
            if has_arrow and not element.get("marker-end"):
                problems.append(f"arrow connector lacks marker-end: {label}")

        if purpose == "paper" and role == "decoration":
            problems.append(f"paper figure cannot contain decoration: {label}")

    if canvases != 1:
        problems.append(f"editorial profile requires exactly one data-role='canvas'; found {canvases}")
    if semantic_nodes == 0:
        problems.append("editorial profile requires at least one semantic card or nested layer")
    if max_categories is not None and len(categories) > max_categories:
        problems.append(
            f"semantic category count {len(categories)} exceeds maximum {max_categories}"
        )

    problems.extend(size_group_problems(size_groups))
    problems.extend(style_conflicts(styles))
    return problems


def validate_journal_flow(
    root: ET.Element,
    purpose: str | None,
    min_font_size: float | None,
    allow_diagonal: bool,
) -> tuple[list[str], list[str]]:
    """Return errors, plus style suggestions that a deliberate design may ignore."""
    problems: list[str] = []
    suggestions: list[str] = []
    canvases = 0
    flow_nodes = 0
    node_ids: dict[str, str] = {}
    connected: set[str] = set()
    main_centers: dict[str, set[float]] = defaultdict(set)
    size_groups: dict[str, list[tuple[float, float, str]]] = defaultdict(list)
    styles: dict[str, set[tuple[str | None, ...]]] = defaultdict(set)
    stage_columns: set[tuple[float, float]] = set()
    inherited_font = prop(root, "font-family") or ""

    for element in root.iter():
        name = local_name(element.tag)
        role = element.get("data-role")
        label = element_label(element)

        if name in {"linearGradient", "radialGradient"}:
            problems.append(f"gradient is not allowed in journal-flow profile: {label}")
        if name == "filter" or prop(element, "filter"):
            problems.append(f"filter is not allowed in journal-flow profile: {label}")
        if name == "image":
            problems.append(f"embedded image is not allowed in journal-flow profile: {label}")
        if name == "style":
            problems.append("<style> is not allowed; use inline semantic attributes")

        for attribute in ("fill", "stroke", "color", "stop-color"):
            raw = prop(element, attribute)
            if not raw or raw.lower() in {"none", "currentcolor"}:
                continue
            if color(raw) is None:
                problems.append(f"non-hex color is not allowed on {label}: {raw}")

        if role == "canvas":
            canvases += 1
            if color(prop(element, "fill")) != "#FFFFFF":
                problems.append(f"journal-flow canvas must be #FFFFFF: {label}")

        if role in FLOW_NODE_ROLES or role == "flow-stage":
            if name != "rect":
                problems.append(f"flow node must be a <rect>: {label}")
                continue
            width = number(element.get("width"))
            height = number(element.get("height"))
            x = number(element.get("x"))
            radius = number(element.get("rx")) or 0.0
            stroke_width = number(prop(element, "stroke-width"))
            if width is None or height is None or x is None:
                problems.append(f"flow node needs numeric x, width, and height: {label}")
                continue
            if not 0 <= radius <= 10:
                suggestions.append(f"flow node radius is usually 0 to 10 px on {label}")
            if stroke_width is None or not 1.0 <= stroke_width <= 2.0:
                problems.append(f"flow node border must be 1 to 2 px on {label}")
            tone = element.get("data-tone")
            styles[f"{role} with data-tone={tone!r}" if tone else role].add(
                (color(prop(element, "fill")), color(prop(element, "stroke")))
            )

            if role == "flow-stage":
                stage_columns.add((round(x, 6), round(width, 6)))
                continue

            flow_nodes += 1
            node_id = element.get("data-node-id")
            if node_id:
                node_ids[node_id] = label
            else:
                problems.append(f"flow node lacks data-node-id: {label}")
            layer = element.get("data-layer")
            if not layer:
                problems.append(f"flow node lacks data-layer: {label}")
            elif role == "flow-main":
                main_centers[layer].add(round(x + width / 2, 6))
            size_group = element.get("data-size-group")
            if size_group:
                size_groups[size_group].append((width, height, label))

        if name == "text":
            size = number(prop(element, "font-size"))
            if min_font_size is not None and (size is None or size < min_font_size):
                problems.append(f"font size below {min_font_size:g} on {label}")
            weight = number(prop(element, "font-weight"))
            if weight is not None and not 400 <= weight <= 700:
                problems.append(f"journal-flow text weight must be 400 to 700 on {label}")
            family = prop(element, "font-family") or inherited_font
            if "serif" not in family.lower():
                problems.append(f"text does not declare a serif or sans-serif fallback: {label}")

        if role == "connector":
            styles["connectors"].add((color(prop(element, "stroke")),))
            connected.update(
                end for end in (element.get("data-source"), element.get("data-target")) if end
            )
            stroke_width = number(prop(element, "stroke-width"))
            if stroke_width is None or not 1.0 <= stroke_width <= 2.5:
                problems.append(f"connector width must be 1 to 2.5 px on {label}")
            if not allow_diagonal and not connector_is_orthogonal(element):
                problems.append(f"connector is not orthogonal: {label}")
            has_arrow = element.get("data-arrow", "true").lower() == "true"
            if has_arrow and not element.get("marker-end"):
                problems.append(f"arrow connector lacks marker-end: {label}")

        if purpose == "paper" and role == "decoration":
            problems.append(f"paper figure cannot contain decoration: {label}")

    if canvases != 1:
        problems.append(
            f"journal-flow profile requires exactly one data-role='canvas'; found {canvases}"
        )
    if flow_nodes == 0:
        problems.append("journal-flow profile requires at least one flow node")
    if flow_nodes > 1:
        for node_id, label in node_ids.items():
            if node_id not in connected:
                problems.append(f"flow node has no connector to or from it: {label}")
    for layer, centers in main_centers.items():
        if len(centers) > 1:
            problems.append(
                f"flow-main nodes in data-layer={layer!r} do not share one vertical "
                f"centerline: {sorted(centers)}"
            )
    if len(stage_columns) > 1:
        suggestions.append("flow-stage labels do not share one x position and width")
    problems.extend(size_group_problems(size_groups))
    suggestions.extend(style_conflicts(styles))

    return problems, suggestions


def main() -> int:
    args = parse_args()
    problems: list[str] = []
    path = args.svg
    if path.suffix.lower() != ".svg":
        problems.append("file extension must be .svg")
    if not path.is_file():
        problems.append(f"file not found: {path}")
        return report(problems)

    try:
        tree = ET.parse(path)
    except ET.ParseError as error:
        return report([f"XML parse failed: {error}"])

    root = tree.getroot()
    if local_name(root.tag) != "svg":
        problems.append("root element must be <svg>")

    try:
        _, _, width, height = parse_viewbox(root)
        ratio = width / height
        if args.expected_ratio is not None:
            delta = abs(ratio - args.expected_ratio) / args.expected_ratio
            if delta > args.ratio_tolerance:
                problems.append(
                    f"aspect ratio {ratio:.6f} differs from expected "
                    f"{args.expected_ratio:.6f} by {delta:.2%}"
                )
    except (TypeError, ValueError) as error:
        problems.append(str(error))
        width = height = ratio = float("nan")

    ids: set[str] = set()
    duplicates: set[str] = set()
    circle_count = 0
    text_chunks: list[str] = []
    figure_titles = 0
    figure_subtitles = 0
    for element in root.iter():
        name = local_name(element.tag)
        role = element.get("data-role")
        identifier = element.get("id")
        if identifier:
            if identifier in ids:
                duplicates.add(identifier)
            ids.add(identifier)
        if name == "circle":
            circle_count += 1
        if name == "text":
            text_chunks.append("".join(element.itertext()).strip())
            if role == "figure-title":
                figure_titles += 1
            elif role == "figure-subtitle":
                figure_subtitles += 1
        if name == "foreignObject":
            problems.append("foreignObject is not allowed for Office portability")
        for attr, value in element.attrib.items():
            if local_name(attr) == "href" and re.match(r"https?://", value):
                problems.append(f"external network resource is not allowed: {value}")

    if duplicates:
        problems.append("duplicate ids: " + ", ".join(sorted(duplicates)))
    if args.max_circles is not None and circle_count > args.max_circles:
        problems.append(
            f"circle count {circle_count} exceeds allowed maximum {args.max_circles}"
        )

    all_text = "\n".join(text_chunks)
    for required in args.require_text:
        if required not in all_text:
            problems.append(f"required text missing: {required!r}")
    for forbidden in args.forbid_text:
        if forbidden in all_text:
            problems.append(f"forbidden text present: {forbidden!r}")
    if args.single_title:
        if figure_titles != 1:
            problems.append(
                f"single-title mode requires exactly one data-role='figure-title'; "
                f"found {figure_titles}"
            )
        if figure_subtitles:
            problems.append(
                f"single-title mode forbids data-role='figure-subtitle'; "
                f"found {figure_subtitles}"
            )

    graph_problems, semantic_node_count, semantic_edge_count = validate_semantic_graph(
        root,
        args.require_node,
        args.require_edge,
        args.require_semantic_graph,
    )
    problems.extend(graph_problems)

    preview_problems, preview_summary = validate_preview(
        args.preview_png,
        ratio,
        args.ratio_tolerance,
        args.target_width_mm,
        args.target_ppi,
        args.dpi_tolerance,
    )
    problems.extend(preview_problems)

    if args.profile:
        problems.extend(validate_spacing(root, args.profile))
    if args.profile == "editorial":
        problems.extend(
            validate_editorial(
                root,
                args.purpose,
                args.min_font_size,
                args.max_semantic_categories,
                args.allow_gradient,
                args.allow_filter,
                args.allow_image,
                args.allow_diagonal_connectors,
            )
        )
    elif args.profile == "journal-flow":
        flow_problems, suggestions = validate_journal_flow(
            root,
            args.purpose,
            args.min_font_size,
            args.allow_diagonal_connectors,
        )
        problems.extend(flow_problems)
        for suggestion in suggestions:
            print(f"Suggestion (does not fail validation): {suggestion}")

    if problems:
        return report(problems)

    print(
        f"SVG validation passed: {path} | viewBox={width:g}x{height:g} "
        f"| ratio={ratio:.6f} | text={len(text_chunks)} | circles={circle_count} "
        f"| semantic_nodes={semantic_node_count} | semantic_edges={semantic_edge_count}"
    )
    if preview_summary:
        print(f"PNG validation passed: {args.preview_png} | {preview_summary}")
    return 0


def report(problems: list[str]) -> int:
    print("SVG validation failed:", file=sys.stderr)
    for problem in problems:
        print(f"- {problem}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
