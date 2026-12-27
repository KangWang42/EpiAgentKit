import hashlib, json, re, sys
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
REF = re.compile(r'参考文献|references|bibliography', re.I)
TITLE = re.compile(r'摘要|引言|背景|目的|方法|结果|讨论|结论|致谢|局限性?|伦理(?:声明|审批)?|声明|利益冲突|附录|abstract|methods?|introduction|results?|discussion|conclusions?|limitations?|ethics(?: statement)?|declarations?|disclosures?|acknowledg[e]?ments?|appendix', re.I)
PROSE = re.compile(r'[。！？!?]|\.(?:\s|$)|^(?:表\s*\d|表?注[：:]|table\s+\d|notes?[:.])|[一-鿿].{1,}(?:采用|显示|提示|未见|高于|低于|纳入|为|存在|增加|降低).+|\b(?:is|are|was|were|showed|included)\b.+', re.I)
INPUT_ERRORS = (OSError, ValueError, KeyError, RuntimeError, ET.ParseError, BadZipFile)
SUFFIX = '.review.json'
def blocks(path):
    ext = path.suffix.lower()
    if ext == '.docx':
        with ZipFile(path) as z:
            doc = ET.fromstring(z.read('word/document.xml'))
            xml = z.read('word/styles.xml') if 'word/styles.xml' in z.namelist() else b'<styles/>'
            styles = {s.get(W+'styleId'): n.get(W+'val', '') for s in ET.fromstring(xml).iter(W+'style')
                      if (n := s.find(W+'name')) is not None}
        cells = set(doc.iterfind(f'.//{W}tc//{W}p'))
        for p in doc.iter(W+'p'):
            key = next((s.get(W+'val') for s in p.iterfind(f'{W}pPr/{W}pStyle')), '')
            style = styles.get(key, key)
            text = ''.join((t.text or '') if t.tag == W+'t' else ' ' for t in p.iter() if t.tag in (W+'t', W+'br', W+'tab'))
            if re.fullmatch(r'source ?code|code(?: block)?|代码块?', style, re.I) or p in cells and not PROSE.search(text.strip()):
                continue
            level = re.match(r'(?:heading|标题)\s*([1-9])', style, re.I)
            yield text, int(level[1]) if level else 0
        return
    if ext not in ('.md', '.txt'):
        raise ValueError('unsupported format')
    text = re.sub(r'(?ms)^[ \t]*(`{3,}|~{3,})[^\n]*\n.*?(?:^[ \t]*\1[ \t]*$|\Z)', '\n', path.read_text(encoding='utf-8-sig'))
    table = False
    lines = text.splitlines() + ['', '']
    for line, following in zip(lines, lines[1:]):
        table = ext == '.md' and '|' in line and (table or line.strip().startswith('|') or re.fullmatch(r'\s*\|?\s*:?-+:?\s*\|[ |:\t-]*', following))
        if table:
            yield '', 0
            yield from ((cell.strip(), -1) for cell in line.strip('|').split('|') if PROSE.search(cell.strip()))
        else:
            head = re.match(r'^\s*(#{1,6})\s+(.+)', line)
            yield (head[2].rstrip(' #'), len(head[1])) if head else (line, 0)
def prepare(path):
    headings, lines, rows, skip = {}, [], [], 0
    def add(text):
        normalized = re.sub(r'(?<=[一-鿿]) | (?=[一-鿿。，！？])', '', ' '.join(text.split()))
        digest = hashlib.sha256(normalized.encode('utf8')).hexdigest()
        rows.append(dict(id=len(rows)+1, section=' / '.join(headings.values()), text=text, hash=digest))
    for raw, level in blocks(path):
        text = raw.strip()
        name = re.sub(r'^(?:第[一二三四五六七八九十\d]+[章节]|[一二三四五六七八九十]+[、.]|\d+(?:\.\d+)*[.、)\s]+)\s*', '', text.strip('*:： '))
        level = level or int(bool(REF.fullmatch(name) or TITLE.fullmatch(name)))
        if lines and (level or not text or re.match(r'^(?:[-+*]|\d+[.)])\s', text)):
            add('\n'.join(lines))
            lines.clear()
        if skip and not 0 < level <= skip: continue
        if level > 0:
            headings = {k: v for k, v in headings.items() if k < level} | {level: text}
            skip = level if REF.fullmatch(name) else 0
        elif text and level == 0 and path.suffix.lower() == '.md':
            lines.append(text)
        elif text:
            add(text)
    return rows

def record_path(path): return path.with_name(path.name + SUFFIX)

def verify(path, record, summary=False):
    if record.absolute() != record_path(path).absolute() or record.is_symlink() or path.is_symlink():
        return ['wrong record path']
    if not record.is_file():
        return ['missing review record']
    try:
        data = json.loads(record.read_text(encoding='utf-8-sig'))
    except INPUT_ERRORS as exc:
        return [type(exc).__name__]
    if not isinstance(data, dict) or set(data) != {'reviewer', 'items'} or data['reviewer'] not in ('自审', '独立会话'):
        return ['invalid reviewer or items']
    rows, items = prepare(path), data['items']
    if not rows or not isinstance(items, list) or len(items) != len(rows):
        return [f'expected a nonempty review of {len(rows)} paragraphs']
    errors, kept = [], 0
    for row, item in zip(rows, items):
        i = row['id']
        if (not isinstance(item, dict) or set(item) - {'id', 'hash', 'decision', 'reason'}
                or type(item.get('id')) != int or item['id'] != i or item.get('hash') != row['hash']
                or not isinstance(item.get('reason', ''), str)):
            errors.append(f'{i}: invalid or stale decision')
        elif item.get('decision') == '保留':
            kept += 1
        elif item.get('decision') == '改写':
            errors.append(f'{i}: pending rewrite')
        elif item.get('decision') != '豁免' or not item.get('reason', '').strip():
            errors.append(f'{i}: invalid decision or missing exemption reason')
    if summary and not errors:
        print(f'段数 {len(rows)}，改写 0，保留 {kept}，豁免 {len(rows)-kept}，审核方式 {data["reviewer"]}')
    return errors

if __name__ == '__main__':
    try:
        match sys.argv[1:]:
            case ['prepare', file]: print(json.dumps(prepare(Path(file)), ensure_ascii=False, indent=2))
            case ['verify', file, *extra] if len(extra) <= 1:
                issues = verify(Path(file), Path(extra[0]) if extra else record_path(Path(file)), True)
                if issues: sys.exit('\n'.join(issues))
            case _: sys.exit('prepare FILE | verify FILE [FILE.review.json]')
    except INPUT_ERRORS as exc:
        sys.exit(type(exc).__name__)
