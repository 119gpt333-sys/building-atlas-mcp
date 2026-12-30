"""Read-only supplemental context for validated bundles; never legal findings.

Summary tools are parcel-level, unverified references. ``ok`` means only that
permit rows passed collector pagination/address checks, not building identity.
"""
import asyncio
import re
from . import collector
from .public_ledger import checked_rows
from .lookup_errors import retry_call

TOTAL_TIMEOUT = 120
AUTO_LIMIT = 5
MAX_TEXT = 6000
REFERENCE = '필지 참고용·원문 대조 필요. 개별 건물 동일성 및 법적 판단 미확인.'


def plan(bundle, mode):
    """Deterministic tool labels; no transport or bundle mutation."""
    if mode not in ('auto', 'full'):
        raise ValueError('unsupported context mode')
    sources = bundle['sources']
    titles = next((s['rows'] for s in sources if s['type'] == '표제부'), [])
    floors = next((s['rows'] for s in sources if s['type'] == '층별개요'), [])
    permits = []
    for item in bundle.get('public_ledger', {}).get('items', []):
        if item.get('kind') == 'permit' and item.get('type') == '기본개요' and item.get('status') == 'ok':
            permits.extend(checked_rows(item, bundle))
    groups = {}
    mixed = False
    for row in floors:
        key = tuple(row.get(k, '') for k in ('관리건축물대장PK','층구분코드명','층번호'))
        use = (row.get('주용도코드명',''), row.get('기타용도',''))
        groups.setdefault(key, set()).add(use)
        mixed |= bool(re.search(r'복합|혼합|[,;/·]|\d+(?:\.\d+)?\s*㎡', use[1]))
    mixed |= any(len(v)>1 for v in groups.values())
    changed = any(re.search(r'증축|개축|재축|대수선|용도변경|철거|멸실', str(v))
                  for row in titles + floors + permits for v in row.values())
    labels = []
    if mode == 'full' or len(titles)>1:
        labels.append('building_profile')
    if mode == 'full' or len(titles)>1 or mixed:
        labels.append('building_floors')
    if mode == 'full' or permits or changed:
        labels.append('parcel_history')
    if mode == 'full' and permits:
        labels.extend('building_data:permit:'+t for t in ('동별개요','층별개요','대수선'))
    return labels


def _item(label, status, text='', reason=REFERENCE):
    return {'tool':label, 'status':status, 'text':text[:MAX_TEXT], 'reason':reason}


def _summary(label, text):
    if not isinstance(text, str) or len(text)>collector.MAX_CHARS:
        raise ValueError('shape')
    # Known provider headings plus attribution, never arbitrary JSON/error bodies.
    markers = {'building_profile':('건축물 ',),
               'building_floors':('■ 층별 구성',),
               'parcel_history':('[필지 연혁]',)}
    if (not text.startswith(markers[label]) or '출처: 국토교통부 건축HUB' not in text
            or re.search(r'EXTERNAL_API_ERROR|SERVICETIMEOUT_ERROR|Traceback|api[_-]?key|authorization|bearer\s|password|secret|token',text,re.I)):
        raise ValueError('shape')
    return _item(label,'unverified',text)


async def _collect(call, bundle, labels, items):
    base = {k:bundle['region'][k] for k in ('sigungu_code','bdong_code','bun','ji')}
    async def fetch(label):
        try:
            if label.startswith('building_data:permit:'):
                typ = label.split(':')[-1]
                data = await collector.collect_pages(call,base,typ,kind='permit',expected=bundle['resolved_address'])
                # Never export raw tables, PKs, metadata or error bodies.
                item = _item(label,'ok' if data['total'] else 'not_found',
                             f'인허가 {typ}: 주소·페이지 검증 {data["total"]}건. '+REFERENCE)
            else:
                args = dict(base)
                args.update({'max_buildings':20} if label=='building_profile' else
                            {'max_floors':100} if label=='building_floors' else {'top':40})
                raw = await call(label,args)
                absence = '[NOT_FOUND] 필지 연혁 없음 (sigungu={sigungu_code}, bdong={bdong_code}, bun={bun}, ji={ji})'.format(**base)
                if label=='parcel_history' and raw.partition('\n')[0]==absence and 'EXTERNAL_API_ERROR' not in raw and 'TIMEOUT' not in raw:
                    item = _item(label,'not_found',reason='요청 필지의 연혁 검색 결과 없음 · 대장 허가일과 별도로 인허가 서류 확인')
                else:
                    item = _summary(label,raw)
        except Exception:
            item = _item(label,'failed',reason='조회 또는 응답 검증 실패. 원문·오류 상세는 저장하지 않습니다.')
        return item
    for i in range(0,len(labels),4):
        batch=labels[i:i+4]
        start=len(items)
        items.extend(_item(label,'failed',reason='조회 미완료 · 시간 제한 또는 연결 상태를 확인하세요.') for label in batch)
        async def save(index,label):
            items[index]=await fetch(label)
        await collector.parallel(*(save(index,label) for index,label in enumerate(batch,start)))


async def _live(bundle, labels, items):
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    async def connect():
        async with collector.hub_client() as http:
            async with streamable_http_client(collector.ENDPOINT,http_client=http) as streams:
                async with ClientSession(*streams[:2]) as session:
                    await asyncio.wait_for(session.initialize(),30)
                    async def call(name,args):
                        async def request():
                            reply = await asyncio.wait_for(session.call_tool(name,args),35)
                            return collector.response_text(reply)
                        return await retry_call(request,name,args.get('page'))
                    await _collect(call,bundle,labels[len(items):],items)
    await retry_call(connect,'건축HUB 연결',None)


async def collect_context(bundle, mode):
    """Return only mode/items; failed optional calls never replace core evidence."""
    labels = plan(bundle,mode)
    items = []
    if labels:
        try:
            await asyncio.wait_for(_live(bundle,labels,items),AUTO_LIMIT if mode=="auto" else TOTAL_TIMEOUT)
        except Exception:
            pass
        for label in labels[len(items):]:
            items.append(_item(label,'failed',reason='연결 실패 또는 전체 조회 시간 제한.'))
    wait=collector.remaining()
    if wait:
        for item in items:
            if item['status']=='failed':item['reason']=f'건축HUB 요청 제한 중 · 약 {wait}초 후 재확인하세요.'
    return {'mode':mode,'items':items}
