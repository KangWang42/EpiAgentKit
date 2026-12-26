from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class RuntimeInstallPolicyTests(unittest.TestCase):
    def read(self, relative: str) -> str:
        return (ROOT / relative).read_text(encoding="utf-8")

    def test_global_install_boundaries(self) -> None:
        rules = self.read("CLAUDE.md")
        self.assertRegex(rules, r"系统依赖.*非官方来源.*事先.*取得同意")
        self.assertRegex(rules, r"普通 R/Python 分析包.*官方源.*锁文件.*项目隔离环境.*不改.*全局.*共享环境")
        self.assertRegex(rules, r"等价.*等待选择.*不静默换包、换方法或切换分析语言")
        self.assertRegex(rules, r"不自行安装 Git.*只有.*明确授权才初始化")
        self.assertRegex(rules, r"文件工具缺失.*可选准备方式.*不自行安装")

    def test_analysis_skills_route_to_shared_policy(self) -> None:
        for name in ("biostat-principles", "r-biostats", "python-biostats"):
            self.assertIn("references/runtime-dependencies.md", self.read(f"skills/{name}/SKILL.md"))
        figures = self.read("skills/publication-figures/SKILL.md")
        self.assertIn("不得自动安装其中依赖", figures)
        self.assertIn("不得把它们作为方法或样式依据", figures)

    def test_shared_dependency_policy_preserves_install_boundaries(self) -> None:
        policy = self.read(
            "skills/biostat-principles/references/runtime-dependencies.md"
        )
        for fragment in (
            "只有普通分析包进入自动安装",
            "不得写入用户级、系统级、全局 site-library",
            "只安装缺失包及必要的传递依赖",
            "不为追求最新版升级无关包",
            "安装失败时，停下并报告",
            "未经同意不得改用功能相近的包",
        ):
            self.assertIn(fragment, policy)

    def test_delivery_reproduction_still_does_not_change_environment(self) -> None:
        body = self.read("skills/epi-project-audit/references/delivery.md")
        self.assertIn("现有且版本兼容的 R 或 Python 环境", body)
        self.assertIn("此阶段不现场安装或升级依赖", body)

    def test_file_skills_do_not_present_install_commands_as_defaults(self) -> None:
        forbidden = {
            "skills/docx/SKILL.md": ("Install: `npm install -g docx`",),
            "skills/pptx/SKILL.md": (
                '`pip install "markitdown[pptx]"`',
                "`pip install Pillow`",
                "`npm install -g pptxgenjs`",
            ),
            "skills/pptx/pptxgenjs.md": (
                "Install: `npm install -g react-icons react react-dom sharp`",
            ),
            "skills/pdf/SKILL.md": (
                "# Requires: pip install pytesseract pdf2image",
            ),
            "skills/xlsx/SKILL.md": ("You can assume LibreOffice is installed",),
        }
        for relative, fragments in forbidden.items():
            body = self.read(relative)
            for fragment in fragments:
                self.assertNotIn(fragment, body, relative)


    def test_missing_pyyaml_reports_choice_without_installing(self) -> None:
        body = self.read("skills/epi-project-audit/scripts/check_consistency.py")
        self.assertIn("请先选择要使用的 Python 环境和安装方式", body)
        self.assertIn("本检查器不会自动安装或升级依赖", body)
        self.assertNotIn("pip install pyyaml", body)


if __name__ == "__main__":
    unittest.main()
