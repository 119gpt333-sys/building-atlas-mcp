"""Author-reviewed fire packs, never an automatic legal decision engine."""
from copy import deepcopy
from datetime import date
from urllib.parse import urlsplit
import json
import re


def _date(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',value):
        raise ValueError('Date must be literal YYYY-MM-DD')
    return date.fromisoformat(value)


def validate_pack(pack, bundle, snapshot_id=None):
    """Validate bindings and evidence structure, not the truth of legal claims."""
    def text(value):
        return isinstance(value,str) and bool(value.strip())
    def strings(value):
        return isinstance(value,list) and all(text(x) for x in value)
    def citation(c):
        if not all(text(c[k]) for k in ('title','provision','quote','effective_date','url')):raise ValueError('Incomplete official citation')
        _date(c['effective_date'])
        u=urlsplit(c['url']); host=u.hostname or ''
        if u.scheme!='https' or not host.endswith('.go.kr') or u.username or u.password:raise ValueError('Official HTTPS government citation required')
    try:
        if len(json.dumps(pack,allow_nan=False,ensure_ascii=False,separators=(',',':')).encode('utf-8'))>4*1024*1024:
            raise ValueError('Fire pack exceeds 4MB')
        if type(pack['schema_version']) is not int or pack['schema_version']!=1:
            raise ValueError('Fire pack schema_version must be 1')
        pks=[r['관리건축물대장PK'] for s in bundle.get('sources',[]) if s['type']=='표제부' for r in s['rows']] or [r['building_pk'] for r in bundle.get('buildings',[])]
        if pack['source_sha256']!=bundle['source_sha256'] or pack['building_pk'] not in pks or (snapshot_id is not None and pack['snapshot_id']!=snapshot_id):
            raise ValueError('Fire pack source/snapshot/PK mismatch')
        if not re.fullmatch('[0-9a-f]{64}',pack['source_sha256']) or not text(pack['snapshot_id']) or not text(pack['pack_id']):
            raise ValueError('Fire pack identifiers invalid')
        if type(pack['revision']) is not int or pack['revision']<0:raise ValueError('Invalid revision')
        _date(pack['as_of'])
        if 'building_display_name' in pack:
            alias = pack['building_display_name']
            if (not isinstance(alias,dict) or set(alias)!={'name','source_url'}
                    or not isinstance(alias['name'],str) or not re.fullmatch(r'[^\x00-\x1f\x7f\u0085\u2028\u2029]{1,120}',alias['name'])
                    or not alias['name'].strip(' \t\r\n\u00a0\u3000\ufeff')
                    or not isinstance(alias['source_url'],str)
                    or not re.fullmatch(r'https://(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,63}(?:/[!-~]*)?',alias['source_url'])
                    or '\\' in alias['source_url'] or len(alias['source_url'])>1000):
                raise ValueError('Invalid supplemental building name or source URL')
        if not isinstance(pack['equipment'],list) or not 1<=len(pack['equipment'])<=200:raise ValueError('Equipment must contain 1..200 items')
        floors=[r for s in bundle.get('sources',[]) if s['type']=='층별개요' for r in s['rows']]
        ids=set()
        for e in pack['equipment']:
            if not text(e['id']) or e['id'] in ids or not text(e['name']):raise ValueError('Equipment ids must be unique')
            ids.add(e['id'])
            for a in [e['applicability']]+[e['axes'][k] for k in ('historical','current','changed_use')]:
                if a['status'] not in ('pending','candidate','conditional','required','not_required') or not text(a['reason']) or not isinstance(a['citations'],list):raise ValueError('Invalid applicability axis')
                if a['status'] in ('conditional','required','not_required') and not a['citations']:raise ValueError('Official evidence required for legal conclusion')
                if not strings(a['conditions']):raise ValueError('Conditions must be a text list')
                for c in a['citations']:citation(c)
            for key in ('technical_citations','exception_citations','classification_citations'):
                if key in e:
                    if not isinstance(e[key],list):raise ValueError('Citations must be a list')
                    for c in e[key]:citation(c)
            if not isinstance(e['floor_rows'],list) or any(type(i) is not int or i<0 or i>=len(floors) or floors[i]['관리건축물대장PK']!=pack['building_pk'] for i in e['floor_rows']):raise ValueError('Floor row binding mismatch')
            if not text(e['priority']) or not strings(e['documents']) or not strings(e['physical_checks']):raise ValueError('Field plan missing')
            if not all(text(e['controlled_test'][k]) for k in ('authorization','isolation','stop_conditions','restoration')):raise ValueError('Controlled test safety plan incomplete')
            if e['installation'] not in ('unknown','present','absent') or e['performance'] not in ('unknown','not_tested','normal','fault'):raise ValueError('Invalid field state')
            if type(e['reviewed']) is not bool or not isinstance(e['reviewed_by'],str) or (e['reviewed'] and not text(e['reviewed_by'])):raise ValueError('Reviewed author required')
            if not isinstance(e['note'],str) or len(e['note'])>12000:raise ValueError('Invalid field note')
            notes=e.get('floor_notes',{})
            flags=e.get('floor_flags',{})
            allowed={str(i) for i in e['floor_rows']}
            if not isinstance(notes,dict) or any(k not in allowed or not isinstance(v,str) or not 0<len(v)<=2000 for k,v in notes.items()):
                raise ValueError('Invalid floor note')
            if not isinstance(flags,dict) or any(k not in allowed or (v is not True and v not in ('서류 요청','현장 확인','조치 요청','재방문')) for k,v in flags.items()):
                raise ValueError('Invalid floor flag')
        if 'priority_analysis' in pack:
            a=pack['priority_analysis']
            if type(a['schema_version']) is not int or a['schema_version']!=1 or not text(a['selection_basis']):raise ValueError('Invalid priority schema/basis')
            if not isinstance(a['selected'],list) or not 5<=len(a['selected'])<=10:raise ValueError('Five to ten authored priority items required')
            seen=set(); ranks=set()
            for item in a['selected']:
                if not text(item['equipment_id']) or item['equipment_id'] not in ids or item['equipment_id'] in seen or type(item['rank']) is not int or item['rank'] not in range(1,len(a['selected'])+1) or item['rank'] in ranks or not text(item['reason']):raise ValueError('Invalid priority identity/rank/reason')
                if 'summary' in item:
                    s=item['summary']
                    if not isinstance(s,dict) or set(s)!={'name','basis','check'} or any(not text(s[k]) or len(s[k])>limit or any(c in s[k] for c in '\r\n\u2028\u2029') for k,limit in (('name',40),('basis',90),('check',90))):raise ValueError('Invalid priority summary')
                if 'advisory' in item:
                    s=item['advisory']
                    if not isinstance(s,dict) or set(s)!={'meaning','assessment'} or any(not isinstance(s[k],str) or not re.search(r'[^\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]',s[k]) or len(s[k])>320 or any(c in s[k] for c in '\r\n\u2028\u2029\v\f\x85\x1c\x1d\x1e') for k in ('meaning','assessment')):raise ValueError('Invalid priority advisory')
                seen.add(item['equipment_id']);ranks.add(item['rank'])
                if 'installation_basis' in item:
                    value=item['installation_basis']
                    if (not isinstance(value,str) or len(value)>220 or
                        not re.search(r'[^\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]',value) or
                        any(c in value for c in '\r\n\u2028\u2029\v\f\x85\x1c\x1d\x1e')):
                        raise ValueError('Invalid priority installation basis')
                for k in ('target_locations','critical_checks','evidence'):
                    if not strings(item[k]) or not item[k]:raise ValueError('Empty priority list')
            if not isinstance(a['essential_checks'],list) or not a['essential_checks']:raise ValueError('Essential checks required')
            checks=set()
            for item in a['essential_checks']:
                if not all(text(item[k]) for k in ('id','title','reason')) or item['id'] in checks:raise ValueError('Invalid essential check')
                checks.add(item['id'])
                for k in ('locations','checks','evidence'):
                    if not strings(item[k]) or not item[k]:raise ValueError('Empty essential list')
            if not strings(a['limitations']) or not a['limitations']:raise ValueError('Limitations required')
        return deepcopy(pack)
    except (KeyError,TypeError,AttributeError) as exc:
        raise ValueError('Incomplete fire pack schema') from exc

CATALOG = ['소화기구','자동소화장치','옥내소화전','스프링클러설비','간이스프링클러설비','물분무등소화설비','옥외소화전','자동화재탐지설비','비상경보설비','비상방송설비','자동화재속보설비','피난기구','유도등·유도표지','비상조명등','소화용수설비','제연설비','연결송수관설비','연결살수설비','비상콘센트설비','무선통신보조설비']

def default_pack(bundle, snapshot_id, pk):
    pending = {'status':'pending','reason':'판정보류: 공식 설치범위·시점별 근거 미확보','conditions':[], 'citations':[]}
    floors = [i for s in bundle.get('sources',[]) if s['type']=='층별개요' for i,r in enumerate(s['rows']) if r['관리건축물대장PK']==pk]
    return {'schema_version':1,'pack_id':'candidate-'+pk,'revision':0,'snapshot_id':snapshot_id,'source_sha256':bundle['source_sha256'],'building_pk':pk,'as_of':bundle['queried_at'][:10],'author':'','catalog_only':True,'summary':'범용 검토 후보 목록이며 건물별 법규 조사 결론이 아닙니다. 모든 설비 판정보류.','equipment':[{'id':'candidate-'+str(i),'name':name,'applicability':deepcopy(pending),'axes':{axis:deepcopy(pending) for axis in ('historical','current','changed_use')},'floor_rows':floors[:],'priority':'미평가','documents':['허가·소방동의·완공·용도변경 서류 및 설비 도면'],'physical_checks':['도면과 실물 위치·수량 대조'],'controlled_test':{'authorization':'관리자 승인 및 전문인력 확보 전 시험 금지','isolation':'경보·방송·승강기·방화구획 연동 영향 사전 확인','stop_conditions':'재실자 안전 또는 설비 이상 시 즉시 중단','restoration':'격리 해제·정상 감시·복구 기록 확인'},'installation':'unknown','performance':'unknown','reviewed':False,'reviewed_by':'','note':''} for i,name in enumerate(CATALOG)]}
