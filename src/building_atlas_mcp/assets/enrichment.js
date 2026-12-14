/* Read-only evidence lanes. Never execute provider text or fetch on open/print. */
let enrichments=JSON.parse($('#atlas-enrichments').textContent);
function enrichmentKeys(v,required,optional=[]){if(!v||typeof v!=='object'||Array.isArray(v)||required.some(k=>!Object.hasOwn(v,k))||Object.keys(v).some(k=>!required.includes(k)&&!optional.includes(k)))throw Error('보강근거 필드 오류')}
function enrichmentText(v,max=12000){if(typeof v!=='string'||!v.replace(/[\s\u001c-\u001f\u0085]/gu,'')||[...v].length>max||/[\x00-\x08\x0b\x0c\x0e-\x1f]/u.test(v))throw Error('보강근거 텍스트 오류')}
function enrichmentDate(v){if(typeof v!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(v)||v.startsWith('0000')||!Number.isFinite(Date.parse(v))||new Date(v).toISOString().slice(0,10)!==v)throw Error('보강근거 날짜 오류')}
function enrichmentStamp(v){enrichmentText(v,64);if(!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$/.test(v)||!Number.isFinite(Date.parse(v)))throw Error('보강근거 조회시각 오류');enrichmentDate(v.slice(0,10));if(+v.slice(11,13)>23||+v.slice(14,16)>59||+v.slice(17,19)>59)throw Error('조회시각 오류')}
function validateEnrichments(values,lib){
 if(!Array.isArray(values)||values.length>1000)throw Error('보강근거 목록 오류');const seen=new Set();
 for(const v of values){
  enrichmentKeys(v,['schema_version','snapshot_id','source_sha256','building_pk','queried_at','legal_status','lanes']);
  enrichmentText(v.snapshot_id,200);enrichmentText(v.building_pk,200);enrichmentStamp(v.queried_at);
  const key=JSON.stringify([v.snapshot_id,v.source_sha256,v.building_pk]);
  if(v.schema_version!==1||v.legal_status!=='not_determined'||!/^[0-9a-f]{64}$/.test(v.source_sha256)||seen.has(key)||!lib.some(b=>(b.atlas_snapshot_id??'file-local')===v.snapshot_id&&b.source_sha256===v.source_sha256&&source(b,'표제부').some(r=>r[PK]===v.building_pk)))throw Error('보강근거 스냅샷·원천·건물 결속 오류');seen.add(key);
  enrichmentKeys(v.lanes,['incidents','regulations']);
  for(const [kind,l] of Object.entries(v.lanes)){
   enrichmentKeys(l,['status','source','filters','queried_at','scope','candidates','field_checks']);
   if(l.source!==({incidents:'fire-safety-bigdata',regulations:'fire-regulations'})[kind]||!['available','partial','unavailable','no_verified_sources'].includes(l.status))throw Error('보강근거 출처·상태 오류');
   enrichmentStamp(l.queried_at);enrichmentText(l.scope);enrichmentKeys(l.filters,kind==='incidents'?['year']:['as_of']);
   if(kind==='incidents'){if(!Number.isInteger(l.filters.year)||l.filters.year<1900||l.filters.year>9999)throw Error('사건연도 오류')}else enrichmentDate(l.filters.as_of);
   for(const k of ['candidates','field_checks'])if(!Array.isArray(l[k])||l[k].length>100)throw Error('보강근거 배열 오류');
   if(['available','partial'].includes(l.status)!==!!l.candidates.length)throw Error('보강근거 상태·자료 모순');
   const ids=new Set();for(const c of l.candidates){
    enrichmentKeys(c,['id','title','url','quote','identity_status','differences'],['date','publication_date','provision','effective_date','version']);Object.values(c).forEach(x=>enrichmentText(x));
    let u;try{u=new URL(c.url)}catch(e){throw Error('근거 URL 오류')}
    if(u.protocol!=='https:'||!u.hostname||u.username||u.password||/[\s\\\u001c-\u001f\u0085]/u.test(c.url)||ids.has(c.id)||!['analogous','unresolved','same_building','not_applicable'].includes(c.identity_status))throw Error('근거 URL·식별 오류');ids.add(c.id);
   }
   for(const x of l.field_checks){enrichmentKeys(x,['location','action','evidence','source_ids']);for(const k of ['location','action','evidence'])enrichmentText(x[k]);if(!Array.isArray(x.source_ids)||!x.source_ids.length||x.source_ids.some(id=>typeof id!=='string'||!ids.has(id)))throw Error('현장확인 출처 연결 오류')}
  }
  if(new TextEncoder().encode(JSON.stringify(v)).length>1024*1024)throw Error('보강근거 용량 초과');
 }
 return values;
}
function enrichmentPanel(pack){
 validateEnrichments(enrichments,library);
 const panel=el('section','atlas-enrichment');panel.style.cssText='overflow-wrap:anywhere;margin:16px 0;padding:16px;border:1px solid #cbd5e1';
 panel.append(el('h3','','사건·법규 연결 근거 · 별도 조회본'),el('p','fine','후보 근거와 현장 확인 권고입니다. 사건 유사성은 동일건물 화재이력·설치의무·설비결함의 증거가 아닙니다. 법규 후보는 작성자 검토팩을 대체하지 않습니다.'));
 const v=enrichments.find(x=>x.snapshot_id===pack.snapshot_id&&x.source_sha256===pack.source_sha256&&x.building_pk===pack.building_pk);
 if(!v){panel.append(el('p','','미조회 · 사건/법규 연결 근거 없음. Atlas enrich를 명시적으로 실행한 뒤 다시 내보내세요. HTML 열기·저장·인쇄는 새 조회를 하지 않습니다.'));return panel}
 for(const [kind,l] of Object.entries(v.lanes)){
  const section=el('section','enrichment-lane');section.dataset.sourceLane=kind;
  const statuses={available:'근거 후보 확보',partial:'일부 근거 확보',unavailable:'조회 불가 / 공급자 미연결',no_verified_sources:'조회 범위 내 검증 근거 미확보'};
  section.append(el('h4','',(kind==='incidents'?'화재사례':'법규·기준')+' — '+statuses[l.status]),el('p','fine',l.source+' · 조회 '+l.queried_at+' · 조건 '+JSON.stringify(l.filters)),el('p','',l.scope));
  if(!l.candidates.length)section.append(el('p','','근거 미확보는 화재·위험·의무 없음의 뜻이 아닙니다.'));
  for(const c of l.candidates){const d=el('details'),s=el('summary','',c.title+' · '+({analogous:'유사사례',unresolved:'동일대상 미확인',same_building:'공급자 동일건물 연결 주장 · 독립확인 필요',not_applicable:'대상 연결 적용 안 함'})[c.identity_status]);const a=el('a','','원문 ['+c.id+']');a.href=c.url;a.target='_blank';a.rel='noopener noreferrer';d.append(s,a,el('blockquote','',c.quote),el('p','','차이·한계: '+c.differences));for(const k of ['date','publication_date','provision','effective_date','version'])if(c[k])d.append(el('p','',({date:'사건일',publication_date:'공개일',provision:'조항',effective_date:'시행일',version:'시행본'})[k]+': '+c[k]));section.append(d)}
  for(const x of l.field_checks)section.append(el('p','enrichment-field-check','위치: '+x.location+' → 확인: '+x.action+' → 확보 증거: '+x.evidence+' · 근거 ['+x.source_ids.join(', ')+']'));
  panel.append(section);
 }
 return panel;
}
