"""Read-only public archhub MCP adapter. Never substitutes cache on failure."""
import asyncio,json,re
from datetime import datetime,timezone
from .lookup_errors import LookupFailure, classify, retry_call
from .normalize_data import parse_table
from .validate_data import canonical_hash,validate
ENDPOINT='https://mcp.gomdori.app/archhub'
TYPES=('총괄표제부','표제부','층별개요','부속지번','오수정화시설','지역지구구역')
MAX_CHARS=8*1024*1024

def address_parts(address):
 if not isinstance(address,str) or len(address)>240:raise ValueError('주소는 240자 이내의 일반 지번주소여야 합니다.')
 m=re.fullmatch(r'(.+(?:동|읍|면|리))\s+([1-9]\d{0,3})(?:-([1-9]\d{0,3}))?\s*',address)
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
  if total!=p['total'] or raw in pages:raise LookupFailure(label,page,'format','조회 중 전체 건수 변경 또는 페이지 반복')
  pages.append(raw);rows.extend(p['rows'])
  if len(rows)>=total:
   if len(rows)!=total:raise LookupFailure(label,page,'format','수집 건수 초과')
   return {'type':typ,'total':total,'rows':rows,'pages':pages,'parser':p['format']}
  if not p['rows']:raise LookupFailure(label,page,'format','전체건수 도달 전 빈 페이지')
 raise LookupFailure(label,page,'format','페이지 안전상한 초과')

async def supplement(call,b):
 from .public_ledger import requested, checked_rows
 items=[]
 # Bound collection cost; never export a truncated or mismatched page set.
 budget=min(2*1024*1024,8*1024*1024-len(json.dumps(b,ensure_ascii=False).encode())-32768)
 for kind,typ in requested(b):
  item={'kind':kind,'type':typ,'status':'failed','pages':[]}
  try:
   src=await collect_pages(call,b['region'],typ,kind=kind,expected=b.get('resolved_address'))
   got={**item,'pages':src['pages'],'status':'ok' if src['total'] else 'empty'}
   size=len(json.dumps(got,ensure_ascii=False).encode())
   if size>budget:
    item['status']='limit'
   else:
    checked_rows(got,b)
    item=got
    budget-=size
  except LookupFailure:raise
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

async def lookup(address):
 from mcp import ClientSession
 from mcp.client.streamable_http import streamable_http_client
 import httpx
 bun,ji=address_parts(address)
 source,page='건축HUB 연결',None
 async def read(session):
  nonlocal source,page
  async def call(name,args):
   nonlocal source,page
   source=('인허가 ' if args.get('kind')=='permit' else '')+args.get('type_name','지역 검색')
   page=args.get('page')
   async def request():
    return response_text(await asyncio.wait_for(session.call_tool(name,args),35))
   return await retry_call(request,source,page)
  region=await call('find_region',{'keyword':address,'limit':20})
  candidates=re.findall(r'^(.+?)\s+(\d{5})\s+(\d{5})\s*$',region,re.M)
  if len(candidates)!=1:raise LookupFailure(source,None,'address','지역 후보가 하나가 아닙니다. 시·군·구·동을 확인하세요.')
  label,sigungu,bdong=candidates[0];tokens=address.split()[:-1];parts=label.split()
  if not parts or parts[-1]!=tokens[-1] or any(x not in parts for x in tokens):raise LookupFailure(source,None,'address','입력 주소와 조회 지역 불일치')
  expected=' '.join(parts)+' '+bun+('-'+ji if ji else '')+'번지'
  base={'sigungu_code':sigungu,'bdong_code':bdong,'bun':bun,'ji':ji}
  sources=[]
  for typ in TYPES:
   item=await collect_pages(call,base,typ,expected=expected)
   if typ=='표제부' and not item['rows']:raise LookupFailure(typ,1,'empty','표제부 조회 결과 0건')
   sources.append(item)
  source,page='원천 대조',None
  try:b=core_bundle(address,base,region,sources)
  except ValueError as e:raise LookupFailure(source,None,'validation',str(e)) from None
  await supplement(call,b)
  return b
 async def connect():
  nonlocal source,page
  source,page='건축HUB 연결',None
  try:
   async with httpx.AsyncClient(timeout=35,follow_redirects=True) as http:
    async with streamable_http_client(ENDPOINT,http_client=http) as streams:
     async with ClientSession(*streams[:2]) as session:
      await asyncio.wait_for(session.initialize(),30)
      return await read(session)
  except Exception as e:
   failure=classify(e,source,page)
   if source=='건축HUB 연결' and failure.retryable:raise ConnectionError() from None
   raise failure from None
 b=await retry_call(connect,source,page)
 b['facade_search']=await facade_search(b)
 return b

from .facade import search as facade_search

def core_bundle(address,base,region,sources):
 titles=next(s['rows'] for s in sources if s['type']=='표제부')
 b={'schema_version':1,'input_address':address,'resolved_address':titles[0].get('대지위치','') if titles else '', 'queried_at':datetime.now(timezone.utc).isoformat(),'region':base,'endpoint':ENDPOINT,'sources':sources,'region_response':region}
 b['source_sha256']=canonical_hash({'region_response':region,'sources':[{'type':s['type'],'pages':s['pages']} for s in sources]})
 b['validation']=validate(b)
 if not b['validation']['passed']:raise ValueError('원천 검증 실패: '+json.dumps(b['validation']['errors'],ensure_ascii=False))
 return b
