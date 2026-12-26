#!/usr/bin/env python3
"""List sentence candidates. Exit 1 if delivery still needs review, 2 on invalid input."""
import argparse, hashlib, json, re
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

NS = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
SKIP = re.compile(r'(?:(?:研究的?|本研究的?|优势与|优点与)?(?:局限性?|不足)(?:与展望|和不足|及展望|与不足|及未来方向)?|(?:study |strengths and )?limitations?(?: and future (?:work|directions))?|伦理(?:声明|审批|审查|与知情同意)?|利益冲突|(?:作者|利益冲突|AI ?使用|人工智能工具使用)?声明|ethics(?: approval(?: and consent to participate)?| statement)?|declarations?|disclosures?|conflicts? of interest|references|参考文献)', re.I)
SERVICE = re.compile(r'审稿(?:意见)?回复|回复审稿人|逐条回复|操作(?:指南|手册|说明)|使用指南|(?:受托|委托)(?:分析|研究)?报告|咨询报告|response[s _-]+to[ _-]+(?:the[ _-]+)?reviewers?|rebuttal|(?:user|operating|operation|instruction)[ _-]+(?:guide|manual)|commissioned[ _-]+report', re.I)
SECTION = re.compile(r'摘要|引言|背景|目的|方法|结果|讨论|结论|致谢|abstract|methods?|introduction|results?|discussion|conclusions?|acknowledg[e]?ments?', re.I)
NUMBER = re.compile(r'^(?:第[一二三四五六七八九十\d]+[章节]|[一二三四五六七八九十]+[、.]|\d+(?:\.\d+)*[.、)\s]+)\s*')
END = re.compile(r'(?<=[。！？!?])|(?<!\bDr\.)(?<!\bMr\.)(?<!\bet al\.)(?<!e\.g\.)(?<!i\.e\.)(?<=\.)\s+(?=[A-Z])')
LIMITATION = re.compile(r'(?:样本量(?:较小|不足|有限)|样本(?:偏小|有限)|缺乏(?:外部验证|长期随访)|随访(?:时间|期)?(?:较短|过短|有限)|残余混杂|未测(?:量|定)|单中心|局限(?:性)?在于|small sample size|limited (?:sample size|follow.up)|residual confounding|lack of external validation|single.center)', re.I)
DISCLOSURE = re.compile(r'^(?:伦理|知情同意|利益冲突|作者贡献|数据可用性|AI 使用|ethics|informed consent|disclosures?)|(?:按照|遵循)(?:期刊|机构|伦理).{0,12}(?:规定|要求)', re.I)

# One review decision per sentence. Only explicit assistant narration is an ERROR.
RULES = {
    'PROCESS': r'作为(?:一名|一个)?(?:AI|人工智能|语言模型)(?:助手|模型)?[，, ]我|(?:应|根据|按照|按)(?:您|你|用户)的?(?:要求|指示|反馈).{0,12}(?:改|写|生成|润色|整理)|(?:下面|接下来|我将).{0,6}为[您你](?:介绍|撰写|生成|展示|整理)|\bas an? (?:AI(?: assistant| language model)?|large language model)\b|\bI (?:have |will ).{0,35}(?:as requested|for you)\b',
    'negative_disclaimer': r'(?:(?:不[宜应能可]|不足以|无法|并非|未能|难以|切勿|不将)[^，,；;]{0,24}|不(?!确定))(?:解读|理解|解释|推[断论]|断定|表[示明]|说明|证明|证实|视[作为]|认[为定]|意味着|等[于同]|代表|提示|作为|替代|支持|确定|建立|得出|外推|归因)|并非(?:旨在|为了|要)|无意(?:于|说明|证明|强调)|不旨在|并不试图|\b(?:makes?|making|made) no claims?\b|\b(?:not|cannot|never|no evidence to|shouldn[’\x27]t)\b.{0,45}\b(?:over[- ]?)?(?:interpret|underst|read as|constru|infer|conclude|imply|indicate|mean|prove|establish|suggest|claim|generaliz|taken as|intended|purport)\w*',
    'unused_method': r'(?:未|没有|不|并非|拒绝)(?:再次?|曾|另行?|额外|直接|进一步|同时|也|还|均|实际){0,3}(?:进行|开展|实施|执行|采用|使用|纳入|考虑|依赖|评估|设[置定]?|检测|测[量定]|接触|收集|做|作(?!为)|分析|检验|比较|建模|调整|校正)|(?:分析|比较|检验|验证|模型|评估).{0,8}(?:未|没有)(?:做|进行|开展|实施|纳入)|(?:未做|没有|未经|未作|未行|未对).{0,16}(?:分析|检验|验证|调整|比较|校正)|\b(?:did not|have not|never|without|not|no) (?:\w+ ){0,4}(?:perform|conduct|include|assess|analy[sz]|test|evaluat|adjust|compar|model|undertak|examin|use|collect)\w*',
    'self_rating': r'(?:客观|严谨|严格|慎重|谨慎|审慎|公平|公正|透明|科学|全面|如实|系统地).{0,14}(?:评[估价]|分析|研究|开展|进行|处理|验证|检验|审查|比较|报告|呈现|判断|审视|讨论|看待|考察|探讨|选择|纳入|归入|分[组配]|遵循|按照|解读|收集|控制|筛选|记录|解释|计算|描述|测[量定])|(?:确保|保证|实现).{0,15}(?:公平|透明|严谨|客观|可靠|科学|准确)|(?:杜绝|消除|最大程度避免).{0,16}(?:风险|泄[漏露]|偏[差倚]|误差|波动|影响|假阳性)|\b(?:rigorously|carefully|objectively|strictly|cautiously|transparently|fairly)\s+\w+|\b(?:ensure|guarantee)\w* .{0,24}(?:rigor|fairness|transparency|objectivity)',
    'editorial_process': r'(?:本轮|本版|初稿|稿件|正文|脚本|程序|模型|任务).{0,20}(?:运行|跑完|已完成|待补|待核|更新|修改|保留|删[去除]|暂存|尚未完成)|(?:留?待后续|待[补核更]|下一版|后续将|暂未完成|已运行|待整理|待办|(?:明确|另行)标[注为]|待完善|待定稿)|\b(?:to be (?:added|updated|completed|revised)|pending (?:review|revision)|draft version|script (?:has )?(?:ran|completed|finished)|in the next draft)\b',
    'vague_caution': r'(?:仍[需须应]|尚[需须待]|有待|还需|需要|应当|需在|应结合).{0,40}(?:验证|确证|研究|探索|探讨|证实|检验|观察|考察|确认|评[估价]|考量|解释|明确|注意|谨慎|比较)|(?:应|需)(?:当|要)?(?:报告|说明|明确).{1,32}(?:还应|再|方可|才能)|(?:需|应|值得).{0,6}(?:指出|强调|注意|谨慎解读|审慎解释)|(?:可能|或许|似乎|也许)(?:仍|还|也|会)?(?:可能|或许|似乎|也许)|\b(?:further|more|future|additional) (?:\w+ ){0,3}(?:research|studies|work|investigation|validation|evidence)\b|\b(?:interpret\w* with caution|(?:may|might|could) (?:perhaps|possibly|potentially))\b',
}
PATTERNS = {key: re.compile(expr, re.I) for key, expr in RULES.items()}

def paragraphs(path):
    if path.suffix.lower() == '.docx':
        with ZipFile(path) as z:
            doc = ET.fromstring(z.read('word/document.xml'))
            xml = z.read('word/styles.xml') if 'word/styles.xml' in z.namelist() else b'<styles/>'
            styles = {s.get(NS+'styleId'): n.get(NS+'val', '') for s in ET.fromstring(xml).iter(NS+'style')
                      if (n := s.find(NS+'name')) is not None}
        for i, p in enumerate(doc.iter(NS + 'p'), 1):
            style = p.find(f'{NS}pPr/{NS}pStyle')
            key = style.get(NS+'val', '') if style is not None else ''
            level = re.match(r'(?:heading|标题)\s*([1-9])', styles.get(key, key), re.I)
            text = ''.join(t.text or '' for t in p.iter(NS + 't'))
            yield f'P{i}', text, int(level[1]) if level else 0
    elif path.suffix.lower() in {'.md', '.txt'}:
        fence = None
        for i, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
            markup = re.match(r'^\s*(`{3,}|~{3,})', line) if path.suffix.lower() == '.md' else None
            if markup:
                if not fence or markup[1][0] == fence:
                    fence = None if fence else markup[1][0]
            elif not fence:
                yield f'L{i}', line, 0
    else:
        raise ValueError('Expected a .txt, .md or .docx file')

def sentences(rows, service=False):
    headings = {}
    for position, raw, level in rows:
        text = re.sub(r'\s+', ' ', raw).strip()
        if md := re.match(r'^(#{1,6})\s+(.+)', text):
            level, text = len(md[1]), md[2]
        name = NUMBER.sub('', text.strip(' #*')).strip()
        head, _, rest = re.sub('[：。]', ':', name, count=1).partition(':')
        service = service or bool(not headings and SERVICE.search(head) and (level or len(name) < 50 and not rest))
        known = SKIP.fullmatch(head.strip()) or SECTION.fullmatch(head.strip())
        if level or known:
            level = level or 1
            headings = {k: v for k, v in headings.items() if k < level}
            headings[level] = head.strip() if known else name
            if not (known and rest.strip()):
                continue
            text = rest.strip()
        if any(SKIP.fullmatch(h) for h in headings.values()):
            continue
        for n, sentence in enumerate(filter(None, map(str.strip, END.split(text))), 1):
            if not DISCLOSURE.search(sentence):
                yield ' / '.join(headings.values()), f'{position}:S{n}', sentence, service or any(SERVICE.search(h) for h in headings.values())

def classify(text, patterns=PATTERNS):
    for kind, pattern in patterns.items():
        if pattern.search(text):
            return ('ERROR' if kind == 'PROCESS' else 'WARN'), kind

def inspect_rows(rows, patterns=PATTERNS, service=False):
    advice = {k: v for k, v in patterns.items() if k not in {'PROCESS', 'editorial_process'}}
    seen, issues = {}, []
    for section, location, text, exempt in sentences(rows, service):
        result = classify(text, advice if exempt else patterns)
        key = re.sub(r'[^\w]', '', text.casefold())
        repeat = section and len(key) >= 12 and LIMITATION.search(text)
        first, origin = seen.setdefault(key, (section, location)) if repeat else (section, None)
        if not result and first == section:
            continue
        level, kind = result or ('WARN', 'negative_disclaimer')
        uid = hashlib.sha256(f'{location}\n{section}\n{kind}\n{text}'.encode()).hexdigest()[:16]
        issues.append(dict(id=uid, level=level, type=kind, location=location, section=section))
        if first != section:
            issues[-1]['first_location'] = origin
    return issues

def read_waivers(path: Path):
    def mapping(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError('Duplicate waiver ID')
        return dict(pairs)
    obj = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=mapping)
    if not isinstance(obj, dict):
        raise ValueError('Expected an object of waiver reasons')
    return obj

def check(path: Path, waivers=None, service=False):
    issues = inspect_rows(paragraphs(path), service=service or bool(SERVICE.search(path.stem)))
    waivers = {} if waivers is None else waivers
    if not isinstance(waivers, dict) or set(waivers) - {x['id'] for x in issues}:
        raise ValueError('Expected a mapping of current finding ids to individual reasons')
    for issue in issues:
        if issue['id'] in waivers:
            reason = waivers[issue['id']]
            if not isinstance(reason, str) or not re.search(r'[^\W_]{2}', reason) or reason.strip().casefold() in {'保留', '同意', '通过', '豁免', '无', 'ok', 'keep', 'n/a'}:
                raise ValueError('Explain why this sentence must be retained')
            issue['waiver'] = reason.strip()
    counts = Counter(x['level'] for x in issues if 'waiver' not in x)
    return dict(ok=not counts, pending=sum(counts.values()), errors=counts['ERROR'], warnings=counts['WARN'],
                waived=len(waivers), findings=issues)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    parser.add_argument('--service', action='store_true', help='Reviewer response, operating guide or commissioned report')
    parser.add_argument('--waivers', type=Path, help='UTF-8 JSON object mapping individual finding ids to reasons')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    try:
        result = check(args.file, read_waivers(args.waivers) if args.waivers else None, args.service)
    except (ValueError, OSError, BadZipFile, ET.ParseError, KeyError, RuntimeError) as error:
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=None if args.json else 2))
    return 0 if result['ok'] else 1

if __name__ == '__main__':
    raise SystemExit(main())
