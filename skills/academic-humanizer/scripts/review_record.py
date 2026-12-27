#!/usr/bin/env python3
"""Print paragraphs to stdout or verify a text-free review record beside a manuscript."""
import argparse, hashlib, json, re
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
REF = re.compile(r'参考文献|references|bibliography', re.I)
TITLE = re.compile(r'摘要|引言|背景|目的|方法|结果|讨论|结论|致谢|局限性?|伦理(?:声明|审批)?|声明|利益冲突|附录|abstract|methods?|introduction|results?|discussion|conclusions?|limitations?|ethics(?: statement)?|declarations?|disclosures?|acknowledg[e]?ments?|appendix', re.I)
INPUT_ERRORS = (OSError, ValueError, KeyError, RuntimeError, ET.ParseError, BadZipFile)


def blocks(path):
    ext = path.suffix.lower()
    if ext == '.docx':
        with ZipFile(path) as z:
            doc = ET.fromstring(z.read('word/document.xml'))
            xml = z.read('word/styles.xml') if 'word/styles.xml' in z.namelist() else b'<styles/>'
            styles = {s.get(W+'styleId'): n.get(W+'val', '') for s in ET.fromstring(xml).iter(W+'style')
                      if (n := s.find(W+'name')) is not None}
        for p in doc.iter(W+'p'):
            style = p.find(f'{W}pPr/{W}pStyle')
            key = style.get(W+'val', '') if style is not None else ''
            name = styles.get(key, key)
            if re.fullmatch(r'(?:source ?code|code(?: block)?|代码块?)', name, re.I):
                continue
            level = re.match(r'(?:heading|标题)\s*([1-9])', name, re.I)
            yield ''.join(t.text or '' for t in p.iter(W+'t')), int(level[1]) if level else 0
        return
    if ext not in ('.md', '.txt'):
        raise ValueError('unsupported format')
    fence = ''
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        if fence:
            if re.fullmatch(re.escape(fence[0]) + '{%d,}' % len(fence), line.strip()):
                fence = ''
        elif mark := re.match(r'\s*(`{3,}|~{3,})', line):
            fence = mark[1]
            yield '', 0
        elif head := re.match(r'^\s*(#{1,6})\s+(.+)', line):
            yield head[2].rstrip(' #'), len(head[1])
        else:
            yield line, 0


def paragraphs(path):
    headings, lines, skip = {}, [], 0
    for raw, level in blocks(path):
        text = raw.strip()
        name = re.sub(r'^(?:第[一二三四五六七八九十\d]+[章节]|[一二三四五六七八九十]+[、.]|\d+(?:\.\d+)*[.、)\s]+)\s*', '', text.strip('*:： '))
        if not level and (REF.fullmatch(name) or TITLE.fullmatch(name)):
            level = 1
        if lines and (level or not text or re.match(r'^(?:[-+*]|\d+[.)])\s', text)):
            yield ' / '.join(headings.values()), '\n'.join(lines)
            lines.clear()
        if skip and (not level or level > skip):
            continue
        if level:
            headings = {k: v for k, v in headings.items() if k < level}
            headings[level] = text
            skip = level if REF.fullmatch(name) else 0
        elif text and path.suffix.lower() == '.md':
            lines.append(text)
        elif text:
            yield ' / '.join(headings.values()), text
    if lines:
        yield ' / '.join(headings.values()), '\n'.join(lines)


def prepare(path):
    return [dict(id=i, section=section, text=text, hash=hashlib.sha256(text.encode('utf8')).hexdigest())
            for i, (section, text) in enumerate(paragraphs(path), 1)]


def record_path(path):
    return path.with_name(path.name + '.review.json')


def verify(path, record):
    if record.absolute() != record_path(path).absolute() or record.is_symlink():
        return ['wrong record path']
    if not record.is_file():
        return ['missing record']
    rows = json.loads(record.read_text(encoding='utf-8-sig'))
    current = prepare(path)
    if not current or not isinstance(rows, list) or len(rows) != len(current):
        return ['empty manuscript or paragraph count mismatch']
    problems = []
    for p, row in zip(current, rows):
        if (not isinstance(row, dict) or set(row) - {'id', 'hash', 'decision', 'reason'}
                or type(row.get('id')) is not int or row['id'] != p['id'] or row.get('hash') != p['hash']):
            problems.append(f"{p['id']}: invalid or stale record")
        elif row.get('decision') not in ('保留', '改写') or not isinstance(row.get('reason', ''), str):
            problems.append(f"{p['id']}: invalid decision or reason")
        elif row['decision'] == '改写' and not row.get('reason', '').strip().removeprefix('自审').strip(' ：:，。').strip():
            problems.append(f"{p['id']}: retention reason required")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('prepare').add_argument('file', type=Path)
    check = commands.add_parser('verify')
    check.add_argument('file', type=Path)
    check.add_argument('record', type=Path)
    args = parser.parse_args()
    try:
        checking = args.action == 'verify'
        result = verify(args.file, args.record) if checking else prepare(args.file)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return int(checking and bool(result))
    except INPUT_ERRORS as exc:
        parser.error(type(exc).__name__)


if __name__ == '__main__':
    raise SystemExit(main())
