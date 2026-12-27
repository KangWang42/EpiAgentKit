import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'skills/academic-humanizer/scripts/review_record.py'
SPEC = importlib.util.spec_from_file_location('review_record', SCRIPT)
review = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(review)


class ReviewRecordTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.path = self.project / 'paper' / 'm.md'
        self.path.parent.mkdir()
        self.path.write_text('# 结果\n第一段。\n\n第二段。', encoding='utf8')
        self.record = self.path.with_name('m.md.review.json')
        self.rows = [dict(id=i, hash=hashlib.sha256(text.encode()).hexdigest(), decision='保留', reason='')
                     for i, text in enumerate(['第一段。', '第二段。'], 1)]

    def verify(self):
        self.record.write_text(json.dumps(self.rows, ensure_ascii=False), encoding='utf8')
        return review.verify(self.path, self.record)

    def test_missing_file_and_missing_paragraph(self):
        self.assertTrue(review.verify(self.path, self.record))
        self.rows.pop()
        self.assertTrue(self.verify())

    def test_new_text_requires_new_review_only_for_edited_paragraph(self):
        self.assertFalse(self.verify())
        self.path.write_text('# 结果\n修订后。\n\n第二段。', encoding='utf8')
        failures = self.verify()
        self.assertEqual(len(failures), 1)
        self.assertTrue(failures[0].startswith('1:'))
        self.rows[0] = dict(id=1, hash=hashlib.sha256('修订后。'.encode()).hexdigest())
        self.assertTrue(self.verify())
        self.rows[0].update(decision='保留', reason='自审')
        self.assertFalse(self.verify())

    def test_rewrite_requires_retention_reason(self):
        self.rows[1]['decision'] = '改写'
        for reason in ['', '\n ', '自审', '自审： ', None]:
            self.rows[1]['reason'] = reason
            self.assertTrue(self.verify())
        self.rows[1]['reason'] = '自审：期刊要求披露偏离方案的原因'
        self.assertFalse(self.verify())

    def test_record_rejects_duplicate_ids_unexpected_fields_and_invalid_decisions(self):
        for patch in [dict(id=2), dict(id=True), dict(decision='通过'), dict(text='第一段。'), dict(section='结果')]:
            self.rows[0] = dict(self.rows[0], **patch)
            self.assertTrue(self.verify())
            self.rows[0] = dict(id=1, hash=self.rows[0]['hash'], decision='保留')

    def test_reordering_requires_remapping(self):
        self.path.write_text('第二段。\n\n第一段。', encoding='utf8')
        self.assertTrue(self.verify())
        self.rows.reverse()
        self.assertTrue(self.verify())
        self.rows[0]['id'], self.rows[1]['id'] = 1, 2
        self.assertFalse(self.verify())

    def test_repeated_paragraphs_have_distinct_ids(self):
        self.path.write_text('相同。\n\n相同。', encoding='utf8')
        self.assertEqual([p['id'] for p in review.prepare(self.path)], [1, 2])

    def test_prepare_markdown_keeps_disclosures_and_skips_code_and_references(self):
        self.path.write_text('# 讨论\n## 局限性\n随访\n过短。\n```r\nx\n```\n## 伦理\n批准。\n'
                             '## References\n[1] Title\n### Subset\nBook\n## 声明\n无。', encoding='utf8')
        rows = review.prepare(self.path)
        self.assertEqual([r['text'] for r in rows], ['随访\n过短。', '批准。', '无。'])
        self.assertEqual(rows[0]['section'], '讨论 / 局限性')

    def test_prepare_txt_numbered_sections(self):
        path = self.path.with_suffix('.txt')
        path.write_text('1. Limitations\nOne.\nTwo.\n2. 参考文献\nBook\n3. Declarations\nNone.', encoding='utf8')
        self.assertEqual([p['text'] for p in review.prepare(path)], ['One.', 'Two.', 'None.'])

    def test_docx_styles_and_split_runs(self):
        path = self.path.with_suffix('.docx')
        with ZipFile(path, 'w') as z:
            z.writestr('word/styles.xml', f'<w:styles xmlns:w="{review.W[1:-1]}"><w:style w:styleId="h">'
                       '<w:name w:val="heading 1"/></w:style></w:styles>')
            z.writestr('word/document.xml', f'<w:document xmlns:w="{review.W[1:-1]}"><w:body>'
                       '<w:p><w:pPr><w:pStyle w:val="h"/></w:pPr><w:r><w:t>研究对象</w:t></w:r></w:p>'
                       '<w:p/><w:p><w:r><w:t>中</w:t></w:r><w:r><w:t>文</w:t></w:r></w:p>'
                       '<w:p><w:r><w:t>参考文献</w:t></w:r></w:p><w:p><w:r><w:t>Book</w:t></w:r></w:p>'
                       '</w:body></w:document>')
        self.assertEqual(review.prepare(path), [dict(id=1, section='研究对象', text='中文',
                                                    hash=hashlib.sha256('中文'.encode()).hexdigest())])

    def test_prepare_and_verify_cli_no_record_written_and_no_text_echo(self):
        def cli(*args):
            return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, encoding='utf8')
        self.assertEqual(json.loads(cli('prepare', self.path).stdout)[0]['text'], '第一段。')
        self.assertFalse(self.record.exists())
        self.verify()
        self.assertEqual(cli('verify', self.path, self.record).returncode, 0)
        wrong = self.record.rename(self.project / self.record.name)
        self.assertEqual(cli('verify', self.path, wrong).returncode, 1)
        self.record.write_text('第一段。', encoding='utf8')
        proc = cli('verify', self.path, self.record)
        self.assertNotEqual(proc.returncode, 0)
        self.assertNotIn('第一段', proc.stdout + proc.stderr)

    def test_release_only_and_no_text_or_reason_in_logs(self):
        for folder in ('09_backup/paper', '01_data/rawdata/paper'):
            ignore = self.project / folder
            ignore.mkdir(parents=True)
            (ignore / 'old.txt').write_bytes(self.path.read_bytes())
        def audit(release, blocked):
            cmd = [sys.executable, ROOT / 'skills/epi-project-audit/scripts/run_check_project.py',
                   self.project, '--repo-root', ROOT, '--json']
            proc = subprocess.run(cmd + (['--release'] if release else []), capture_output=True, encoding='utf8')
            self.assertNotIn('第一段', proc.stdout + proc.stderr)
            self.assertNotIn('内部理由', proc.stdout + proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(proc.returncode, int(blocked), data)
            self.assertEqual(data['ok'], not blocked)
            issues = [f for f in data['findings'] if f['check'].startswith('writing.')]
            self.assertEqual([f['level'] for f in issues], ['ERROR'] if blocked else [])
        audit(False, False)
        audit(True, True)
        self.rows[0]['reason'] = '内部理由'
        self.verify()
        audit(True, False)
        self.path.write_text('第一段改动。\n\n第二段。', encoding='utf8')
        audit(False, False)
        audit(True, True)
