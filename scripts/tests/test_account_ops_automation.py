import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SKILL_DIR = ROOT / "skills" / "account-ops-automation"


class AccountOpsAutomationTests(unittest.TestCase):
    def test_skill_and_references_exist_and_stay_within_budget(self) -> None:
        skill_md = SKILL_DIR / "SKILL.md"
        self.assertTrue(skill_md.is_file())
        skill_text = skill_md.read_text(encoding="utf-8")
        self.assertLess(len(skill_text.encode("utf-8")), 16384)
        for ref_name in (
            "state-machine-and-handoff.md",
            "otp-and-credential-security.md",
            "pool-health-and-replenishment.md",
        ):
            ref_path = SKILL_DIR / "references" / ref_name
            self.assertTrue(ref_path.is_file(), f"Missing reference: {ref_name}")
            self.assertIn(f"references/{ref_name}", skill_text)

    def test_security_boundaries_and_workflow_invariants_are_codified(self) -> None:
        skill = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        state_ref = (SKILL_DIR / "references" / "state-machine-and-handoff.md").read_text(
            encoding="utf-8"
        )
        otp_ref = (SKILL_DIR / "references" / "otp-and-credential-security.md").read_text(
            encoding="utf-8"
        )
        pool_ref = (SKILL_DIR / "references" / "pool-health-and-replenishment.md").read_text(
            encoding="utf-8"
        )
        for fragment in (
            "自有或明确授权",
            "CAPTCHA",
            "人工接管",
            "need_seq",
            "202 Accepted",
            "只读差集",
            "整份写回",
            "后台管理测试接口",
        ):
            self.assertIn(fragment, skill)
        for fragment in (
            "严禁绕过人机校验",
            "need_kind",
            "need_seq",
            "出口代理亲和性",
            "身份一致性拦截",
        ):
            self.assertIn(fragment, state_ref)
        for fragment in (
            "RFC 6238",
            "202 Accepted",
            "建立登录前基线",
            "0600",
            "零明文日志与零回显",
        ):
            self.assertIn(fragment, otp_ref)
        for fragment in (
            "差集优先",
            "Read-Modify-Write",
            "区分单号风控与全池过载",
            "有界自动重登",
            "一键弃用",
        ):
            self.assertIn(fragment, pool_ref)

    def test_routing_cases_cover_positive_and_boundary_scenarios(self) -> None:
        cases = {
            case["id"]: case
            for case in json.loads(
                (ROOT / "scripts" / "skill_routing_cases.json").read_text(encoding="utf-8")
            )["cases"]
        }
        self.assertEqual(
            cases["build_account_pool_autologin_and_otp"]["primary"],
            "account-ops-automation",
        )
        self.assertIn(
            "chatgpt-web-collaboration",
            cases["build_account_pool_autologin_and_otp"]["excluded"],
        )
        self.assertEqual(
            cases["account_ops_with_console_ui"]["primary"],
            "account-ops-automation",
        )
        self.assertIn(
            "build-web-ui",
            cases["account_ops_with_console_ui"]["companions"],
        )


if __name__ == "__main__":
    unittest.main()
