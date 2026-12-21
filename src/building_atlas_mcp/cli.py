"""Command line and stdio entry point; stdout is reserved for MCP in serve mode."""
import argparse,asyncio,json,os,shutil,subprocess,sys
from pathlib import Path
from . import __version__

def main(argv=None):
 p=argparse.ArgumentParser(description='Building Atlas MCP — 사용자별 로컬 건물·조사 작업공간')
 p.add_argument('--version',action='version',version=__version__)
 p.add_argument('--data-dir',type=Path,help='사용자 데이터 폴더. 기본값은 OS별 사용자 데이터 경로.')
 s=p.add_subparsers(dest='command')
 s.add_parser('serve',help='MCP stdio 서버 시작 (기본 명령)')
 s.add_parser('config',help='현재 Python 경로의 MCP 연결 예시 JSON 출력. 실제 클라이언트 설정은 변경하지 않음.')
 s.add_parser('doctor',help='설치·저장·지원범위 확인. 원격 연결 성공 판정 아님.')
 q=s.add_parser('prepare',help='주소만으로 안전조사용 준비자료·조사 건·아틀라스 HTML 생성');q.add_argument('address');q.add_argument('--arch-mode',choices=['off','auto','full'],default='auto')
 q=s.add_parser('lookup');q.add_argument('address');q.add_argument('--arch-mode',choices=['off','auto','full'],default='auto')
 q=s.add_parser('import-bundle');q.add_argument('file',type=Path)
 q=s.add_parser('import-fire-pack');q.add_argument('file',type=Path)
 q=s.add_parser('get-fire-pack');q.add_argument('snapshot_id');q.add_argument('building_pk')
 q=s.add_parser('enrich',help='명시적 사건·법규 근거 조회; 작성자 검토팩과 별도 저장');q.add_argument('snapshot_id');q.add_argument('building_pk');q.add_argument('--incident-year',type=int,required=True);q.add_argument('--law-as-of',required=True)
 q=s.add_parser('get-enrichment');q.add_argument('snapshot_id');q.add_argument('building_pk')
 s.add_parser('list')
 q=s.add_parser('plan');q.add_argument('snapshot_id');q.add_argument('building_pk')
 q=s.add_parser('create-case');q.add_argument('snapshot_id');q.add_argument('building_pk');q.add_argument('--title',default='현장 조사')
 q=s.add_parser('case');q.add_argument('case_id')
 q=s.add_parser('update-check');q.add_argument('case_id');q.add_argument('item_id');q.add_argument('--revision',type=int,required=True);q.add_argument('--note');q.add_argument('--reviewed',choices=['true','false']);q.add_argument('--installation',choices=['unknown','present','absent']);q.add_argument('--performance',choices=['unknown','not_tested','normal','fault'])
 q=s.add_parser('export');q.add_argument('snapshot_id');q.add_argument('--case-id');q.add_argument('--output',type=Path);q.add_argument('--overwrite',action='store_true');q.add_argument('--open',action='store_true')
 a=p.parse_args(argv)
 if a.command in (None,'serve'):
  from .server import create_server
  create_server(a.data_dir).run(transport='stdio');return
 if a.command=='config':
  config={'mcpServers':{'building-atlas':{'command':sys.executable,'args':['-m','building_atlas_mcp','serve']}}}
  if a.data_dir:config['mcpServers']['building-atlas']['env']={'BUILDING_ATLAS_DATA_DIR':str(a.data_dir.resolve())}
  print(json.dumps(config,ensure_ascii=False,indent=2));return
 from .service import AtlasService
 service=AtlasService(a.data_dir)
 try:
  if a.command=='doctor':result=service.status()
  elif a.command=='prepare':result=asyncio.run(service.prepare_inspection(a.address,a.arch_mode))
  elif a.command=='lookup':result=asyncio.run(service.lookup(a.address,a.arch_mode))
  elif a.command=='import-bundle':
   if a.file.stat().st_size>8*1024*1024:raise ValueError('8MB 반입 상한 초과')
   result=service.import_bundle(json.loads(a.file.read_text(encoding='utf-8')))
  elif a.command=='import-fire-pack':
   if a.file.stat().st_size>4*1024*1024:raise ValueError('4MB fire pack limit')
   result=service.import_fire_pack(json.loads(a.file.read_text(encoding='utf-8')))
  elif a.command=='get-fire-pack':result=service.get_fire_pack(a.snapshot_id,a.building_pk)
  elif a.command=='enrich':result=asyncio.run(service.enrich(a.snapshot_id,a.building_pk,a.incident_year,a.law_as_of))
  elif a.command=='get-enrichment':result=service.get_enrichment(a.snapshot_id,a.building_pk)
  elif a.command=='list':result={'retrieval_notice':'저장본 · queried_at 기준, 새 조회 아님','snapshots':service.list_snapshots(),'cases':service.list_cases()}
  elif a.command=='plan':result=service.inspect_plan(a.snapshot_id,a.building_pk)
  elif a.command=='create-case':result=service.create_case(a.snapshot_id,a.building_pk,a.title)
  elif a.command=='case':result=service.get_case(a.case_id)
  elif a.command=='update-check':
   patch={k:getattr(a,k) for k in ['note','installation','performance'] if getattr(a,k) is not None}
   if a.reviewed is not None:patch['reviewed']=a.reviewed=='true'
   result=service.update_check(a.case_id,a.item_id,a.revision,patch)
  elif a.command=='export':
   if a.output and a.output.exists() and not a.overwrite:raise ValueError('출력 파일이 이미 있습니다. --overwrite를 명시하세요.')
   result=service.export_html(a.snapshot_id,a.case_id)
   if a.output:
    a.output.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(result['path'],a.output);result['copied_to']=str(a.output.resolve())
   if a.open:
    target=str(a.output.resolve()) if a.output else result['path']
    if os.name=='nt':os.startfile(target)
    elif sys.platform=='darwin':subprocess.run(['open',target],check=True)
    else:subprocess.run(['xdg-open',target],check=True)
  print(json.dumps(result,ensure_ascii=False,indent=2))
 except (ValueError,OSError,ConnectionError,TimeoutError) as e:
  print(json.dumps({'error':str(e),'cached_result_substituted':False,**(e.details() if hasattr(e,'details') else {})},ensure_ascii=False),file=sys.stderr);raise SystemExit(1)

if __name__=='__main__':main()
