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
        path.write_text('## 结果\n提示可能相关。未发现显著差异。\n## 局限性\n本研究毫无价值。\n'
                        '### 随访\n我们下面将为您介绍。\n## Ethics\nAs an AI assistant, I helped.\n'
                        '## Discussion\nIt may rain. The results suggest an association.\n'
                        '```text\n本研究毫无意义。\n```', encoding='utf8')
        self.assertEqual(lint.check(path)['findings'], [])

    def test_sections_and_sentence_location_in_plain_text(self):
        path = self.paper / 'm.txt'
        path.write_text('1. Limitations\nThis study is worthless.\n2. Results\n'
                        'The rate was 2.5 percent. This study is worthless.\n'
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
        self.assertEqual([i['level'] for i in issues], ['WARN', 'ERROR'])

    def test_negation_and_leakage_are_not_release_errors(self):
        for sentence in ('仅报告病例计数和精确检验，不进行均值比较或插补。',
                         '同一受试者全部记录分配至同一折以避免泄漏。', '未观察到关联。',
                         '校正后未能估计。', '提示相关。', '可能相关。'):
            self.assertIsNone(lint.classify(sentence))
        self.assertEqual(lint.classify('该参数不使用随访结局确定。')[0], 'WARN')

    def test_docx_heading_and_split_runs(self):
        path = self.paper / 'sample.docx'
        with ZipFile(path, 'w') as z:
            z.writestr('word/document.xml', f'<w:document xmlns:w="{lint.NS[1:-1]}"><w:body>'
                       '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>不足</w:t></w:r></w:p>'
                       '<w:p><w:r><w:t>本研究毫无价值。</w:t></w:r></w:p>'
                       '<w:p><w:r><w:t>结果</w:t></w:r></w:p>'
                       '<w:p><w:r><w:t>本研究</w:t></w:r><w:r><w:t>毫无意义。</w:t></w:r></w:p>'
                       '</w:body></w:document>')
        self.assertEqual([i['location'] for i in lint.check(path)['findings']], ['P4:S1'])

    def test_one_reason_per_current_finding(self):
        path = self.paper / 'sample.md'
        path.write_text('本研究毫无价值。本研究毫无价值。', encoding='utf8')
        first, second = lint.check(path)['findings']
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual(lint.check(path, {first['id']: 'quoted'})['errors'], 1)
        for reasons in [{first['id']: ' '}, {'stale': 'reason'}, ['all']]:
            with self.assertRaises(ValueError):
                lint.check(path, reasons)
        path.write_text('本研究毫无意义。', encoding='utf8')
        with self.assertRaises(ValueError):
            lint.check(path, {first['id']: 'quoted'})

    def test_cli_levels_and_invalid_input(self):
        path = self.paper / 'm.md'
        for text, code in [('似乎可能。', 0), ('本研究毫无意义。', 1), (None, 2)]:
            if text:
                path.write_text(text, encoding='utf8')
            else:
                path.unlink()
            result = subprocess.run([sys.executable, SCRIPT, path, '--json'], capture_output=True)
            self.assertEqual(result.returncode, code)
            if code == 0:
                self.assertEqual(json.loads(result.stdout)['warnings'], 1)

    def test_explicit_project_check_applies_waiver_without_logging_text(self):
        path = self.paper / 'm.md'
        path.write_text('本研究毫无价值。', encoding='utf8')
        for folder in ['09_backup/paper', '01_data/rawdata/paper']:
            ignore = self.project / folder
            ignore.mkdir(parents=True)
            (ignore / 'old.txt').write_bytes(path.read_bytes())
        cmd = [sys.executable, ROOT / 'skills/epi-project-audit/scripts/run_check_project.py',
               self.project, '--repo-root', ROOT, '--json']
        for level in ['ERROR', 'INFO', 'ERROR']:
            result = subprocess.run(cmd, capture_output=True, encoding='utf8')
            self.assertNotIn('毫无价值', result.stdout)
            self.assertNotIn('quoted for review', result.stdout)
            data = json.loads(result.stdout)
            rows = [r for r in data['findings'] if r['check'].startswith('writing.')]
            self.assertEqual([r['level'] for r in rows], [level])
            waiver = path.with_name('m.md.waivers.json')
            if level == 'INFO':
                waiver.write_text('{"stale":"invalid"}', encoding='utf8')
            else:
                waiver.write_text(json.dumps({lint.check(path)['findings'][0]['id']: 'quoted for review'}), encoding='utf8')
