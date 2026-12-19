"""Read-only public archhub MCP adapter. Never substitutes cache on failure."""
import asyncio,json,re
from datetime import datetime,timezone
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

async def collect_pages(call,base,typ,page_size=100,*,kind='ledger'):
 rows=[];pages=[];total=None;chars=0
 for page in range(1,101):
  raw=await call('building_data',dict(base,kind=kind,type_name=typ,max_rows=page_size,page=page))
  chars+=len(raw)
  if chars>MAX_CHARS:raise ValueError('원천자료 크기 안전상한 초과')
  p=parse_table(raw,permit=kind=='permit')
  if p.get('format')=='typed-not-found-v1' and any(p[k]!=base.get(k) for k in ('sigungu_code','bdong_code')):raise ValueError('빈 결과 지역코드 불일치')
  if p['type']!=typ or p['page']!=page:raise ValueError('응답 유형·페이지 불일치')
  if total is None:total=p['total']
  if total!=p['total'] or raw in pages:raise ValueError('조회 중 전체 건수 변경 또는 페이지 반복')
  pages.append(raw);rows.extend(p['rows'])
  if len(rows)>=total:
   if len(rows)!=total:raise ValueError('수집 건수 초과')
   return {'type':typ,'total':total,'rows':rows,'pages':pages,'parser':p['format']}
  if not p['rows']:raise ValueError('전체건수 도달 전 빈 페이지')
 raise ValueError('페이지 안전상한 초과')

async def supplement(call,b):
 from .public_ledger import requested, checked_rows
 items=[]
 # Bound collection cost; never export a truncated or mismatched page set.
 budget=min(2*1024*1024,8*1024*1024-len(json.dumps(b,ensure_ascii=False).encode())-32768)
 for kind,typ in requested(b):
  item={'kind':kind,'type':typ,'status':'failed','pages':[]}
  try:
   src=await asyncio.wait_for(collect_pages(call,b['region'],typ,kind=kind),15)
   got={**item,'pages':src['pages'],'status':'ok' if src['total'] else 'empty'}
   size=len(json.dumps(got,ensure_ascii=False).encode())
   if size>budget:
    item['status']='limit'
   else:
    checked_rows(got,b)
    item=got
    budget-=size
  except (ValueError,TypeError,KeyError):item['status']='rejected'
  except Exception:pass  # optional source unavailable; no server error text in files
  items.append(item)
 extra={'base':b['source_sha256'],'queried_at':datetime.now(timezone.utc).isoformat(),'items':items}
 b['public_ledger']={**extra,'sha256':canonical_hash(extra)}

async def lookup(address):
 from mcp import ClientSession
 from mcp.client.streamable_http import streamable_http_client
 import httpx
 bun,ji=address_parts(address)
 async with httpx.AsyncClient(timeout=httpx.Timeout(90,read=120),follow_redirects=True) as http:
  async with streamable_http_client(ENDPOINT,http_client=http) as streams:
   async with ClientSession(streams[0],streams[1]) as session:
    await session.initialize()
    async def call(name,args):
     for attempt in range(3):
      try:
       r=await asyncio.wait_for(session.call_tool(name,args),100)
       structured=getattr(r,'structuredContent',None)
       texts=[x.text for x in r.content if getattr(x,'type','')=='text']
       text=structured.get('result') if isinstance(structured,dict) else None
       if not isinstance(text,str):
        if len(texts)!=1:raise ValueError('MCP 원문 텍스트 형식 변경')
        text=texts[0]
       if getattr(r,'isError',False):
        if any(x in text for x in ['SERVICETIMEOUT_ERROR','EXTERNAL_API_ERROR','서비스 연결실패']):raise ConnectionError('상위 건축자료 API 일시 장애')
        raise ValueError('상위 MCP 조회 실패: '+text[:240])
       if len(text)>MAX_CHARS:raise ValueError('원천 응답 크기 초과')
       return text
      except (TimeoutError,ConnectionError,httpx.TransportError):
       if attempt==2:raise
       await asyncio.sleep(attempt+1)
    region=await call('find_region',{'keyword':address,'limit':20})
    candidates=re.findall(r'^(.+?)\s+(\d{5})\s+(\d{5})\s*$',region,re.M)
    if len(candidates)!=1:raise ValueError('지역 후보가 하나가 아닙니다. 시·군·구·동을 명확하게 입력하세요.')
    _,sigungu,bdong=candidates[0];base={'sigungu_code':sigungu,'bdong_code':bdong,'bun':bun,'ji':ji}
    sources=[await collect_pages(call,base,t) for t in TYPES]
    b=core_bundle(address,base,region,sources)
    await supplement(call,b)
    b["facade_search"] = await facade_search(b)
 return b

from .facade import search as facade_search

def core_bundle(address,base,region,sources):
 titles=next(s['rows'] for s in sources if s['type']=='표제부')
 b={'schema_version':1,'input_address':address,'resolved_address':titles[0].get('대지위치','') if titles else '', 'queried_at':datetime.now(timezone.utc).isoformat(),'region':base,'endpoint':ENDPOINT,'sources':sources,'region_response':region}
 b['source_sha256']=canonical_hash({'region_response':region,'sources':[{'type':s['type'],'pages':s['pages']} for s in sources]})
 b['validation']=validate(b)
 if not b['validation']['passed']:raise ValueError('원천 검증 실패: '+json.dumps(b['validation']['errors'],ensure_ascii=False))
 return b
