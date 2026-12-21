"""Fail-closed source/identity/coverage checks; never alter source values."""
import argparse,hashlib,json,re
from decimal import Decimal,InvalidOperation
from pathlib import Path
REQUIRED={'총괄표제부','표제부','층별개요','부속지번','오수정화시설','지역지구구역'}
def canonical_hash(value):
 return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def evidence(bundle):
 return {'region_response':bundle.get('region_response',''),'sources':[{'type':s['type'],'pages':s.get('pages',[])} for s in bundle.get('sources',[])]}
def ws(text):return ' '.join(text.split())
def region_matches(label,raw):
 rows=re.findall(r'^([^\n]+?)[ \t]+([0-9]{5})[ \t]+([0-9]{5})[ \t]*\r?$',raw,re.M)
 count=re.match(r'^총 ([0-9]+)건\s',raw)
 if count and count[1]!=str(len(rows)):return []
 if len(rows)<=1:return rows
 if not count or len(rows)>=20 or len(label.split())<3:return []
 return [row for row in rows if ws(row[0])==ws(label)]

def validate(bundle):
 errors=[];warnings=['공식 발급본이 아닌 공개자료 재구성입니다.','현행 법정서식 세부 배치·치수는 미대조입니다.','위반건축물·소유자·변동사항·현황도는 이 조회로 확인하지 않습니다.','원천 생성일자는 조회시각 및 최신 현황 보증일과 다릅니다.']
 sources=bundle.get('sources',[])
 if {s['type'] for s in sources}!=REQUIRED:errors.append('필수 6종 자료 미수집 또는 지원하지 않는 유형')
 if len({s['type'] for s in sources})!=len(sources):errors.append('중복 자료 유형')
 if not re.fullmatch('[a-f0-9]{64}',bundle.get('source_sha256','')):errors.append('원천 해시 누락·형식 오류')
 elif canonical_hash(evidence(bundle))!=bundle['source_sha256']:errors.append('원천 해시 불일치')
 from .normalize_data import parse_table
 for s in sources:
  typ=s['type'];pages=s.get('pages',[])
  if not pages:errors.append(typ+': 원천 페이지 미보존');continue
  if len(set(pages))!=len(pages):errors.append(typ+': 원천 페이지 반복')
  try:
   parsed=[parse_table(text) for text in pages]
   if any(p.get('format')=='typed-not-found-v1' and any(p[k]!=bundle.get('region',{}).get(k) for k in ('sigungu_code','bdong_code')) for p in parsed):errors.append(typ+': 빈 결과 지역 코드 불일치')
   if any(p['type']!=typ or p['page']!=i+1 or p['total']!=s['total'] for i,p in enumerate(parsed)):errors.append(typ+': 원천 유형·페이지·총건수 불일치')
   if any(not p['rows'] for p in parsed[:-1]) or (len(parsed)>1 and not parsed[-1]['rows']):errors.append(typ+': 중간·마지막 빈 페이지')
   if [r for p in parsed for r in p['rows']]!=s['rows']:errors.append(typ+': 원천 재파싱 결과 불일치')
  except (ValueError,KeyError,TypeError):errors.append(typ+': 원천 재파싱 실패')
  if len(s['rows'])!=s['total']:errors.append(typ+': 전체 건수 불일치')
  if len({canonical_hash(r) for r in s['rows']})!=len(s['rows']):errors.append(typ+': 동일 원천 행 중복')
 # Bind input, unique region code response, query parameters, and every source lot.
 region=bundle.get('region',{});region_raw=bundle.get('region_response','')
 candidates=region_matches(bundle.get('input_address','').rsplit(None,1)[0] if bundle.get('input_address','').strip() else '',region_raw)
 expected_address=''
 match=re.fullmatch(r'(.+(?:동|읍|면|리|[1-9][0-9]?가))\s+([1-9]\d{0,3})(?:-([1-9]\d{0,3}))?\s*',bundle.get('input_address',''))
 if len(candidates)!=1 or not match:errors.append('주소·지역 증거 누락·모호·지원범위 밖')
 else:
  label,sigungu,bdong=candidates[0];label=ws(label)
  input_tokens=ws(match[1]).split();label_tokens=label.split()
  if any(token not in label_tokens for token in input_tokens) or input_tokens[-1]!=label_tokens[-1]:errors.append('입력 지역과 조회 지역 불일치')
  if region.get('sigungu_code')!=sigungu or region.get('bdong_code')!=bdong:errors.append('지역 코드 불일치')
  if region.get('bun')!=match[2] or region.get('ji')!=(match[3] or ''):errors.append('입력 지번과 조회 인자 불일치')
  lot=match[2]+('-'+match[3] if match[3] else '')
  expected_address=label+' '+lot+'번지'
  if ws(bundle.get('resolved_address',''))!=expected_address:errors.append('확정 주소 불일치')
 for s in sources:
  for row in s['rows']:
   if not expected_address or ws(row.get('대지위치',''))!=expected_address:errors.append(s['type']+': 원천 주소 불일치')
   if row.get('대지구분코드')!='0':errors.append(s['type']+': 일반대지 코드 누락·불일치')
   for field,expected in [('번',region.get('bun')),('지',region.get('ji') or '0')]:
    val=row.get(field,'')
    if not val.isdigit() or not str(expected or '').isdigit() or int(val)!=int(expected):errors.append(s['type']+': 원천 본부번 누락·불일치')
 groups={s['type']:s['rows'] for s in sources};titles=groups.get('표제부',[]);pks=[r.get('관리건축물대장PK','') for r in titles]
 if not titles:errors.append('표제부 미확보')
 if len(set(pks))!=len(pks) or any(not p.isdigit() for p in pks):errors.append('표제부 PK 누락·중복')
 if any((r.get('대장구분코드명'),r.get('대장종류코드명')) not in {('일반','일반건축물'),('집합','표제부')} for r in titles):errors.append('지원범위 아님: 일반/일반건축물 또는 집합/표제부만 출력 가능')
 if any(r.get('대장구분코드명')=='집합' for r in titles):warnings.append('집합건축물의 기본 6종 자료에는 전유부가 포함되지 않습니다. 전유부는 출처 탭의 추가 조회 결과를 확인하세요. 소유권과 호별 권리는 확인하지 않습니다.')
 floors=groups.get('층별개요',[])
 for r in floors:
  if r.get('관리건축물대장PK') not in pks:errors.append('층별개요: 표제부에 없는 PK')
 totals=groups.get('총괄표제부',[])
 allowed=set(pks)|{r.get('관리건축물대장PK') for r in totals}
 for s in sources:
  if any(r.get('관리건축물대장PK') not in allowed for r in s['rows']):errors.append(s['type']+': 대응되는 총괄·표제부 PK 없음')
 for r in titles:
  pk=r.get('관리건축물대장PK');name=r.get('동명칭') or pk
  if not any(f.get('관리건축물대장PK')==pk for f in floors):warnings.append(name+': 층별 행 미제공')
  if not r.get('사용승인일'):warnings.append(name+': 사용승인일 미제공')
  if r.get('높이') in ('0','0.0','0.00'):warnings.append(name+': 높이 원천값 0, 실제 높이 확인 필요')
 if len(totals)>1:errors.append('총괄표제부 복수: 관계 확인 필요')
 if not totals and len(titles)>1:warnings.append('다동 건물 총괄표제부 미제공, 필지 합계 임의 산출 안 함')
 comparisons=[]
 if totals:
  try:
   a=Decimal(totals[0]['연면적']);b=sum((Decimal(r['연면적']) for r in titles),Decimal(0))
   comparisons.append({'check':'총괄 연면적 vs 표제부 연면적 단순합','recorded':str(a),'comparison':str(b),'same':a==b,'note':'산정범위·부속건축물 중복 가능성 별도 확인, 원천값 변경 없음'})
   if a!=b:warnings.append('총괄 연면적과 동별 단순합 차이: 산정범위 확인 필요')
  except (KeyError,InvalidOperation):warnings.append('연면적 검산 불가: 원천값 미제공·비수치')
 if 'arch_context' in bundle:
  from .arch_bridge import verify_context
  try:verify_context(bundle)
  except (ValueError,TypeError,KeyError,AttributeError,IndexError):errors.append('ArchHub 참고자료의 결속·형식 또는 해시 불일치')
 if 'public_ledger' in bundle:
  from .public_ledger import verify
  try:verify(bundle)
  except (KeyError,AttributeError,TypeError,ValueError,IndexError):errors.append('추가 공공자료의 주소·원문·조회 범위 또는 해시 불일치')
 return {'passed':not errors,'errors':sorted(set(errors)),'warnings':list(dict.fromkeys(warnings)),'comparisons':comparisons,'normalized_sources_sha256':canonical_hash(sources)}
def main():
 p=argparse.ArgumentParser();p.add_argument('--input',required=True);p.add_argument('--output',required=True);a=p.parse_args()
 bundle=json.loads(Path(a.input).read_text());result=validate(bundle);Path(a.output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False));raise SystemExit(0 if result['passed'] else 2)
if __name__=='__main__':main()
