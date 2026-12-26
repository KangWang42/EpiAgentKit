from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'skills/academic-humanizer/scripts/check_defensive_writing.py'
SPEC = importlib.util.spec_from_file_location('writing_lint', SCRIPT)
lint = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lint)


class WritingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.paper = self.project / 'paper'
        self.paper.mkdir()

    def test_hedges_limitations_and_disclosures_are_not_errors(self):
        path = self.paper / 'm.md'
        path.write_text('## 结果\n提示可能相关。未发现显著差异。\n## 局限性\n应用户要求修改了本段。\n'
                        '### 随访\n我们下面将为您介绍。\n## Ethics\nAs an AI assistant, I helped.\n'
                        '## Discussion\nIt may rain. The results suggest an association.\n'
                        '```text\n下面将为您介绍。\n```', encoding='utf8')
        self.assertEqual(lint.check(path)['findings'], [])

    def test_sections_and_sentence_location_in_plain_text(self):
        path = self.paper / 'm.txt'
        path.write_text('1. Limitations\nAs an AI assistant, I can help.\n2. Results\n'
                        'The rate was 2.5 percent. As an AI assistant, I can help.\n'
                        '结果可能与年龄有关。接下来我将为您介绍。', encoding='utf8')
        issues = lint.check(path)['findings']
        self.assertEqual([i['location'] for i in issues], ['L4:S2', 'L5:S2'])
        self.assertEqual([i['level'] for i in issues], ['ERROR', 'ERROR'])

    def test_disclaimer_and_repeated_limitation(self):
        text = '本研究样本量较小，亚组估计不精确。'
        issues = lint.inspect_rows([('a', '摘要', 1), ('b', text, 0), ('c', text, 0),
                                    ('d', '讨论', 1), ('e', text, 0),
                                    ('f', 'This study is not intended to establish whether every possible exposure has any causal effect across all age groups.', 0)])
        self.assertEqual([i['type'] for i in issues], ['negative_disclaimer', 'negative_disclaimer'])
        self.assertEqual(issues[0]['first_location'], 'b:S1')
        self.assertEqual([i['level'] for i in issues], ['WARN', 'WARN'])

    def test_negation_alone_is_ignored_and_specific_exclusions_need_review(self):
        for sentence in ('同一受试者全部记录分配至同一折以避免泄漏。', '未观察到关联。',
                         '校正后未能估计。', '提示相关。', '可能相关。'):
            self.assertIsNone(lint.classify(sentence))
        for text in ('仅报告病例计数和精确检验，不进行均值比较或插补。', '该参数不使用随访结局确定。'):
            self.assertEqual(lint.classify(text)[0], 'WARN')

    def test_docx_heading_and_split_runs(self):
        path = self.paper / 'sample.docx'
        with ZipFile(path, 'w') as z:
            z.writestr('word/document.xml', f'<w:document xmlns:w="{lint.NS[1:-1]}"><w:body>'
                       '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>不足</w:t></w:r></w:p>'
                       '<w:p><w:r><w:t>应用户要求修改了本段。</w:t></w:r></w:p>'
                       '<w:p><w:r><w:t>结果</w:t></w:r></w:p>'
                       '<w:p><w:r><w:t>应用户</w:t></w:r><w:r><w:t>要求修改了本段。</w:t></w:r></w:p>'
                       '</w:body></w:document>')
        self.assertEqual([i['location'] for i in lint.check(path)['findings']], ['P4:S1'])

    def test_one_reason_per_current_finding(self):
        path = self.paper / 'sample.md'
        path.write_text('应用户要求修改了本段。应用户要求修改了本段。', encoding='utf8')
        first, second = lint.check(path)['findings']
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual(lint.check(path, {first['id']: 'quoted'})['errors'], 1)
        for reasons in [{first['id']: ' '}, {'stale': 'reason'}, ['all']]:
            with self.assertRaises(ValueError):
                lint.check(path, reasons)
        path.write_text('下面将为您介绍。', encoding='utf8')
        with self.assertRaises(ValueError):
            lint.check(path, {first['id']: 'quoted'})

    def test_cli_levels_and_invalid_input(self):
        path = self.paper / 'm.md'
        for text, code in [('可能相关。', 0), ('似乎可能。', 1), ('下面将为您介绍。', 1), (None, 2)]:
            if text:
                path.write_text(text, encoding='utf8')
            else:
                path.unlink()
            result = subprocess.run([sys.executable, SCRIPT, path, '--json'], capture_output=True)
            self.assertEqual(result.returncode, code)
            if text == '似乎可能。':
                self.assertEqual(json.loads(result.stdout)['warnings'], 1)

    def test_explicit_project_check_applies_waiver_without_logging_text(self):
        path = self.paper / 'm.md'
        path.write_text('应用户要求修改了本段。', encoding='utf8')
        for folder in ['09_backup/paper', '01_data/rawdata/paper']:
            ignore = self.project / folder
            ignore.mkdir(parents=True)
            (ignore / 'old.txt').write_bytes(path.read_bytes())
        cmd = [sys.executable, ROOT / 'skills/epi-project-audit/scripts/run_check_project.py',
               self.project, '--repo-root', ROOT, '--json', '--release']
        for level in ['ERROR', 'INFO', 'ERROR']:
            result = subprocess.run(cmd, capture_output=True, encoding='utf8')
            self.assertNotIn('应用户要求', result.stdout)
            self.assertNotIn('quoted for review', result.stdout)
            data = json.loads(result.stdout)
            rows = [r for r in data['findings'] if r['check'].startswith('writing.')]
            self.assertEqual([r['level'] for r in rows], [level])
            waiver = path.with_name('m.md.waivers.json')
            if level == 'INFO':
                waiver.write_text('{"stale":"invalid"}', encoding='utf8')
            else:
                waiver.write_text(json.dumps({lint.check(path)['findings'][0]['id']: 'quoted for review'}), encoding='utf8')

    def test_bilingual_candidates_and_syntax_boundaries(self):
        for text in ['不宜将这一差异直接理解为药物的独立作用。', '并不能说明两组等效。',
                     '不应据此推断全人群风险增加。', '这一发现不代表干预有效。',
                     '未进行交互分析，也没有做稳健性检验。', '研究者严谨地评估了组间差异。',
                     '这些现象尚需更多研究。', '该解释仍有待验证。', '初稿中的表格待更新。',
                     'We make no claim about causality.', 'These data should not be over-interpreted.',
                     'We did not perform subgroup analyses.', 'More research is warranted.']:
            with self.subTest(text=text):
                self.assertEqual(lint.classify(text)[0], 'WARN')
        for text in ['不同时间，说明了不同问题。', '预测值存在不确定性。', '未见组间差异。']:
            self.assertIsNone(lint.classify(text))
        self.assertEqual(lint.classify('应用户要求修改段落。'), ('ERROR', 'PROCESS'))

    def test_daily_and_release_decisions(self):
        path = self.paper / 'body.md'
        cmd = [sys.executable, ROOT / 'skills/epi-project-audit/scripts/run_check_project.py',
               self.project, '--repo-root', ROOT, '--json']
        def audit(release, pending):
            proc = subprocess.run(cmd + (['--release'] if release else []), capture_output=True, encoding='utf8')
            report = json.loads(proc.stdout)
            self.assertEqual(report['writing_pending'], pending)
            self.assertEqual(proc.returncode, int(release and pending > 0), report)
            self.assertEqual(report['ok'], proc.returncode == 0)
        path.write_text('应用户要求修改本段。', encoding='utf8')
        audit(False, 1)
        path.write_text('未进行分层分析。尚需更多研究。', encoding='utf8')
        first, second = lint.check(path)['findings']
        audit(False, 2)
        audit(True, 2)
        sidecar = path.with_name(path.name + '.waivers.json')
        reasons = {first['id']: '预先规定的例数下限决定分析范围'}
        sidecar.write_text(json.dumps(reasons), encoding='utf8')
        audit(True, 1)
        reasons[second['id']] = '原文引用审稿人的问题'
        sidecar.write_text(json.dumps(reasons), encoding='utf8')
        audit(True, 0)
        sidecar.unlink()
        path.write_text('按预设方案分析全队列。', encoding='utf8')
        audit(True, 0)

    def test_protected_sections_and_invalid_waivers(self):
        path = self.paper / 'text.md'
        path.write_text('## 声明\n应用户要求修改本段。\n## Declarations\nWe make no claim.\n'
                        '## Results\nWe make no claim.\n## 局限性\n尚需更多研究。', encoding='utf8')
        item, = lint.check(path)['findings']
        self.assertEqual(item['location'], 'L6:S1')
        with self.assertRaises(ValueError):
            lint.check(path, {item['id']: '保留'})
        for source in ['null', '{"x":"one", "x":"two"}']:
            path.write_text(source, encoding='utf8')
            with self.assertRaises(ValueError):
                lint.read_waivers(path)

    def test_service_genres_exclude_process_but_not_inference(self):
        for title in ('审稿回复', '操作指南', '受托报告', 'Response to reviewers', 'User guide', 'Commissioned report'):
            with self.subTest(title=title):
                rows = [('a', title, 1), ('b', '应用户要求修改本段。下一版待更新。并不能说明存在因果关系。', 0)]
                self.assertEqual([x['type'] for x in lint.inspect_rows(rows)], ['negative_disclaimer'])
        file = self.paper / 'document.txt'
        file.write_text('应用户要求修改本段。', encoding='utf8')
        self.assertTrue(lint.check(file, service=True)['ok'])
        self.assertFalse(lint.check(file)['ok'])
        self.assertTrue(lint.check(file.rename(self.paper / '操作指南.txt'))['ok'])
