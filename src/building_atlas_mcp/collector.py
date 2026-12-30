"""Read-only public archhub MCP adapter. Never substitutes cache on failure."""
import asyncio,json,re
from datetime import datetime,timezone
from .lookup_errors import LookupFailure, classify, retry_call
from .normalize_data import parse_table
from .validate_data import canonical_hash,validate,region_matches
ENDPOINT='https://mcp.gomdori.app/archhub'
TYPES=('총괄표제부','표제부','층별개요','부속지번','오수정화시설','지역지구구역')
MAX_CHARS=8*1024*1024

def match_titles(titles,road,name):
 def norm(s):return ' '.join((s or '').split())
 if any(x is not None and (not norm(x) or len(x)>240) for x in (road,name)):
  raise ValueError('비어 있지 않은 240자 이내 대조 조건을 입력하세요.')
 def street(s):return re.sub(r'(?<=\d)\s*\([^()]*\)$','',norm(s))
 return [t['관리건축물대장PK'] for t in titles
         if (road is None or norm(road)==norm(t.get('도로명대지위치')) or norm(road)==street(t.get('도로명대지위치')))
         and (name is None or norm(name)==norm(t.get('건물명')))]

def address_parts(address):
 if not isinstance(address,str) or len(address)>240:raise ValueError('주소는 240자 이내의 일반 지번주소여야 합니다.')
 m=re.fullmatch(r'(.+(?:동|읍|면|리|[1-9][0-9]?가))\s+([1-9]\d{0,3})(?:-([1-9]\d{0,3}))?\s*',address)
 if not m or re.search(r'산\s*\d',address):raise ValueError('일반 지번주소가 필요합니다. 도로명·산번지·동호수 직접조회는 미지원입니다.')
 return m[2],m[3] or ''

async def collect_pages(call,base,typ,page_size=100,*,kind='ledger',expected=None):
 label=('인허가 ' if kind=='permit' else '')+typ
 rows=[];pages=[];total=None;chars=0
 for page in range(1,101):
  raw=await call('building_data',dict(base,ji=base.get('ji') or '0',kind=kind,type_name=typ,max_rows=page_size,page=page))
  chars+=len(raw)
  if chars>MAX_CHARS:raise LookupFailure(label,page,'format','원천자료 크기 안전상한 초과')
  try:p=parse_table(raw,permit=kind=='permit')
  except ValueError as e:
   why='열 경계를 판별할 수 없습니다' if 'boundary' in str(e) else '표 형식 또는 필수 필드 오류'
   raise LookupFailure(label,page,'format',why) from None
  if expected:
   for row in p['rows']:
    if (' '.join(row.get('대지위치','').split())!=expected or row.get('대지구분코드')!='0' or
        any(not re.fullmatch('[0-9]{1,4}',row.get(k,'')) or int(row[k])!=int(base[v] or 0) for k,v in [('번','bun'),('지','ji')])):
     raise LookupFailure(label,page,'address','주소 또는 본번·부번 불일치')
  if p.get('format')=='typed-not-found-v1' and any(p[k]!=base.get(k) for k in ('sigungu_code','bdong_code')):raise LookupFailure(label,page,'format','빈 결과 지역코드 불일치')
  if p['type']!=typ or p['page']!=page:raise LookupFailure(label,page,'format','응답 유형·페이지 불일치')
  if total is None:total=p['total']
  if kind=='ledger' and typ=='전유공용면적' and total>100*page_size and p['rows']:
   raise LookupFailure(label,page,'area_limit','전유공용면적 수집 한도 초과')
  if total!=p['total'] or raw in pages:raise LookupFailure(label,page,'format','조회 중 전체 건수 변경 또는 페이지 반복')
  pages.append(raw);rows.extend(p['rows'])
  if len(rows)>=total:
   if len(rows)!=total:raise LookupFailure(label,page,'format','수집 건수 초과')
   return {'type':typ,'total':total,'rows':rows,'pages':pages,'parser':p['format']}
  if not p['rows']:raise LookupFailure(label,page,'format','전체건수 도달 전 빈 페이지')
 raise LookupFailure(label,page,'format','페이지 안전상한 초과')

async def parallel(*jobs):
 # Groups contain at most four independent reads. Drain before leaving the MCP session.
 tasks=[asyncio.create_task(job) for job in jobs]
 try:
  return await asyncio.gather(*tasks)
 finally:
  for task in tasks:
   if not task.done():task.cancel()
  await asyncio.gather(*tasks,return_exceptions=True)

async def supplement(call,b):
 from .public_ledger import requested, checked_rows
 items=[]
 # Bound collection cost; never export a truncated or mismatched page set.
 budget=min(2*1024*1024,8*1024*1024-len(json.dumps(b,ensure_ascii=False).encode())-32768)
 async def fetch(kind,typ):
  try:return await collect_pages(call,b['region'],typ,kind=kind,expected=b.get('resolved_address'))
  except (ValueError,TypeError,KeyError,TimeoutError,ConnectionError) as exc:return exc
 specs=requested(b)
 results=await parallel(*(fetch(*spec) for spec in specs))
 for (kind,typ),src in zip(specs,results,strict=True):
  item={'kind':kind,'type':typ,'status':'failed','pages':[]}
  try:
   if isinstance(src,Exception):raise src
   got={**item,'pages':src['pages'],'status':'ok' if src['total'] else 'empty'}
   size=len(json.dumps(got,ensure_ascii=False).encode())
   if size>budget:
    item['status']='limit'
   else:
    checked_rows(got,b)
    item=got
    budget-=size
  except LookupFailure as exc:
   if exc.code!='area_limit':raise
   item['status']='limit'
  except (ValueError,TypeError,KeyError):raise LookupFailure(('인허가 ' if kind=='permit' else '')+typ,None,'validation','추가 자료 검증 실패') from None
  except TimeoutError:raise LookupFailure(typ,None,'network','추가 자료 시간 초과') from None
  except ConnectionError:pass  # standalone optional adapter; live MCP errors carry LookupFailure
  items.append(item)
 extra={'base':b['source_sha256'],'queried_at':datetime.now(timezone.utc).isoformat(),'items':items}
 b['public_ledger']={**extra,'sha256':canonical_hash(extra)}

def response_text(r):
 structured=getattr(r,'structuredContent',None)
 texts=[x.text for x in r.content if getattr(x,'type','')=='text']
 if structured is not None and (not isinstance(structured,dict) or set(structured)!={'result'} or not isinstance(structured['result'],str)):
  raise ValueError('unrecognized structured response')
 if len(texts)>1 or (not texts and structured is None):raise ValueError('ambiguous response')
 text=structured['result'] if structured is not None else texts[0]
 if texts and text!=texts[0]:raise ValueError('conflicting response')
 if len(text)>MAX_CHARS:raise ValueError('response limit')
 if getattr(r,'isError',False):
  if 'SERVICETIMEOUT_ERROR' in text or '서비스 연결실패' in text:raise ConnectionError()
  raise ValueError('provider rejection')
 return text

def gap_links(aggregates,basics,floors,lots):
 pk='관리건축물대장PK'; parent='관리상위건축물대장PK'
 def kind(r):return (r.get('대장구분코드명'),r.get('대장종류코드명'))
 for rows in (aggregates,basics):
  ids=[r.get(pk,'') for r in rows]
  if len(set(ids))!=len(ids) or not all(re.fullmatch('[1-9][0-9]{0,99}',x or '') for x in ids):return '관리번호 누락·중복 등으로 연결 보류'
 roots={r[pk]:kind(r) for r in aggregates if kind(r)[1]=='총괄표제부'}
 matched={r[pk] for r in basics if r.get(parent)=='0' and kind(r)==roots.get(r[pk])}
 if not matched:return '총괄 관리번호 대조 보류'
 children={r[pk] for r in basics if r.get(parent) in matched and r[pk] not in roots and
           kind(r)==('일반','일반건축물') and roots[r[parent]][0]=='일반'}
 linked=sum(r.get(pk) in children for r in floors)
 label=f'총괄→일반건축물 후보 {len(children)}건' if children else '기본개요 총괄만 확인' if len(matched)==len(basics) else '개별 대장 연결 보류'
 related=sum(r.get(pk) in matched and kind(r)==roots[r[pk]] for r in lots)
 return f'{label} · 후보 연결 층별개요 {linked}행 / 미연결 {len(floors)-linked}행 · 총괄 연결 부속지번 {related}행(동별 귀속 미확정) · 동별 표제부와 배치도 요청'

async def empty_diagnostic(call,base,expected,aggregate,aggregates=()):
 from .arch_rows import title_probe
 extra=''
 try:
  item=await asyncio.wait_for(collect_pages(call,base,'기본개요',expected=expected),15)
  basic=str(item['total'])+'건'
  if aggregates and item['total']:
   try:
    async with asyncio.timeout(20):
     floors=await collect_pages(call,base,'층별개요',expected=expected)
     lots=await collect_pages(call,base,'부속지번',expected=expected)
    extra=' · '+gap_links(aggregates,item['rows'],floors['rows'],lots['rows'])
   except LookupFailure as exc:extra=f' · {exc.source} 대조 중단({exc.code}) · 연결 보류'
   except TimeoutError:extra=' · 추가 대조 시간 초과 · 연결 보류'
 except LookupFailure as exc:
  basic={'address':'주소 불일치','network':'통신 실패'}.get(exc.code,'원문 검증 보류')
 except TimeoutError:
  basic='시간 초과'
 status=await title_probe(base,expected)
 label={'same_lot_rows':'동일 지번 행 존재 · 표제부 응답 상충, 발급본 확인',
        'not_configured':'미설정 · 미조회','empty':'0건','address_conflict':'주소 불일치',
        'network':'통신 실패','limit':'첫 페이지 한도 초과','api_error':'API 오류'}.get(status,'검증 보류')
 return LookupFailure('표제부',1,'empty',f'표제부 조회 결과 0건 · 건물 부재를 뜻하지 않습니다. 총괄표제부 {aggregate}건 · 대장 기본개요 {basic}{extra} · 공공데이터포털 직접 조회: {label}. 대표지번·부속지번과 발급본을 대조하세요.')

LOOKUP_LIMIT=25
import math,time
_until=0
def remaining():
 return max(0,math.ceil(_until-time.monotonic()))
def check_limit():
 wait=remaining()
 if wait:raise LookupFailure('건축HUB',None,'rate_limit',f'요청 한도 도달 · 약 {wait}초 후 다시 조회하세요.')
async def before_send(request):
 check_limit()
async def observe(response):
 global _until
 if response.status_code==429:
  value=response.headers.get('retry-after','').strip()
  delay=int(value) if re.fullmatch('[0-9]{1,8}',value) else 60
  _until=max(_until,time.monotonic()+max(1,delay))
def hub_client():
 import httpx
 check_limit()
 return httpx.AsyncClient(timeout=35,follow_redirects=True,event_hooks={'request':[before_send],'response':[observe]})

async def lookup(address,*,photos=True,diagnose_empty=False):
 from mcp import ClientSession
 from mcp.client.streamable_http import streamable_http_client
 import httpx
 bun,ji=address_parts(address)
 source,page='건축HUB 연결',None
 async def read(session):
  nonlocal source,page
  async def call(name,args):
   source=('인허가 ' if args.get('kind')=='permit' else '')+args.get('type_name','지역 검색')
   page=args.get('page')
   async def request():
    return response_text(await asyncio.wait_for(session.call_tool(name,args),35))
   return await retry_call(request,source,page)
  source,page='지역 검색',None
  region=await call('find_region',{'keyword':address,'limit':20})
  candidates=region_matches(address.rsplit(None,1)[0],region)
  if len(candidates)!=1:raise LookupFailure(source,None,'address','지역 후보가 하나가 아닙니다. 시·군·구·동을 확인하세요.')
  label,sigungu,bdong=candidates[0];tokens=address.split()[:-1];parts=label.split()
  if not parts or parts[-1]!=tokens[-1] or any(x not in parts for x in tokens):raise LookupFailure(source,None,'address','입력 주소와 조회 지역 불일치')
  expected=' '.join(parts)+' '+bun+('-'+ji if ji else '')+'번지'
  base={'sigungu_code':sigungu,'bdong_code':bdong,'bun':bun,'ji':ji}
  source='대장 조회'
  async def group(types):
   return await parallel(*(collect_pages(call,base,t,expected=expected) for t in types))
  sources=await group(TYPES[:2])
  typ='표제부'
  if not sources[1]['rows']:
    if diagnose_empty:raise await empty_diagnostic(call,base,expected,sources[0]['total'],sources[0]['rows'])
    raise LookupFailure(typ,1,'empty','표제부 조회 결과 0건 · 건물 부재를 뜻하지 않습니다. arch_mode=full로 추가 대조하거나 대표지번과 부속지번을 확인하세요.')
  sources.extend(await group(TYPES[2:]))
  source,page='원천 대조',None
  try:b=core_bundle(address,base,region,sources)
  except ValueError as e:raise LookupFailure(source,None,'validation',str(e)) from None
  await supplement(call,b)
  return b
 async def connect():
  nonlocal source,page
  source,page='건축HUB 연결',None
  try:
   async with hub_client() as http:
    async with streamable_http_client(ENDPOINT,http_client=http) as streams:
     async with ClientSession(*streams[:2]) as session:
      await asyncio.wait_for(session.initialize(),30)
      return await read(session)
  except Exception as e:
   check_limit()
   failure=classify(e,source,page)
   if source=='건축HUB 연결' and failure.retryable:raise ConnectionError() from None
   raise failure from None
 try:
  async with asyncio.timeout(None if diagnose_empty else LOOKUP_LIMIT):
   b=await retry_call(connect,source,page)
 except TimeoutError:
  raise LookupFailure(source,page,'deadline','대장 조회 시간 제한 초과 · 잠시 후 다시 조회하세요.') from None
 if photos:b['facade_search']=await facade_search(b)
 return b

from .facade import search as facade_search

def core_bundle(address,base,region,sources):
 titles=next(s['rows'] for s in sources if s['type']=='표제부')
 b={'schema_version':1,'input_address':address,'resolved_address':titles[0].get('대지위치','') if titles else '', 'queried_at':datetime.now(timezone.utc).isoformat(),'region':base,'endpoint':ENDPOINT,'sources':sources,'region_response':region}
 b['source_sha256']=canonical_hash({'region_response':region,'sources':[{'type':s['type'],'pages':s['pages']} for s in sources]})
 b['validation']=validate(b)
 if not b['validation']['passed']:raise ValueError('원천 검증 실패: '+json.dumps(b['validation']['errors'],ensure_ascii=False))
 return b
