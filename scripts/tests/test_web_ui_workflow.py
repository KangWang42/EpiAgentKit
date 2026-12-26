import importlib.util
import json
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def load_module(name: str, relative: str):
    path = ROOT / relative
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


browser_audit = load_module(
    "build_web_ui_audit_browser",
    "skills/build-web-ui/scripts/audit_browser.py",
)
static_audit = load_module(
    "build_web_ui_audit_static",
    "skills/build-web-ui/scripts/audit_static_html.py",
)
config_core = load_module("build_web_ui_config_core", "scripts/config_core.py")


class WebUiWorkflowTests(unittest.TestCase):
    def test_web_preset_and_routing_cases_are_available(self) -> None:
        self.assertEqual(config_core.PRESETS["web"], {"build-web-ui"})
        cases = {
            case["id"]: case
            for case in json.loads(
                (ROOT / "scripts/skill_routing_cases.json").read_text(encoding="utf-8")
            )["cases"]
        }
        self.assertEqual(cases["beautify_personal_website"]["primary"], "build-web-ui")
        self.assertEqual(cases["audit_web_ui_in_real_browser"]["primary"], "build-web-ui")
        self.assertIn("research-visuals", cases["beautify_personal_website"]["excluded"])


    def test_web_ui_showcase_is_renderable_and_explicitly_simulated(self) -> None:
        showcase = (ROOT / "docs/showcase/build-web-ui/index.html").read_text(
            encoding="utf-8"
        )
        renderer = (ROOT / "docs/demo/render_build_web_ui_showcase.py").read_text(
            encoding="utf-8"
        )
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for fragment in (
            "全部名称与数字均为模拟内容",
            "先关闭 28 条关键质控问题",
            "数据冻结准备度",
            "prefers-reduced-motion",
            'aria-label="项目导航"',
        ):
            self.assertIn(fragment, showcase)
        for relative in (
            "docs/showcase/build-web-ui/desktop.png",
            "docs/showcase/build-web-ui/mobile.png",
        ):
            self.assertTrue((ROOT / relative).is_file())
            self.assertIn(relative, readme)
        for fragment in (
            "audit_browser.py",
            "desktop=1440x960,mobile=390x844",
            "Browser audit did not pass; refusing to publish screenshots",
        ):
            self.assertIn(fragment, renderer)

    def test_static_audit_keeps_valid_noindex_page_clean(self) -> None:
        html = """<!doctype html>
        <html lang="zh-CN"><head><title>测试页</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <meta name="robots" content="noindex"></head>
        <body><main><h1>测试页</h1></main></body></html>"""
        findings = static_audit.audit_document(html, None, None, False)
        self.assertEqual(findings, [])

    def test_static_audit_detects_structure_and_accessibility_failures(self) -> None:
        html = """<html><head><title>Bad</title></head><body>
        <main><h1 id="same">One</h1><h1 id="same">Two</h1>
        <img src="missing.png"><input id="query"></main></body></html>"""
        codes = {
            finding.code
            for finding in static_audit.audit_document(html, None, None, False)
        }
        self.assertTrue(
            {"html-lang", "viewport", "h1-count", "description", "duplicate-id", "image-alt", "control-name"}
            <= codes
        )

    def test_browser_viewports_distinguish_real_mobile_layout(self) -> None:
        viewports = browser_audit.parse_viewports(
            "desktop=1440x1000,mobile=390x844,tablet=820x1180:mobile"
        )
        self.assertEqual([(item.width, item.mobile) for item in viewports], [(1440, False), (390, True), (820, True)])
        with self.assertRaisesRegex(Exception, "Invalid viewport"):
            browser_audit.parse_viewports("mobile:390x844")

    def test_browser_audit_rejects_credential_bearing_urls(self) -> None:
        with self.assertRaisesRegex(browser_audit.BrowserAuditError, "embedded credentials"):
            browser_audit.validate_urls(["https://user:pass@example.test/"])
        with self.assertRaisesRegex(browser_audit.BrowserAuditError, "credential-like key"):
            browser_audit.validate_urls(["https://example.test/?access_token=secret"])
        self.assertEqual(
            browser_audit.validate_urls(["http://127.0.0.1:8000/archive?year=2024#results"]),
            ["http://127.0.0.1:8000/archive?year=2024#results"],
        )

    def test_browser_audit_collects_layout_geometry_without_scoring_aesthetics(self) -> None:
        source = browser_audit.PAGE_AUDIT_JS
        for fragment in (
            "layoutGeometry",
            "inlineGaps",
            "centerOffset",
            "edgeClippedContent",
            "data-audit-layout",
        ):
            self.assertIn(fragment, source)
        self.assertNotIn("aestheticScore", source)

    def test_browser_issue_summary_checks_rendered_failures(self) -> None:
        viewport = browser_audit.Viewport("mobile", 390, 844, True)
        clean_page = {
            "innerWidth": 390,
            "clientWidth": 390,
            "scrollWidth": 390,
            "bodyScrollWidth": 390,
            "horizontalOverflow": False,
            "h1Count": 1,
            "duplicateIds": [],
            "missingAlt": [],
            "brokenImages": [],
        }
        clean_runtime = {
            "console": [],
            "exceptions": [],
            "logEntries": [],
            "httpFailures": [],
            "networkFailures": [],
        }
        self.assertEqual(
            browser_audit.scenario_issues(clean_page, clean_runtime, viewport, False),
            [],
        )
        broken_page = dict(clean_page)
        broken_page.update(
            innerWidth=504,
            clientWidth=504,
            horizontalOverflow=True,
            h1Count=0,
            duplicateIds=[{"id": "x", "count": 2}],
            brokenImages=[{"src": "/missing.png"}],
        )
        broken_runtime = dict(clean_runtime)
        broken_runtime["exceptions"] = [{"text": "boom"}]
        codes = {
            item["code"]
            for item in browser_audit.scenario_issues(
                broken_page, broken_runtime, viewport, False
            )
        }
        self.assertTrue(
            {
                "viewport-inner-width",
                "viewport-client-width",
                "horizontal-overflow",
                "h1-count",
                "duplicate-id",
                "broken-image",
                "runtime-exception",
            }
            <= codes
        )

        desktop = browser_audit.Viewport("desktop", 1440, 1000, False)
        desktop_page = dict(clean_page)
        desktop_page.update(
            innerWidth=1440,
            clientWidth=1425,
            scrollWidth=1425,
            bodyScrollWidth=1425,
        )
        self.assertEqual(
            browser_audit.scenario_issues(
                desktop_page, clean_runtime, desktop, False
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()
