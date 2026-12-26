#!/usr/bin/env python3
"""Read-only bilingual sentence checks for manuscript and report prose."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

NS = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
LIMIT = re.compile(r'^(?:(?:研究|本研究的?)?(?:局限性?|不足)(?:与展望|和不足|及展望)?|优势与局限性?|(?:study |strengths and )?limitations?)(?=$|[：:。 .])', re.I)
SECTION = re.compile(r'^(?:摘要|引言|背景|目的|方法|结果|讨论|结论|参考文献|伦理(?:声明|审批)?|利益冲突|致谢|声明|abstract|methods?|introduction|results?|discussion|conclusions?|references|ethics|disclosures?|acknowledg[e]?ments?)$', re.I)
NUMBER = re.compile(r'^(?:第[一二三四五六七八九十\d]+[章节]|[一二三四五六七八九十]+[、.]|\d+(?:\.\d+)*[.、)\s]+)\s*')
END = re.compile(r'(?<=[。！？!?])|(?<!\bDr\.)(?<!\bMr\.)(?<!\bet al\.)(?<!e\.g\.)(?<!i\.e\.)(?<=\.)\s+(?=[A-Z])')
# Rules describe relationships between clauses. A hedge or a negative result alone is not an error.
# Five evidence-backed checks. Severity depends on the clause, never on negation alone.
UNUSED = re.compile(
    r'(?:本研究|本次分析|研究团队).{0,25}(?:不增加|未(?:再|额外)|没有(?:再|额外)).{0,20}(?:接触|检查|干预|采集|检测|随访)|'
    r'(?:不采用|拒绝采用|不使用).{1,50}(?:而|确定|进入|改用|转而|参照)|(?:难以反映|无法体现|不能体现).{1,28}(?:故|因而|因此)未(?:纳入|使用)|'
    r'仅作.{1,12}探索.{0,6}不进行|不作.{1,16}检验|(?:未|不)将.{1,16}视作实测|'
    r'\b(?:we|this study) did not (?:additionally |further )(?:measure|test|collect)\b', re.I)
DISCLAIM = re.compile(
    r'(?:本研究|本文|本次分析|这些结果|我们).{0,35}(?:并非(?:旨在|为了|要)|无意(?:于)?|并不试图|不能(?:据此)?证明|无法(?:据此)?断定)|'
    r'(?:在缺乏|由于缺乏|未(?:同步)?测[量定]).{2,50}(?:不能.{0,22}(?:作为|断定|视为|认定|证明)|无法(?:证实|证明|断定))|'
    r'(?:仅(?:作|用于|提示)|探索性|观察性证据|对应).{0,45}(?:不应?解释为|不能(?:直接)?(?:解释为|替代)|尚不足以)|'
    r'(?:阴性结果|未见差异).{0,12}不能解释为|不作为.{1,14}(?:界值|阈值)|不能与.{1,28}同等层级|'
    r'(?:结果|发现|效应|性能|固定).{0,10}并不意味着|不等于.{0,24}(?:必然|预测)|^(?:而非|而不是|并非)(?:提示|证明|意味着|表明|说明)|'
    r'\b(?:this study|our study|we|our results)\b.{0,65}\b(?:does not aim to|is not intended to|cannot prove|cannot establish|do not purport to|should not be taken as proof)\b', re.I)
SELF_RATING = re.compile(
    r'(?:严格|完全一致).{0,35}(?:杜绝|消除|确保)|(?:杜绝|最大程度避免).{0,28}(?:泄露|泄漏|假阳性|偏倚)|'
    r'(?:拒绝|不依赖).{0,30}黑箱|(?:主观|自造|单薄).{0,12}(?:手选|常量|子集)|(?:确保|保证).{0,18}(?:公平|透明)|透明报告|'
    r'\b(?:guarantee|ensure)[sd]? (?:complete |absolute )?(?:fairness|transparency|impartiality)\b', re.I)
PROCESS = re.compile(
    r'(?:作为(?:一名|一个)?(?:AI|人工智能|语言模型)(?:助手|模型)?[，, ](?:我|本人)|(?:我|我们|笔者)(?:已经?|将|会)(?:根据|按照|按)?(?:您|你|用户)(?:的)?(?:要求|指示|反馈|建议)(?:修改|撰写|生成|改写|润色|整理|重写)|'
    r'(?:下面|接下来)(?:我|我们)?将(?:为您|为你)(?:介绍|撰写|生成|展示)|\bas an? (?:AI (?:assistant|language model)|large language model)\b|'
    r'\bI (?:have |will )(?:rewritten|revised|rewrite|revise|generated) (?:this|the|your) (?:paragraph|manuscript|text) (?:as requested|for you)\b)', re.I)
TODO = re.compile(r'(?:待后续|留待后续).{0,14}(?:整理|整合|拓展|更新|补充)|明确标(?:注)?为.{0,15}分析|(?:本轮|本版).{1,15}(?:暂存|待补|待核实)|pending (?:editorial|internal) review', re.I)
VAGUE = re.compile(
    r'^(?:特别)?(?:需(?:要)?(?:审慎|谨慎|特别)?指出|值得(?:特别)?注意|应当强调|必须说明)(?:的是)?[，,:：]|'
    r'(?:结果|发现|关联|结论)(?:仍|尚|应|需|须|需要|应当){1,2}(?:谨慎|审慎)(?:解释|解读)[。.!！]?$|'
    r'(?:结果|发现|仍需).{0,35}(?:扩大样本量|大样本).{0,36}(?:加以|进一步)(?:验证|确证)|'
    r'(?:证据|结果)应结合.{1,32}综合解释|不仅应报告.{1,24}还应说明|需要先明确.{1,22}再解释|'
    r'(?:存在|有)以下.{0,18}局限性.{0,16}(?:考量|注意)|各有适用条件.{0,55}需.{0,8}评[价估]|'
    r'(?:可能|或许|似乎|也许|大概)(?:仍然?|还|也|仅|会){0,2}(?:可能|或许|似乎|也许|大概)|'
    r'\b(?:may|might|could) (?:perhaps|possibly|potentially)\b|\b(?:results|findings) (?:should|must) be interpreted with caution[.!]?$', re.I)
DEPRECATE = re.compile(r'(?:本研究|本文|我们的?研究|这项研究)(?:的贡献|的价值)?(?:只是|仅仅是|是|实在)?(?:微不足道|毫无价值|毫无意义|乏善可陈|不值一提|拙劣)|\b(?:our|this) (?:work|study|research) (?:is|was) (?:merely |only )?(?:worthless|of no value|a trivial attempt)\b', re.I)
LIMITATION = re.compile(r'(?:样本量(?:较小|不足|有限)|样本(?:偏小|有限)|缺乏(?:外部验证|长期随访)|随访(?:时间|期)?(?:较短|过短|有限)|残余混杂|未测(?:量|定)|单中心|局限(?:性)?在于|small sample size|limited (?:sample size|follow.up)|residual confounding|lack of external validation|single.center)', re.I)
DISCLOSURE = re.compile(r'^(?:伦理|知情同意|利益冲突|作者贡献|数据可用性|AI 使用|ethics|informed consent|disclosures?)|(?:按照|遵循)(?:期刊|机构|伦理).{0,12}(?:规定|要求)', re.I)


def paragraphs(path):
    if path.suffix.lower() == '.docx':
        with ZipFile(path) as z:
            doc = ET.fromstring(z.read('word/document.xml'))
            styles = {}
            if 'word/styles.xml' in z.namelist():
                for style in ET.fromstring(z.read('word/styles.xml')).iter(NS + 'style'):
                    name = style.find(NS + 'name')
                    if name is not None:
                        styles[style.get(NS+'styleId')] = name.get(NS+'val', '')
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
                if not fence:
                    fence = markup[1][0]
                elif markup[1][0] == fence:
                    fence = None
                continue
            if not fence:
                yield f'L{i}', line, 0
    else:
        raise ValueError('Expected a .txt, .md or .docx file')


def sentences(rows):
    headings = {}
    for position, raw, level in rows:
        text = re.sub(r'\s+', ' ', raw).strip()
        if not text:
            continue
        md = re.match(r'^(#{1,6})\s+(.+)', text)
        if md:
            level, text = len(md[1]), md[2]
        name = NUMBER.sub('', text.strip(' #*')).strip()
        head, sep, rest = re.match(r'^([^：:。]*)([：:。]?)(.*)$', name, re.S).groups()
        known = LIMIT.fullmatch(head.strip()) or SECTION.fullmatch(head.strip())
        if level or known:
            level = level or 1
            headings = {k: v for k, v in headings.items() if k < level}
            headings[level] = head.strip() if known else name
            if not (known and sep and rest.strip()):
                continue
            text = rest.strip()
        if any(LIMIT.match(h) or re.fullmatch(r'伦理(?:声明|审批)?|利益冲突|声明|ethics|disclosures?|references|参考文献', h, re.I) for h in headings.values()):
            continue
        section = ' / '.join(headings.values())
        for n, sentence in enumerate(filter(None, map(str.strip, END.split(text))), 1):
            if not DISCLOSURE.search(sentence):
                yield section, f'{position}:S{n}', sentence


def classify(text):
    if PROCESS.search(text):
        return 'ERROR', 'editorial_process'
    if DEPRECATE.search(text):
        return 'ERROR', 'self_rating'
    if DISCLAIM.search(text):
        long = len(re.findall('[一-鿿]', text)) >= 26 or len(text.split()) >= 16
        redundant = re.search(
            r'并非(?:旨在|为了|要)|并不试图|需(?:要)?审慎指出|(?:不能|无法).{1,20}(?:且|同时)(?:须|应|还需)(?:警惕|注意|谨慎)|is not intended to|do not purport to',
            text, re.I)
        return ('ERROR' if long and redundant else 'WARN'), 'negative_disclaimer'
    for pattern, kind in [(SELF_RATING, 'self_rating'), (TODO, 'editorial_process'),
                          (UNUSED, 'unused_method'), (VAGUE, 'vague_caution')]:
        if pattern.search(text):
            return 'WARN', kind
    return None


def inspect_rows(rows):
    seen = {}
    issues = []
    for section, location, text in sentences(rows):
        result = classify(text)
        normalized = re.sub(r'[^\w]', '', text.casefold())
        origin = None
        if section and len(normalized) >= 12 and LIMITATION.search(text):
            first, origin = seen.setdefault(normalized, (section, location))
            if first == section:
                origin = None
            elif not result:
                result = 'WARN', 'negative_disclaimer'  # repetition may be required by the journal
        if not result:
            continue
        level, kind = result
        fingerprint = hashlib.sha256(f'{location}\n{section}\n{kind}\n{text}'.encode()).hexdigest()[:16]
        issue = dict(id=fingerprint, level=level, type=kind, location=location, section=section)
        if origin:
            issue['first_location'] = origin
        issues.append(issue)
    return issues


def read_waivers(path: Path):
    def mapping(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError('Duplicate waiver ID')
        return obj

    value = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=mapping)
    if not isinstance(value, dict):
        raise ValueError('Expected an object of waiver reasons')
    return value


def check(path: Path, waivers=None):
    issues = inspect_rows(paragraphs(path))
    waivers = {} if waivers is None else waivers
    if not isinstance(waivers, dict) or set(waivers) - {x['id'] for x in issues}:
        raise ValueError('Expected a mapping of current finding ids to individual reasons')
    for issue in issues:
        if issue['id'] in waivers:
            reason = waivers[issue['id']]
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError('A nonempty waiver reason is required')
            issue['waiver'] = reason.strip()
    counts = Counter(x['level'] for x in issues if 'waiver' not in x)
    return dict(ok=not counts['ERROR'], errors=counts['ERROR'], warnings=counts['WARN'],
                waived=len(waivers), findings=issues)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    parser.add_argument('--waivers', type=Path, help='UTF-8 JSON object mapping individual finding ids to reasons')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    try:
        exemptions = read_waivers(args.waivers) if args.waivers else None
        result = check(args.file, exemptions)
    except (ValueError, OSError, BadZipFile, ET.ParseError, KeyError, RuntimeError) as error:
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for row in result['findings']:
            print(row['level'], row['type'], row['location'], row['section'], row['id'], row.get('waiver', ''))
        print(f"ERROR {result['errors']} WARN {result['warnings']} waived {result['waived']}")
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
