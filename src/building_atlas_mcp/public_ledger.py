"""Supplemental ArchHub evidence. Parcel permits never become title facts."""
import re
from datetime import datetime
from .normalize_data import parse_table
from .validate_data import canonical_hash, ws

PK = '관리건축물대장PK'
PARENT = '관리상위건축물대장PK'
PERMIT = '관리허가대장PK'


def core(b, typ):
    return next(s['rows'] for s in b['sources'] if s['type'] == typ)


def requested(b):
    specs = [('ledger', '기본개요'), ('permit', '기본개요')]
    if any(r['대장구분코드명'] == '집합' for r in core(b,'표제부')):
        specs.extend([('ledger','전유부'), ('ledger','전유공용면적')])
    return specs


def require(ok):
    if not ok:
        raise ValueError('추가 자료 검증 실패')


def checked_rows(item,b):
    pages = item['pages']
    require(set(item)=={'kind','type','pages','status'} and isinstance(pages,list))
    if item['status'] in ('failed','rejected','limit'):
        require(not pages)
        return []
    require(0 < len(pages) <= 100 and len(set(pages)) == len(pages))
    permit = item['kind']=='permit'
    region = b['region']
    rows = []
    total = None
    for index, text in enumerate(pages,1):
        p = parse_table(text,permit=permit)
        if total is None:
            total = p['total']
        require(p['type']==item['type'] and p['page']==index and p['total']==total)
        require(p['rows'] or (total == 0 and len(pages)==1))
        if 'sigungu_code' in p:
            require(all(p[k]==region[k] for k in ('sigungu_code','bdong_code')))
        rows.extend(p['rows'])
    require(len(rows)==total and item['status']==('ok' if rows else 'empty'))
    require(len({canonical_hash(r) for r in rows})==len(rows))
    if item['type']!='전유공용면적':
        require(len({r[PERMIT if permit else PK] for r in rows})==len(rows))
    for r in rows:
        require(ws(r['대지위치'])==ws(b['resolved_address']) and r['대지구분코드']=='0')
        for label,key in [('번','bun'),('지','ji')]:
            require(re.fullmatch('[0-9]{1,4}',r[label]) and int(r[label])==int(region[key] or '0'))
        if item['type']!='기본개요':
            require(r['대장구분코드명']=='집합' and r['대장종류코드명']=='전유부')
    return rows


def verify(b):
    data=b['public_ledger']
    require(set(data)=={'base','queried_at','items','sha256'} and data['base']==b['source_sha256'])
    require(re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:[.][0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})',data['queried_at']))
    require(datetime.fromisoformat(data['queried_at']).tzinfo is not None)
    require(data['sha256']==canonical_hash({k:v for k,v in data.items() if k!='sha256'}))
    require(isinstance(data['items'],list) and [(i['kind'],i['type']) for i in data['items']]==requested(b))
    return [checked_rows(i,b) for i in data['items']]


def link(b, tables):
    if len(tables)<4:
        return []
    basic,_,units,areas=tables
    index={r[PK]:r for r in basic}
    titles={r[PK]:r for r in core(b,'표제부')}
    by_unit={r[PK]:r for r in units}
    floor_keys={(r[PK],r.get('층구분코드명'),r.get('층번호')) for r in core(b,'층별개요')}
    linked=[]
    for row in areas:
        uid=row[PK]
        child=index.get(uid,{})
        parent=child.get(PARENT)
        if uid not in by_unit or parent not in titles or parent not in index:
            continue
        unit=by_unit[uid]
        chain=(titles[parent],index[parent],child,unit,row)
        if any(x.get('대장구분코드명')!='집합' or x.get('대장종류코드명')!=kind
               for x,kind in zip(chain,['표제부','표제부','전유부','전유부','전유부'])):
            continue
        if any(len({ws(x[k]) for x in chain if x.get(k)})>1 for k in ('도로명대지위치','동명칭')):
            continue
        if not all(row.get(k) and row[k]==unit.get(k) for k in ('호명칭','층구분코드명','층번호')):
            continue
        if (parent,row['층구분코드명'],row['층번호']) not in floor_keys:
            continue
        if row.get('전유공용구분코드명') not in ('전유','공용') or not re.fullmatch(r'[0-9]{1,10}(?:[.][0-9]{1,8})?',row.get('면적','')):
            continue
        linked.append((parent,row))
    return linked


def summary(b):
    tables=verify(b)
    pairs=link(b,tables)
    return {'public_ledger_summary':{
        'sources':[{'kind':i['kind'],'type':i['type'],'status':i['status'],
                    'count':len(rows) if i['status'] in ('ok','empty') else None}
                   for i,rows in zip(b['public_ledger']['items'],tables)],
        'linked_units':len({r[PK] for _,r in pairs}) if len(tables)==4 and all(i['status'] in ('ok','empty') for i in (b['public_ledger']['items'][j] for j in (0,2,3))) else None,
        'linked_area_rows':len(pairs) if len(tables)==4 and b['public_ledger']['items'][3]['status'] in ('ok','empty') else None,
        'held_area_rows':len(tables[3])-len(pairs) if len(tables)==4 and b['public_ledger']['items'][3]['status'] in ('ok','empty') else None,
        'scope':'전유·공용은 대장 기재이며 영업장 경계나 현장 상태가 아닙니다. 인허가는 필지 참고용입니다.'}}
