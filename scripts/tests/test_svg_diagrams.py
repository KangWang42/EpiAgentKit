from __future__ import annotations

import binascii
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "skills" / "svg-diagrams" / "assets" / "flow-examples"
VALIDATOR = ROOT / "skills" / "svg-diagrams" / "scripts" / "validate_svg.py"


def png_chunk(name: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + name
        + data
        + struct.pack(">I", binascii.crc32(name + data) & 0xFFFFFFFF)
    )


def write_png(path: Path, width: int, height: int, dpi: int = 300) -> None:
    rows = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))
    pixels_per_meter = round(dpi / 0.0254)
    payload = b"".join(
        (
            b"\x89PNG\r\n\x1a\n",
            png_chunk(
                b"IHDR",
                struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0),
            ),
            png_chunk(
                b"pHYs",
                struct.pack(">IIB", pixels_per_meter, pixels_per_meter, 1),
            ),
            png_chunk(b"IDAT", zlib.compress(rows)),
            png_chunk(b"IEND", b""),
        )
    )
    path.write_bytes(payload)


def editorial_svg(size_group: str = "") -> str:
    group = f' data-size-group="{size_group}"' if size_group else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 200">
  <defs>
    <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
      <path d="M0 0 L8 4 L0 8 z" fill="#262626" />
    </marker>
  </defs>
  <rect x="0" y="0" width="400" height="200" fill="#FFFFFF"
        data-role="canvas" data-category="covariate" data-tone="neutral" />
  <text x="200" y="30" text-anchor="middle" fill="#262626"
        font-family="Arial, sans-serif" font-size="18" font-weight="700"
        data-role="figure-title">Semantic graph</text>
  <rect x="25" y="75" width="130" height="60" rx="4" fill="#FFFFFF"
        stroke="#262626" stroke-width="1.2" data-role="card"
        data-node-id="input" data-category="exposure" data-tone="primary"
        data-layer="pipeline"{group} />
  <text x="90" y="110" text-anchor="middle" fill="#262626"
        font-family="Arial, sans-serif" font-size="16" font-weight="600"
        data-role="node-title" data-category="exposure" data-tone="primary">Input</text>
  <rect x="225" y="70" width="150" height="70" rx="4" fill="#F2F2F2"
        stroke="#8C8C8C" stroke-width="1.2" data-role="card"
        data-node-id="output" data-category="outcome" data-tone="secondary"
        data-layer="pipeline"{group} />
  <text x="300" y="110" text-anchor="middle" fill="#262626"
        font-family="Arial, sans-serif" font-size="16" font-weight="600"
        data-role="node-title" data-category="outcome" data-tone="secondary">Output</text>
  <path d="M155 105 H225" fill="none" stroke="#262626" stroke-width="1.5"
        marker-end="url(#arrow)" data-role="connector" data-arrow="true"
        data-source="input" data-target="output" data-relation="flow" />
</svg>
"""


class SvgDiagramValidatorTests(unittest.TestCase):
    def run_validator(self, svg: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(VALIDATOR), str(svg), *args],
            cwd=ROOT,
            env=os.environ.copy(),
            text=True,
            capture_output=True,
            check=False,
        )

    def test_semantic_graph_and_single_title_pass(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            svg = Path(directory) / "valid.svg"
            svg.write_text(editorial_svg(), encoding="utf-8")
            result = self.run_validator(
                svg,
                "--profile",
                "editorial",
                "--purpose",
                "paper",
                "--single-title",
                "--require-semantic-graph",
                "--require-node",
                "input",
                "--require-node",
                "output",
                "--require-edge",
                "input->output",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("semantic_nodes=2", result.stdout)
            self.assertIn("semantic_edges=1", result.stdout)

    def test_missing_required_edge_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            svg = Path(directory) / "missing-edge.svg"
            svg.write_text(editorial_svg(), encoding="utf-8")
            result = self.run_validator(svg, "--require-edge", "input->missing")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("required edge missing", result.stderr)

    def test_every_flow_example_passes_and_is_listed_in_the_library(self) -> None:
        library = (ASSETS.parents[1] / "references" / "flow-style-library.md").read_text(
            encoding="utf-8"
        )
        examples = sorted(ASSETS.glob("*.svg"))
        self.assertTrue(examples)
        for example in examples:
            with self.subTest(example=example.name):
                result = self.run_validator(
                    example,
                    "--profile", "journal-flow", "--purpose", "paper",
                    "--max-circles", "0", "--require-semantic-graph",
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"flow-examples/{example.name}", library)

    def run_modified_template(self, name: str, old: str, new: str, *args: str, count: int = 1):
        template = (ASSETS / f"{name}.svg").read_text(encoding="utf-8")
        self.assertIn(old, template)
        with tempfile.TemporaryDirectory() as directory:
            svg = Path(directory) / "modified.svg"
            svg.write_text(template.replace(old, new, count), encoding="utf-8")
            return self.run_validator(svg, "--profile", "journal-flow", *args)

    def test_branch_trunk_must_be_arrowless_and_leave_a_real_node(self) -> None:
        trunk = 'data-arrow="false" data-source="analysis"'
        for new, message in (
            ('data-arrow="true" data-source="analysis"', "must set data-arrow='false'"),
            ('data-arrow="false" data-source="nowhere"', "is not a semantic node"),
        ):
            result = self.run_modified_template("classic", trunk, new, "--require-semantic-graph")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(message, result.stderr)

    def test_journal_flow_accepts_any_palette_used_consistently(self) -> None:
        change = ('rx="0" fill="#FFFFFF"', 'rx="0" fill="#FBEFE3"')
        consistent = self.run_modified_template("classic", *change, count=-1)
        self.assertEqual(consistent.returncode, 0, consistent.stderr)
        mixed = self.run_modified_template("classic", *change)
        self.assertEqual(mixed.returncode, 0, mixed.stderr)
        self.assertIn("flow-main uses inconsistent colors", mixed.stdout)

    def test_journal_flow_style_preferences_are_suggestions(self) -> None:
        for name, old, new, message in (
            ("classic", 'rx="0"', 'rx="14"', "radius is usually 0 to 10 px"),
            ("stages", 'x="30" y="42"', 'x="20" y="42"', "do not share one x position"),
        ):
            with self.subTest(message=message):
                result = self.run_modified_template(name, old, new)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(message, result.stdout)

    def test_journal_flow_leaves_box_width_and_radius_to_the_design(self) -> None:
        for old, new in (('width="300"', 'width="260"'), ('rx="0"', 'rx="8"')):
            with self.subTest(new=new):
                result = self.run_modified_template("classic", old, new)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_journal_flow_still_rejects_real_layout_errors(self) -> None:
        for name, old, new, message in (
            ("classic", 'x="30" y="350"', 'x="50" y="350"', "do not share one vertical centerline"),
            ("classic", 'width="230"', 'width="210"', "are not equal-sized"),
            ("classic", "M190 78 V350", "M190 78 L200 350", "not orthogonal"),
        ):
            with self.subTest(message=message):
                result = self.run_modified_template(name, old, new)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)

    def test_overlapping_flow_boxes_fail(self) -> None:
        result = self.run_modified_template("classic", 'x="30" y="350"', 'x="30" y="60"')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("flow boxes overlap", result.stderr)

    def test_flow_box_without_any_connector_fails(self) -> None:
        text = (ASSETS / "classic.svg").read_text(encoding="utf-8")
        kept = [
            line for line in text.splitlines()
            if not ('data-role="connector"' in line and 'data-target="analysis"' in line)
        ]
        self.assertLess(len(kept), len(text.splitlines()))
        one_missing = "\n".join(kept)
        none_left = "\n".join(
            line for line in kept if 'data-role="connector"' not in line
        )
        with tempfile.TemporaryDirectory() as directory:
            svg = Path(directory) / "missing-arrow.svg"
            svg.write_text(none_left, encoding="utf-8")
            result = self.run_validator(svg, "--profile", "journal-flow")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("has no connector to or from it", result.stderr)
            # A box still joined by another line is not reported.
            svg.write_text(one_missing, encoding="utf-8")
            result = self.run_validator(svg, "--profile", "journal-flow")
            self.assertNotIn("> analysis", result.stderr)

    def test_text_crowding_its_box_edge_fails(self) -> None:
        for name, old, new in (
            ("classic", ">n=251，32%<", ">短疗程组共 251 人，占全部纳入患者的 32%<"),
            ("stages", ">随访<", ">Follow-up assessments<"),
            ("classic", ">n=251，32%<", '><tspan x="145" dy="0">短疗程组共 251 人，占全部纳入患者的 32%</tspan><'),
        ):
            with self.subTest(new=new):
                result = self.run_modified_template(name, old, new)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("text too close to box edge", result.stderr)

    def test_crowded_boxes_fail_even_when_only_corners_are_near(self) -> None:
        def nodes(x: int, y: int) -> str:
            moved = f'x="{x}" y="{y}" width="150" height="70"'
            return editorial_svg().replace('x="225" y="70" width="150" height="70"', moved)

        with tempfile.TemporaryDirectory() as directory:
            svg = Path(directory) / "gap.svg"
            for x, y, ok in ((160, 70, False), (160, 128, False), (175, 70, True), (155, 70, True)):
                with self.subTest(x=x, y=y):
                    svg.write_text(nodes(x, y), encoding="utf-8")
                    result = self.run_validator(svg, "--profile", "editorial")
                    self.assertEqual("boxes too close" not in result.stderr, ok, result.stderr)

    def test_editorial_tone_colors_are_free_but_consistent(self) -> None:
        recolored = editorial_svg().replace("#F2F2F2", "#E4ECE7")
        mixed = recolored.replace('data-tone="secondary"', 'data-tone="primary"')
        with tempfile.TemporaryDirectory() as directory:
            svg = Path(directory) / "tones.svg"
            svg.write_text(recolored, encoding="utf-8")
            accepted = self.run_validator(svg, "--profile", "editorial")
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            svg.write_text(mixed, encoding="utf-8")
            rejected = self.run_validator(svg, "--profile", "editorial")
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("uses inconsistent colors", rejected.stderr)

    def test_semantic_layer_does_not_force_equal_sizes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            svg = Path(directory) / "natural-sizes.svg"
            svg.write_text(editorial_svg(), encoding="utf-8")
            result = self.run_validator(svg, "--profile", "editorial", "--purpose", "paper")
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_size_group_enforces_equal_sizes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            svg = Path(directory) / "size-group.svg"
            svg.write_text(editorial_svg("peer"), encoding="utf-8")
            result = self.run_validator(svg, "--profile", "editorial", "--purpose", "paper")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("data-size-group='peer'", result.stderr)

    def test_png_physical_resolution_contract(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            svg = Path(directory) / "figure.svg"
            png = Path(directory) / "figure.png"
            svg.write_text(editorial_svg(), encoding="utf-8")
            write_png(png, 240, 120)
            result = self.run_validator(
                svg,
                "--preview-png",
                str(png),
                "--target-width-mm",
                "20",
                "--target-ppi",
                "300",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("effective_ppi=304.8", result.stdout)
            self.assertIn("dpi_metadata=300.00x300.00", result.stdout)

    def test_png_with_too_few_pixels_fails(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            svg = Path(directory) / "figure.svg"
            png = Path(directory) / "figure.png"
            svg.write_text(editorial_svg(), encoding="utf-8")
            write_png(png, 200, 100)
            result = self.run_validator(
                svg,
                "--preview-png",
                str(png),
                "--target-width-mm",
                "20",
                "--target-ppi",
                "300",
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("below 237px required", result.stderr)


if __name__ == "__main__":
    unittest.main()
