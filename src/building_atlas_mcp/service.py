"""Application boundary shared by MCP and CLI."""
import copy,hashlib,json,os,re,sys,uuid
from pathlib import Path
from . import __version__
from .validate_data import validate
from .inspections import build_plan
from .providers import fetch_incident_lane, fetch_law_lane

def default_data_dir():
 configured=os.environ.get('BUILDING_ATLAS_DATA_DIR')
 if configured:return Path(configured).expanduser().resolve()
 if sys.platform=='win32':return Path(os.environ.get('LOCALAPPDATA',str(Path.home()/'AppData'/'Local')))/'BuildingAtlasMCP'
 if sys.platform=='darwin':return Path.home()/'Library'/'Application Support'/'BuildingAtlasMCP'
 return Path(os.environ.get('XDG_DATA_HOME',str(Path.home()/'.local'/'share')))/'building-atlas-mcp'

class AtlasService:
 def __init__(self,root=None,*,incident_provider=fetch_incident_lane,law_provider=fetch_law_lane):
  from .store import Store
  self.root=Path(root) if root is not None else default_data_dir()
  self.root.mkdir(parents=True,exist_ok=True)
  if os.name=='posix':self.root.chmod(0o700)
  self.exports=self.root/'exports';self.exports.mkdir(exist_ok=True)
  self.store=Store(self.root)
  self.incident_provider=incident_provider
  self.law_provider=law_provider
 async def enrich(self,snapshot_id,building_pk,incident_year,law_as_of):
  """Explicit upstream action. Never called by opening/exporting a case."""
  from .enrichment import collect,save_enrichment
  b=self.get_snapshot(snapshot_id)
  result=await collect(b,snapshot_id,building_pk,incident_year,law_as_of,incident_provider=self.incident_provider,law_provider=self.law_provider)
  save_enrichment(self.root,result,b,snapshot_id,building_pk)
  saved=self.get_enrichment(snapshot_id,building_pk)
  if saved!=result:raise ValueError('Enrichment readback mismatch')
  return saved
 def get_enrichment(self,snapshot_id,building_pk):
  from .enrichment import read_enrichment
  return read_enrichment(self.root,self.get_snapshot(snapshot_id),snapshot_id,building_pk)
 def status(self):
  return {'name':'Building Atlas MCP','version':__version__,'transport':'local stdio','data_dir':str(self.root.resolve()),**self.store.counts(),'scope':'일반 지번 / 일반건축물 및 집합 표제부·층별개요','legal_status':'not_determined','privacy':'사용자 PC 로컬 저장. 조회 주소는 공개 건축HUB MCP로 전송. 업무기록은 상위 조회로 전송하지 않음.','limitations':['도로명·산번지·전유부 직접조회 미지원','법정 설치대상·위반·처분 자동확정 없음','사진·도면 파일 첨부 및 다중사용자 원격공유 미지원','공공 원천·상위 MCP 가용성에 의존; 공식 발급본 아님']}
 def import_bundle(self,bundle):
  if not isinstance(bundle,dict):raise ValueError('대장 bundle 객체가 필요합니다.')
  if type(bundle.get('schema_version')) is not int or bundle['schema_version']!=1:raise ValueError('지원하지 않는 대장 스키마 버전입니다.')
  from datetime import datetime
  try:
   stamp=datetime.fromisoformat(bundle.get('queried_at','').replace('Z','+00:00'))
   if stamp.tzinfo is None:raise ValueError('시간대 누락')
  except (ValueError,TypeError,AttributeError) as e:raise ValueError('조회시각은 시간대가 있는 ISO 날짜·시간이어야 합니다.') from e
  try:
   if len(json.dumps(bundle,ensure_ascii=False).encode())>8*1024*1024:raise ValueError('8MB 자료 상한 초과')
   result=validate(bundle)
  except (TypeError,KeyError,AttributeError,IndexError) as e:raise ValueError('대장 스키마·필드 형식이 올바르지 않습니다.') from e
  if not result['passed']:raise ValueError('원천 검증 실패: '+json.dumps(result['errors'],ensure_ascii=False))
  b=copy.deepcopy(bundle)
  if b.get('validation')!=result and b.get('validation') is not None:b['previous_validation']=b['validation']
  b['validation']=result
  return self.store.import_snapshot(b)
 async def lookup(self,address,arch_mode="auto",expected_road=None,expected_name=None):
  from .collector import lookup
  if arch_mode not in ('auto','full','off'):raise ValueError('arch_mode: auto, full, off')
  b=await lookup(address,diagnose_empty=True) if arch_mode=='full' else await lookup(address)
  check={}
  if expected_road is not None or expected_name is not None:
   from .collector import match_titles,LookupFailure
   titles=next(s['rows'] for s in b['sources'] if s['type']=='표제부')
   keys=match_titles(titles,expected_road,expected_name)
   if not keys:raise LookupFailure('표제부 대상 대조',None,'address','동일 표제부에서 도로명·건물명 조건 확인 불가 · 저장 중단')
   check={'matched_building_pks':keys,'scope_notice':'조건 일치 후보입니다. 조회본은 전체 필지이며 개별 동은 별도 확인하세요.'}
  from .arch_bridge import attach
  arch_summary=await attach(b,arch_mode)
  from .public_ledger import summary
  extra=summary(b) if 'public_ledger' in b else {}
  return {**self.import_bundle(b),**extra,**check,'arch_summary':arch_summary}
 async def prepare_inspection(self,address,arch_mode="auto"):
  """Address-only workflow: live lookup, unknown-state cases, real Atlas HTML."""
  from .collector import address_parts
  if not isinstance(address,str) or len(address)>240:raise ValueError('240자 이내 지번주소를 입력하세요.')
  normalized=re.sub(r'(동|읍|면|리)(?=[1-9]\d{0,3}(?:-[1-9]\d{0,3})?$)',r'\1 ',address.strip())
  address_parts(normalized)
  snapshot=await self.lookup(normalized) if arch_mode=='auto' else await self.lookup(normalized,arch_mode)
  sid=snapshot.get('snapshot_id') or snapshot['id'];b=self.get_snapshot(sid)
  titles=next(s['rows'] for s in b['sources'] if s['type']=='표제부')
  results=[];errors=[]
  for row in titles:
   pk=row['관리건축물대장PK'];entry={'building_pk':pk,'name':row.get('동명칭') or row.get('건물명') or pk,'case_id':None,'artifact':None}
   try:
    entry['incident_review']=self.inspect_plan(sid,pk)['incident_review']
    case=self.create_case(sid,pk,'화재안전조사 준비');entry['case_id']=case['id']
    entry['artifact']=self.export_html(sid,case['id'])
   except (ValueError,OSError) as e:errors.append({'building_pk':pk,'case_id':entry['case_id'],'error':str(e)})
   results.append(entry)
  paths=[r['artifact']['path'] for r in results if r['artifact']]
  return {'status':'completed' if not errors else 'partial' if paths else 'failed','incident_review_status':'pending' if paths else 'not_started',**({'public_ledger_summary':snapshot['public_ledger_summary']} if 'public_ledger_summary' in snapshot else {}),'arch_summary':snapshot.get('arch_summary'),'legal_review_status':'not_assessed_by_prepare','requested_address':address,'query_address':normalized,'resolved_address':b['resolved_address'],'snapshot_id':sid,'building_count':len(titles),'prepared_count':len(paths),'results':results,'html_paths':paths,'html_path':paths[0] if len(titles)==1 and paths else None,'case_id':results[0]['case_id'] if len(titles)==1 else None,'defaults':{'installation':'unknown','performance':'unknown','reviewed':False},'legal_status':'not_determined','errors':errors,'notes':['공통 조사준비 권고와 원천 대장입니다. 실제 설치·작동·법적 의무는 미확인입니다.','한 주소에 여러 동이 있으면 동별 조사 건과 HTML을 생성합니다.','반복 실행은 새 조사 건을 만듭니다. 일부 실패 시 반환된 case_id로 이어서 처리하고 완료라고 보고하지 마세요.']}
 def get_fire_pack(self,snapshot_id,building_pk):
  from .fire import default_pack
  b=self.get_snapshot(snapshot_id)
  if building_pk not in self.store._building_pks(b):raise ValueError('Fire pack building PK mismatch')
  return self.store.get_fire_pack(snapshot_id,building_pk) or default_pack(b,snapshot_id,building_pk)
 def import_fire_pack(self,pack):return self.store.import_fire_pack(pack)
 def list_snapshots(self,limit=50):return self.store.list_snapshots(limit)
 def list_cases(self,limit=50):return self.store.list_cases(limit)
 def get_snapshot(self,snapshot_id):return self.store.get_snapshot(snapshot_id)
 def inspect_plan(self,snapshot_id,building_pk):
  from .incident_review import review
  plan=build_plan(self.get_snapshot(snapshot_id),building_pk)
  plan['incident_review']=review(snapshot_id,plan,self.get_enrichment(snapshot_id,building_pk))
  return plan
 def create_case(self,snapshot_id,building_pk,title='현장 조사'):
  if not isinstance(title,str) or not title.strip() or len(title)>200:raise ValueError('조사 제목은 1~200자입니다.')
  plan=self.inspect_plan(snapshot_id,building_pk)
  return self.store.create_case(snapshot_id,building_pk,title,plan['checks'])
 def get_case(self,case_id):return self.store.get_case(case_id)
 def update_check(self,case_id,item_id,expected_revision,patch):return self.store.update_check(case_id,item_id,expected_revision,patch)
 def export_html(self,snapshot_id,case_id=None):
  from .render import render
  b=self.get_snapshot(snapshot_id);case=None
  if case_id:
   case=self.get_case(case_id)
   if case['snapshot_id']!=snapshot_id:raise ValueError('조사 건과 조회본이 일치하지 않습니다.')
   case={**case,'source_sha256':b['source_sha256']}
  evidence=[value for pk in self.store._building_pks(b) if (value:=self.get_enrichment(snapshot_id,pk)) is not None]
  text=render(b,case,[self.get_fire_pack(snapshot_id,pk) for pk in self.store._building_pks(b)],snapshot_id=snapshot_id,enrichments=evidence)
  artifact=uuid.uuid4().hex;target=self.exports/(artifact+'.html');tmp=self.exports/(artifact+'.pending')
  with tmp.open('x',encoding='utf-8') as f:f.write(text);f.flush();os.fsync(f.fileno())
  os.replace(tmp,target)
  return {'artifact_id':artifact,'path':str(target.resolve()),'resource_uri':'atlas://exports/'+artifact,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'snapshot_id':snapshot_id,'case_id':case_id,'privacy':'현장기록이 포함될 수 있는 개인 파일입니다. 파일을 가진 사람은 내용을 볼 수 있습니다.','snapshot_only':True}
 def read_artifact(self,artifact_id):
  if not isinstance(artifact_id,str) or not re.fullmatch('[0-9a-f]{32}',artifact_id):raise ValueError('지원하는 산출물 ID가 아닙니다.')
  p=self.exports/(artifact_id+'.html')
  if not p.is_file() or p.is_symlink():raise ValueError('산출물이 없거나 안전한 파일이 아닙니다.')
  return p.read_text(encoding='utf-8')
