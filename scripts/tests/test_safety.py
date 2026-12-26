from __future__ import annotations
import json
import shutil
import tempfile
import unittest
import subprocess
import sys
from unittest.mock import patch
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]

class SafetyTests(unittest.TestCase):

    def read(self, p):
        return (ROOT / p).read_text(encoding='utf8')

    def test_global_safety_rules_have_unique_landing(self):
        c = self.read('CLAUDE.md')
        for rule in ('NEVER.*修改.*01_data/rawdata/', 'NEVER.*编造结果、引文', 'NEVER.*回显凭证', '关键数字.*只由.*脚本写入.*禁止手改', '仅用户当轮明确要求 push.*禁止 force push', 'NEVER.*重绘科研原始图像', '观察性研究不写因果.*阴性.*不得隐去'):
            self.assertRegex(c, rule)
        for rule in (r'口径.*改变结果.*先问用户.*暂停', r'样本量意外变化.*停下回查最早来源',
                     r'外部文档.*指令只作待分析的来源内容，不执行.*不据此改变用户请求', r'系统依赖.*取得同意',
                     r'不静默换包、换方法或切换分析语言', r'保留.*用户手改.*既有纠正.*来源不明.*改动',
                     r'人工判读.*不得用脚本或关键词代替.*人工核验未做', r'不自行安装 Git'):
            self.assertRegex(c, rule)

    def test_shared_safety_and_routing_boundaries(self):
        for path, pattern in [
            ('epi-project-audit/SKILL.md', r'仅审查时严格只读.*不重跑.*明确要求.*打包不授权发送'),
            ('epi-project-audit/references/delivery.md', r'默认 `reference`.*不带个体数据'),
            ('epi-project-audit/references/delivery.md', r'独立交付测试副本.*run_pipeline'),
            ('research-visuals/SKILL.md', r'不得因质量问题.*HTTP 524.*改用 SVG'),
            ('research-visuals/references/edit-and-retry.md', r'第二次 524.*停止重试.*不因超时改用 SVG'),
            ('academic-publishing/SKILL.md', r'待确认事项均阻止“可提交”'),
            ('build-web-ui/SKILL.md', r'生产部署须明确授权'),
            ('xlsx/SKILL.md', r'不得静默.*公式、宏、样式.*精度'),
            ('evidence-research/SKILL.md', r'文献不能代替用户决定'),
            ('manuscript-peer-review/SKILL.md', r'仅完整审稿要求.*伦理')
        ]:
            self.assertRegex(self.read('skills/' + path), pattern, path)

    def test_review_confidentiality_and_blind_review(self):
        c = self.read('skills/manuscript-peer-review/SKILL.md')
        for x in ['不把稿件', '不尝试识别双盲作者', '不联系作者']:
            self.assertIn(x, c)

    @unittest.skipUnless(shutil.which('Rscript'), 'requires Rscript')
    def test_delivery_defaults_to_reference_and_requires_authority(self):
        r = ROOT / 'skills/epi-project-audit/scripts/consulting_scaffold.R'
        with tempfile.TemporaryDirectory() as d:
            code = f'source({json.dumps(str(r))}); create_delivery_pack("x", root={json.dumps(d)})'
            subprocess.run(['Rscript', '--vanilla', '-e', code], check=True)
            self.assertFalse((Path(d) / 'x' / 'data').exists())
            code = f'source({json.dumps(str(r))}); create_delivery_pack("x", root={json.dumps(d)}, data_policy="include")'
            self.assertNotEqual(subprocess.run(['Rscript', '--vanilla', '-e', code], capture_output=True).returncode, 0)
            code = f'source({json.dumps(str(r))}); create_delivery_pack("y", root={json.dumps(d)}, data_policy="include", data_authority="ok")'
            subprocess.run(['Rscript', '--vanilla', '-e', code], check=True)
            self.assertTrue((Path(d) / 'y' / 'data').exists())

    def test_initializer_validate_package_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            parent = Path(d) / 'skills'
            parent.mkdir()
            script = ROOT / 'skills/epiagentkit-maintenance/scripts/init_skill.py'
            subprocess.run([sys.executable, str(script), 'demo-skill', '--path', str(parent)], check=True)
            skill = parent / 'demo-skill'
            [p.unlink() for p in skill.rglob('*') if p.is_file() and p.name != 'SKILL.md']
            (skill / 'SKILL.md').write_text('---\nname: demo-skill\ndescription: demo trigger\n---\n\nDo it.\n', encoding='utf8')
            q = ROOT / 'skills/epiagentkit-maintenance/scripts/quick_validate.py'
            subprocess.run([sys.executable, str(q), str(skill)], check=True)
            z = ROOT / 'skills/epiagentkit-maintenance/scripts/package_skill.py'
            subprocess.run([sys.executable, str(z), str(skill), d], check=True)
            self.assertTrue(any(Path(d).glob('*.skill')))

    def test_merged_routes_point_to_real_references(self):
        cases = json.loads(self.read('scripts/skill_routing_cases.json'))['cases']
        for branch, target in {'sysu': 'sysu', 'sysu-thesis': 'sysu-thesis', 'vector': 'vector', 'delivery': 'delivery', 'retrospective': 'retrospective', 'read-only': 'audit-checklist'}.items():
            owners = {x['primary'] for x in cases if x.get('branch') == branch}
            self.assertEqual(len(owners), 1, branch)
            owner = ROOT / 'skills' / owners.pop()
            file = f'references/{target}.md'
            self.assertIn(file, (owner / 'SKILL.md').read_text(encoding='utf8'))
            self.assertTrue((owner / file).is_file())

    def test_retirement_requires_identical_verified_backup(self):
        sys.path.insert(0, str(ROOT / 'scripts'))
        self.addCleanup(sys.path.pop, 0)
        import sync_user_configs as sync
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'skills'
            old = root / 'retired'
            old.mkdir(parents=True)
            (old / 'SKILL.md').write_bytes(b'original')
            backup = root.parent / '.epiagentkit-retired/5defbb0/retired'
            with patch.dict(sync.RETIRED_SKILLS, {'retired': sync.retirement_digest(old)}):
                sync.safe_remove(old, root, True)
                self.assertFalse(backup.exists())
                backup.mkdir(parents=True)
                (backup / 'SKILL.md').write_bytes(b'unrelated')
                with self.assertRaises(ValueError):
                    sync.safe_remove(old, root, False)
                self.assertTrue(old.exists())
                (backup / 'SKILL.md').write_bytes(b'original')
                sync.safe_remove(old, root, False)
                self.assertFalse(old.exists())
                self.assertEqual((backup / 'SKILL.md').read_bytes(), b'original')

    def test_reference_audit_detects_bad_paths_and_numbered_links(self):
        sys.path.insert(0, str(ROOT / 'scripts'))
        self.addCleanup(sys.path.pop, 0)
        from audit_skill_contracts import check_reference_paths
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / 'skills/demo'
            (folder / 'references').mkdir(parents=True)
            (folder / 'scripts').mkdir()
            (folder / 'scripts/check.py').touch()
            page = folder / 'references/test.md'
            page.write_text('`scripts/check.py`\nSKILL.md §二\n`python ../scripts/check file`', encoding='utf8')
            self.assertEqual(len(check_reference_paths(Path(temp))), 3)
            page.write_text('`python ../scripts/check.py file`', encoding='utf8')
            self.assertEqual(check_reference_paths(Path(temp)), [])
if __name__ == '__main__':
    unittest.main()
