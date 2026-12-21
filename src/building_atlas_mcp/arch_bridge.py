"""Bounded, parcel-only diagnostics. Never used as title or legal evidence."""
import asyncio,json,re
from datetime import datetime,timezone
from .validate_data import canonical_hash


def verify_context(b):
    ctx=b['arch_context']
    def require(ok):
        if not ok: raise ValueError('ArchHub 참고자료 검증 실패')
    require(isinstance(ctx,dict) and set(ctx)=={'base','mode','queried_at','items','sha256','original_query'})
    require(ctx['base']==b['source_sha256'] and ctx['original_query']==b['queried_at'])
    require(ctx['mode'] in ('auto','full'))
    require(re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z',ctx['queried_at']))
    datetime.fromisoformat(ctx['queried_at'])
    items=ctx['items']
    require(isinstance(items,list) and len(items)<=12)
    for it in items:
        require(isinstance(it,dict) and set(it)=={'tool','status','text','reason'})
        for key,cap in [('tool',100),('status',60),('text',65536),('reason',1024)]:
            require(isinstance(it[key],str) and len(it[key])<=cap)
        require(it['tool'].strip() and re.fullmatch('[a-z_]+',it['status']))
    require(len({it['tool'] for it in items})==len(items))
    require(ctx['sha256']==canonical_hash({k:v for k,v in ctx.items() if k!='sha256'}))


async def attach(b,mode):
    if mode=='off': return {'mode':'off','items':[]}
    from .arch_context import collect_context
    stamp=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    try:
        results=await asyncio.wait_for(collect_context(b,mode),60)
        items=list(results['items'])
    except (ConnectionError,TimeoutError):
        items=[dict(tool='ArchHub',status='failed',text='',reason='참고자료 통신 실패 · 별도 조회 필요')]
    if mode=='full':
        from .arch_rows import fetch_rows
        try: item=await asyncio.wait_for(fetch_rows(b),40)
        except (ConnectionError,TimeoutError):
            item=dict(tool='구조화 원천 대조',status='failed',text='',reason='공식 API 통신 실패')
        items.append(item)
    ctx=dict(base=b['source_sha256'],original_query=b['queried_at'],mode=mode,queried_at=stamp,items=items)
    ctx['sha256']=canonical_hash(ctx)
    verify_context({**b,'arch_context':ctx})
    if len(json.dumps({**b,'arch_context':ctx},ensure_ascii=False).encode())>8*1024*1024:
        raise ValueError('ArchHub 추가자료 포함 용량 초과 · arch_mode=off로 기본 대장만 별도 조회하세요.')
    b['arch_context']=ctx
    return dict(mode=mode,queried_at=stamp,scope='필지 참고자료 · 동별 법령 검토와 별도',items=[{k:i[k] for k in ('tool','status','reason')} for i in items])
