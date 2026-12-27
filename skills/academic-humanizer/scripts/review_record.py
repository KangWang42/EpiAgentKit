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

def decisions(file, paragraphs):
    data = json.loads(file.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict) or set(data) != {'reviewer', 'items'} or data['reviewer'] not in ('自审', '独立会话') or not isinstance(data['items'], list):
        raise ValueError('invalid reviewer or items')
    result = {}
    for r in data['items']:
        i = r.get('id') if isinstance(r, dict) else None
        if (type(i) != int or not 0 < i <= len(paragraphs) or i in result or r.get('hash') != paragraphs[i-1]['hash']
                or set(r) - {'id', 'hash', 'decision', 'reason'} or r.get('decision') not in ('保留', '改写', '豁免')
                or not isinstance(r.get('reason', ''), str) or r['decision'] == '豁免' and not r.get('reason', '').strip()):
            raise ValueError(f'{i if type(i) == int else 0}: invalid or stale decision')
        result[i] = (r['decision'], data['reviewer'])
    return result

def verify(path, record, summary=False):
    if record.absolute() != record_path(path).absolute() or record.is_symlink() or path.is_symlink():
        return ['wrong record path']
    current, own, shared = prepare(path), {}, {}
    for file in [record, *sorted(set(path.parent.glob('?*'+SUFFIX)) - {record})]:
        if len(own) == len(current): break
        source = file.with_name(file.name[:-len(SUFFIX)])
        if not file.is_file() or file.is_symlink() or source.is_symlink() or not source.is_file():
            continue
        try:
            rows = current if file == record else prepare(source)
            valid = decisions(file, rows)
            if file == record:
                own = valid
            elif len(valid) == len(rows) and all(d != '改写' for d, _ in valid.values()):
                shared.update((p['hash'], valid[p['id']]) for p in rows)
        except INPUT_ERRORS as exc:
            if file == record:
                return [str(exc) if type(exc) is ValueError else type(exc).__name__]
    if any(d == '改写' for d, _ in own.values()):
        return [f'{i}: pending rewrite' for i, (d, _) in own.items() if d == '改写']
    matched = [own.get(p['id'], shared.get(p['hash'])) for p in current]
    if not matched or None in matched:
        return [f'{i}: missing review' for i, item in enumerate(matched, 1) if not item] or ['empty manuscript']
    if summary:
        decisions_used, reviewers = zip(*matched)
        print(f'段数 {len(matched)}，改写 0，保留 {decisions_used.count("保留")}，豁免 {decisions_used.count("豁免")}，审核方式 {"、".join(sorted(set(reviewers)))}')
    return []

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
