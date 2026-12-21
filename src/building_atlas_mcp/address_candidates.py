"""Read-only discovery, never a substitute for an Atlas snapshot."""
import asyncio
import re
from datetime import datetime, timezone
from html import unescape
import httpx
from . import collector
from .lookup_errors import retry_call, LookupFailure

SITE='https://dorojuso.kr'
PK='관리건축물대장PK'


def clean(s):
    return ' '.join(s.split())


def parse(html, query):
    if not re.search(r'<th>도로명주소</th>\s*<th>지번주소</th>',html):
        raise ValueError('주소 검색표 형식 변경')
    result=[]
    for row in re.findall(r'<tr>(.*?)</tr>',html,re.S):
        if '<td' not in row:
            continue
        m=re.fullmatch(r'\s*<td><a href="/([0-9]{25})">([^<>]+)</a></td>\s*<td>([^<>]+)</td>\s*',row)
        if not m:
            raise ValueError('주소 검색행 형식 변경')
        code,road,text=m[1],clean(unescape(m[2])),clean(unescape(m[3]))
        lot=re.fullmatch(r'([가-힣0-9 ]+(?:동|리|읍|면|[0-9]가)) ([1-9][0-9]{0,3})(?:-([1-9][0-9]{0,3}))?(?: (.+))?',text)
        if not lot or code[10]!='1' or (int(code[11:15]),int(code[15:19]))!=(int(lot[2]),int(lot[3] or 0)):
            continue
        street=re.sub(r'\s*\([^()]*\)$','',road)
        name=lot[4] or ''
        if not re.fullmatch(r'.+(?:로|길) [1-9][0-9]*(?:-[1-9][0-9]*)?',street):
            continue
        if not ((' '+street).endswith(' '+query) or query==road or query==name):
            continue
        candidate=dict(lot=lot[1]+' '+lot[2]+('-'+lot[3] if lot[3] else ''),road=street,name=name,
                       source=SITE+'/'+code,region_code=code[:10],status='candidate')
        if candidate not in result:
            result.append(candidate)
    return result


def links(b,keys):
    rows=next(s['rows'] for s in b['sources'] if s['type']=='부속지번')
    output=[]
    for row in rows:
        if row.get(PK) not in keys:
            continue
        bun,ji=row.get('부속번',''),row.get('부속지','')
        if not all(re.fullmatch('[0-9]{1,4}',x or '') for x in (bun,ji)) or not int(bun):
            continue
        output.append(dict(building_pk=row[PK],sigungu=row.get('부속시군구코드'),bdong=row.get('부속법정동코드'),
                           land_type=row.get('부속대지구분코드'),lot_number=str(int(bun))+('-'+str(int(ji)) if int(ji) else '')))
    return output


async def fetch(q):
    async def check_response(response):
        # Hooks run before HTTPX can consume a redirect response internally.
        response.raise_for_status()
        if response.headers.get('content-encoding', 'identity').strip().lower()!='identity':
            raise ValueError('검색 응답 인코딩 거부')

    async def read_text(client, method, url, **kwargs):
        async with client.stream(method, url, **kwargs) as response:
            response.raise_for_status()
            body=bytearray()
            async for chunk in response.aiter_raw():
                if len(body)+len(chunk)>2000000:
                    raise ValueError('검색 응답 한도 초과')
                body.extend(chunk)
            return body.decode(response.encoding or 'utf-8', errors='replace')

    async with asyncio.timeout(12), httpx.AsyncClient(timeout=12, follow_redirects=False,
                                 headers={'Accept-Encoding':'identity'},
                                 event_hooks={'response':[check_response]}) as client:
        form=await read_text(client, 'GET', SITE+'/')
        field=re.search(r'name="_token"\s+value="([^"]+)"',form)
        if not field:
            raise ValueError('검색 양식 변경')
        response=await read_text(client, 'POST', SITE+'/search', data={'q':q,'_token':field[1]})
        return parse(response,q)


async def search(query,verify=False):
    q=clean(query)
    if not 2<=len(q)<=100 or not re.fullmatch(r'[가-힣a-zA-Z0-9 .()·&-]+',q) or not re.search('[가-힣]',q):
        raise ValueError('공개 건물명 또는 도로명과 건물번호만 입력하세요.')
    items=await retry_call(lambda:fetch(q),'도로명·건물명 후보 검색',None)
    result=dict(query=query,source=SITE,requested_at=datetime.now(timezone.utc).isoformat(),candidates=items[:20],
                page_matches=len(items),notice='검색 첫 화면의 정확 일치 후보 최대 20건. 부속지번은 같은 표제부 PK만 표시하며, 빈 목록은 부재 증명이 아닙니다. 저장·조사 등록 없음.')
    if verify and len(items)==1:
        item=items[0]
        try:
            b=await collector.lookup(item['lot'],photos=False)
        except LookupFailure as exc:
            item.update(status='lookup_failed',failure=exc.details())
            return result
        titles=next(s['rows'] for s in b['sources'] if s['type']=='표제부')
        keys=collector.match_titles(titles,item['road'],item['name'] if q==item['name'] else None)
        if not keys or b['region']['sigungu_code']+b['region']['bdong_code']!=item['region_code']:
            item.update(status='identity_unresolved')
            return result
        item.update(status='title_match',matched_building_pks=keys,related_lots=links(b,keys),
                    queried_at=b['queried_at'],source_sha256=b['source_sha256'],
                    supplemental_limits=[x['type'] for x in b['public_ledger']['items'] if x['status']=='limit'])
    return result
