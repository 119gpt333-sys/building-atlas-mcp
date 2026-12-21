"""Strict character-width table parser for the current archhub presentation.
Not whitespace tokenization. Fails closed if boundaries or counts drift.
"""
import re

NOT_FOUND_SUFFIX="\n\n⚠️ 이 도구는 요청한 데이터를 찾지 못했습니다. 추측하거나 지어내지 말고, 사용자에게 '해당 데이터 없음'을 명시하세요.\n\n재시도 제안:\n  - find_region으로 코드 재확인\n  - bun/ji 없이 동 전체로 조회\n  - 조회 유형(type_name) 변경"

def parse_table(text, *, permit=False):
    pk = "관리허가대장PK" if permit else "관리건축물대장PK"
    empty=re.fullmatch(r"\[NOT_FOUND\] "+('건축인허가' if permit else '건축물대장')+r" '([^'\n]+)' 결과 없음 \(sigungu=(\d{5}), bdong=(\d{5})\)"+re.escape(NOT_FOUND_SUFFIX),text.strip())
    if empty:
        return {'type':empty[1],'total':0,'page':1,'rows':[],'format':'typed-not-found-v1','sigungu_code':empty[2],'bdong_code':empty[3]}
    typ=re.search(r'유형=(.*?) · 전체 ([\d,]+)건 · page=(\d+)',text)
    if not typ:
        raise ValueError('Missing explicit type/total/page metadata; refusing ambiguous or error response')
    if re.search(r'오류|요청 실패|에러|error|exception',text,re.I):
        raise ValueError('Error response is not an empty result')
    if int(typ[2].replace(',',''))==0:
        if not re.fullmatch(r"\s*(?:총\s*0건\n)?유형=[^\n]+ · 전체 0건 · page=\d+\n(?:조회 결과가 없습니다\.?|데이터가 없습니다\.?|총 0건)(?:\n출처: [^\n]+)?\s*",text):
            raise ValueError('Contradictory or unknown zero-result response; table rows must never be discarded')
        return {'type':typ[1],'total':0,'page':int(typ[3]),'rows':[],'format':'explicit-empty-v1'}
    lines=text.splitlines();hi=next((i for i,l in enumerate(lines) if pk in l),None)
    if hi is None:
        if int(typ[2].replace(',',''))==0:return {'type':typ[1],'total':0,'page':int(typ[3]),'rows':[],'format':'empty'}
        raise ValueError('Table has no management PK header')
    header=lines[hi]
    # Match only complete known multi-word headers, preserving column offsets.
    matches=list(re.finditer(r'(?:내진 설계 적용 여부|내진 능력)(?!\S)|\S+',header))
    names=[m.group() for m in matches]
    if len(set(names))!=len(names):raise ValueError('Duplicate/ambiguous column headers')
    ends=[m.end() for m in matches];starts=[0]+[x+1 for x in ends[:-1]]
    rows=[]
    for line in lines[hi+1:]:
        if not line.strip():
            if rows:break
            continue
        if line.startswith('출처:'):break
        if len(line)>ends[-1] or any(e<len(line) and line[e]!=' ' for e in ends[:-1]):
            raise ValueError('Unstable fixed-width boundary; no inferred data emitted')
        padded=line.ljust(ends[-1]);values=[padded[s:e].strip() for s,e in zip(starts,ends)]
        row=dict(zip(names,values))
        if not re.fullmatch('[0-9]+',row.get(pk,'')):raise ValueError('Invalid management PK')
        rows.append(row)
    if not rows and int(typ[2].replace(',','')):raise ValueError('Nonempty metadata but empty table')
    return {'type':typ[1],'total':int(typ[2].replace(',','')),'page':int(typ[3]),'rows':rows,'format':'strict-character-width-v1','columns':names}
