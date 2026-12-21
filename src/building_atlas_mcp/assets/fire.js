// Author evidence is data, not executable HTML or an automatic legal engine.
let firePacks=JSON.parse($('#fire-packs').textContent);
const fireStatus={pending:'판정보류',candidate:'검토 후보',conditional:'조건부 검토',required:'설치대상 · 작성자 근거',not_required:'비대상 · 작성자 근거'};
function fireDate(v){if(typeof v!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(v)||v.slice(0,4)==='0000')return false;const d=new Date(v+'T00:00:00Z');return !isNaN(d)&&d.toISOString().slice(0,10)===v}
const followReasons=['서류 요청','현장 확인','조치 요청','재방문'];
function followName(v){return v===true?'미분류':v}
function validateFire(p,lib){
 const text=v=>typeof v==='string'&&!!v.trim(),strings=v=>Array.isArray(v)&&v.every(text);
 const b=lib.find(b=>b.source_sha256===p.source_sha256&&(b.atlas_snapshot_id??'file-local')===p.snapshot_id&&source(b,'표제부').some(r=>r[PK]===p.building_pk));
 if(!b||p.schema_version!==1||!Number.isSafeInteger(p.revision)||p.revision<0||!text(p.pack_id)||!text(p.snapshot_id)||!Array.isArray(p.equipment)||!p.equipment.length||p.equipment.length>200||!fireDate(p.as_of)||!/^[0-9a-f]{64}$/.test(p.source_sha256))throw Error('소방 검토팩 원천·스냅샷·PK·날짜·스키마 불일치');
 if(new TextEncoder().encode(JSON.stringify(p)).length>4*1024*1024)throw Error('소방 검토팩 4MB 초과');
 if('building_display_name' in p){const a=p.building_display_name;if(!a||Object.keys(a).sort().join()!=='name,source_url'||typeof a.name!=='string'||!a.name.replace(/[ \t\r\n\u00a0\u3000\ufeff]/g,'')||Array.from(a.name).length>120||/[\x00-\x1f\x7f\u0085\u2028\u2029]/.test(a.name)||typeof a.source_url!=='string'||a.source_url.length>1000||a.source_url.includes('\\')||!/^https:\/\/(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,63}(?:\/[!-~]*)?$/.test(a.source_url)||/\s/.test(a.source_url))throw Error('별도 건물명 또는 출처 URL 오류')}
 const citation=c=>{if(!c||!['title','provision','quote','effective_date','url'].every(k=>text(c[k]))||!fireDate(c.effective_date))throw Error('공식 인용 필드·날짜 오류');const u=new URL(c.url);if(u.protocol!=='https:'||!u.hostname.endsWith('.go.kr')||u.username||u.password)throw Error('공식 출처 URL 오류')};
 const ids=new Set(),fr=source(b,'층별개요');
 for(const e of p.equipment){
  if(!text(e.id)||ids.has(e.id)||!text(e.name))throw Error('소방 항목 식별자 오류');ids.add(e.id);
  for(const a of [e.applicability,e.axes?.historical,e.axes?.current,e.axes?.changed_use]){
   if(!a||!Object.hasOwn(fireStatus,a.status)||!text(a.reason)||!Array.isArray(a.citations)||!strings(a.conditions))throw Error('소방 적용상태·조건 오류');
   if(['conditional','required','not_required'].includes(a.status)&&!a.citations.length)throw Error('공식 근거 없는 법적 결론 거부');a.citations.forEach(citation);
  }
  for(const key of ['technical_citations','exception_citations','classification_citations'])if(e[key]!==undefined){if(!Array.isArray(e[key]))throw Error('인용 목록 오류');e[key].forEach(citation)}
  if(!Array.isArray(e.floor_rows)||e.floor_rows.some(i=>!Number.isInteger(i)||!fr[i]||fr[i][PK]!==p.building_pk))throw Error('층별 원천 결속 오류');
  if('floor_flags' in e){const flags=e.floor_flags,allowed=new Set(e.floor_rows.map(String));if(!flags||typeof flags!=='object'||Array.isArray(flags)||Object.entries(flags).some(([k,v])=>!allowed.has(k)||(v!==true&&!followReasons.includes(v))))throw Error('재확인 표시 형식 또는 층 연결 오류')}
  if('floor_notes' in e){const n=e.floor_notes,allowed=new Set(e.floor_rows.map(String));
   if(!n||typeof n!=='object'||Array.isArray(n)||Object.entries(n).some(([k,v])=>!allowed.has(k)||typeof v!=='string'||!v.length||[...v].length>2000))throw Error('층별 메모 원천 또는 형식 오류')}

  if(!text(e.priority)||!strings(e.documents)||!strings(e.physical_checks))throw Error('현장 계획 누락');
  if(!e.controlled_test||!['authorization','isolation','stop_conditions','restoration'].every(k=>text(e.controlled_test[k])))throw Error('통제시험 안전계획 누락');
  if(!['unknown','present','absent'].includes(e.installation)||!['unknown','not_tested','normal','fault'].includes(e.performance)||typeof e.reviewed!=='boolean'||typeof e.reviewed_by!=='string'||(e.reviewed&&!text(e.reviewed_by))||typeof e.note!=='string'||[...e.note].length>12000)throw Error('현장 상태 오류');
 }
 if(Object.hasOwn(p,'priority_analysis')){
  const a=p.priority_analysis,nonempty=v=>strings(v)&&v.length>0;
  if(!a||a.schema_version!==1||!text(a.selection_basis)||!Array.isArray(a.selected)||a.selected.length<5||a.selected.length>10)throw Error('우선순위 스키마 오류');
  const seen=new Set(),ranks=new Set();for(const x of a.selected){if(!x||!text(x.equipment_id)||!ids.has(x.equipment_id)||seen.has(x.equipment_id)||!Number.isInteger(x.rank)||x.rank<1||x.rank>a.selected.length||ranks.has(x.rank)||!text(x.reason)||!['target_locations','critical_checks','evidence'].every(k=>nonempty(x[k])))throw Error('우선순위 항목 오류');if(Object.hasOwn(x,'summary')){const s=x.summary;if(!s||Array.isArray(s)||Object.keys(s).sort().join(',')!=='basis,check,name'||[['name',40],['basis',90],['check',90]].some(([k,n])=>!text(s[k])||[...s[k]].length>n||/[\r\n\u2028\u2029]/.test(s[k])))throw Error('우선순위 요약 오류')}if(Object.hasOwn(x,'advisory')){const s=x.advisory;if(!s||typeof s!=='object'||Array.isArray(s)||Object.keys(s).sort().join(',')!=='assessment,meaning'||['meaning','assessment'].some(k=>typeof s[k]!=='string'||!/[^\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]/u.test(s[k])||[...s[k]].length>320||/[\r\n\u2028\u2029\v\f\u0085\u001c-\u001e]/.test(s[k])))throw Error('우선순위 조언 오류')}seen.add(x.equipment_id);ranks.add(x.rank)}
  for(const x of a.selected)if(Object.hasOwn(x,'installation_basis')){const v=x.installation_basis;if(typeof v!=='string'||[...v].length>220||!/[^\u0009-\u000d\u001c-\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]/u.test(v)||/[\r\n\u2028\u2029\v\f\u0085\u001c-\u001e]/.test(v))throw Error('설치대상 근거 요약 오류')}
  if(!Array.isArray(a.essential_checks)||!a.essential_checks.length||!nonempty(a.limitations))throw Error('필수 점검·한계 누락');
  const checks=new Set();for(const x of a.essential_checks){if(!x||!['id','title','reason'].every(k=>text(x[k]))||checks.has(x.id)||!['locations','checks','evidence'].every(k=>nonempty(x[k])))throw Error('필수 점검 오류');checks.add(x.id)}
 }
 return p;
}
function ensureFireDefaults(){for(const b of library)for(const row of source(b,'표제부')){const pk=row[PK];if(firePacks.some(p=>p.source_sha256===b.source_sha256&&p.building_pk===pk))continue;const equipment=JSON.parse($('#fire-catalog').textContent),rows=source(b,'층별개요').map((r,i)=>r[PK]===pk?i:-1).filter(i=>i>=0);equipment.forEach(e=>{e.floor_rows=rows.slice()});firePacks.push({schema_version:1,pack_id:'candidate-'+pk,revision:0,snapshot_id:b.atlas_snapshot_id??'file-local',source_sha256:b.source_sha256,building_pk:pk,as_of:b.queried_at.slice(0,10),author:'',catalog_only:true,summary:'범용 후보 목록 · 건물별 법규 조사 결론 아님',equipment})}}
function relevantFire(){return firePacks.filter(p=>p.source_sha256===bundle().source_sha256&&(selected==='all'||p.building_pk===selected))}
function firePriorityAnalysis(pack,b=bundle()){
 if(pack.priority_analysis)return pack.priority_analysis;
 const row=source(b,'표제부').find(r=>r[PK]===pack.building_pk)||{},fr=source(b,'층별개요').filter(r=>r[PK]===pack.building_pk),n=v=>Number(String(v??'').replace(/,/g,''))||0;
 const high=n(row['지상층수'])>=11,large=n(row['연면적'])>=3000,basement=fr.filter(r=>r['층구분코드명']==='지하'),commercial=basement.some(r=>/음식|판매|근린|상가|위락/.test((r['기타용도']||'')+(r['주용도코드명']||''))),multi=new Set(fr.map(r=>r['기타용도']||r['주용도코드명']).filter(Boolean)).size>1;
 const facts=['표제부: 지상층수 '+(row['지상층수']||'미제공')+' / 연면적 '+(row['연면적']||'미제공')+'㎡','동일 PK 층별개요 '+fr.length+'행 · 지하 '+basement.length+'행'];
 const rules=[];if(high||large)rules.push([/스프링클러|sprinkler/i,100,'고층 또는 대규모 면적 자료에 따른 초기 화재확산 억제 확인 후보']);if(commercial)rules.push([/제연|smoke/i,95,'지하 상업용도 자료에 따른 연기 배출·피난 영향 확인 후보']);if(high)rules.push([/연결송수관|standpipe/i,90,'고층 자료에 따른 소방대 송수·방수 접근 확인 후보']);if(large||multi)rules.push([/자동화재탐지|fire-detection|alarm/i,85,'면적·복합용도 자료에 따른 조기 감지와 경보 전달 확인 후보'],[/옥내소화전|indoor-hydrant/i,80,'면적·복합용도 자료에 따른 초기 수동소화 접근 확인 후보']);
 const scored=pack.equipment.map((e,i)=>{const rule=rules.find(r=>r[0].test(e.name+' '+e.id)&&pack.equipment.find(v=>r[0].test(v.name+' '+v.id))===e);return {e,i,score:rule?rule[1]:0,reason:rule?rule[2]:'확인된 위험요인과의 연결 근거 부족 · 기존 목록 순서의 임시 확인 후보 (위험도 순위 아님)'}}).sort((a,b)=>b.score-a.score||a.i-b.i).slice(0,5);
 return {selection_basis:'조사 우선순위 권고 · 법정 설치의무 확정 아님',selected:scored.map((x,i)=>({equipment_id:x.e.id,rank:i+1,reason:x.reason,target_locations:x.e.floor_rows.map(j=>source(b,'층별개요')[j]?.['층번호명']).filter(Boolean).slice(0,4).concat(['전체 적용범위는 상세 층별 원천 대조']),critical_checks:x.e.physical_checks.length?x.e.physical_checks:['설비 도면과 실물 대조'],evidence:facts})),essential_checks:[{id:'documents',title:'허가·변경·완공 및 도면 대조',reason:'적용 시점과 실제 용도 확정 전 법정 의무 판정 금지',locations:['해당 건물 전층'],checks:['허가·소방동의·완공·용도변경 서류 확보','피난 출구·방화구획·경보 전달과 도면 대조','시험은 관리자 승인·전문인력·연동 격리·중단 기준·복구 기록 확보 후 시행'],evidence:facts}],limitations:['자동 생성 후보 · 근거 미확보는 판정보류. 설치·성능 미확인 상태를 변경하지 않음.','11층·3000㎡는 이 화면의 조사 정렬용 지표이며 법정 설치기준이 아님. 건물별 공식 설치범위·시점별 연구 및 현장확인 필요.','일치 위험요인이 없으면 기존 목록 순서로 보충하며 건물별 위험순위 확정이 아님.']};
}
function fireInstallationBasis(x){const p=el('p','priority-installation-basis');p.append(el('strong','priority-advisory-label','설치대상 근거 · 예비'),document.createTextNode(x.installation_basis??'요약 미작성 · 상세 근거 및 적용 시점 확인 필요'));return p}
function firePriorityPanel(pack,printing=false){
 const a=firePriorityAnalysis(pack),hasAdvice=a.selected.some(x=>x.advisory),p=panel(hasAdvice?'우선 조사 '+Math.min(5,a.selected.length)+'가지 · 현장 검토 의견':'주요 소방설비 · 우선 조사 '+Math.min(5,a.selected.length)+'가지');p.classList.add('fire-priority-panel');
 p.append(el('p','priority-caveat',hasAdvice?'조사자의 검토 권고이며, 법정 의무·실제 설치·성능·위반을 확정한 결과가 아닙니다.':'조사 우선순위 권고 · 법정 설치의무 확정 아님'));
 if(!printing){const button=el('button','btn fire-display-print','요약·조언만 인쇄');button.onclick=()=>{fireInspectionReturn={focus:document.activeElement,x:scrollX,y:scrollY};return fireInspectionPrint('display',pack)};p.append(button)}
 const grid=el('div','fire-priority-grid'+(hasAdvice?' fire-advisory-grid':''));p.append(grid);
 const extra=!printing&&a.selected.length>5?fireDetails(p,'선택 확장 · 조사자 작성 추가 우선순위 6–'+a.selected.length+' 보기'):null;
 if(extra)extra.classList.add('fire-priority-extra');
 const extraGrid=extra?el('div',grid.className):null;if(extraGrid)extra.append(extraGrid);
 const detail=printing?p:fireDetails(p,'선정 근거·점검사항 자세히 보기');if(!printing)detail.classList.add('fire-priority-detail');
 detail.append(el('p','',a.selection_basis));
 for(const x of [...a.selected].sort((a,b)=>a.rank-b.rank)){
  const e=pack.equipment.find(e=>e.id===x.equipment_id),s=x.summary||{name:e.name,basis:'적용 근거는 상세 확인',check:'도면·실물 일치 확인'},c=el('section','fire-priority-card');c.dataset.equipmentId=e.id;
  c.append(el('h3','',x.rank+'. '+s.name));
  if(x.advisory){
   c.classList.add('fire-advisory-card');
   for(const [key,label] of [['meaning','왜 중요한가'],['assessment','조사 조언']]){const paragraph=el('p','priority-'+key);paragraph.append(el('strong','priority-advisory-label',label),document.createTextNode(x.advisory[key]));c.append(paragraph)}
  }else c.append(el('p','priority-basis','검토 · '+s.basis),el('p','priority-check','확인 · '+s.check));
  const state='설치 '+({unknown:'미확인',present:'관찰',absent:'미설치 관찰'})[e.installation]+' · 성능 '+({unknown:'미확인',not_tested:'미시험',normal:'정상 관찰',fault:'이상 관찰'})[e.performance];
  if(x.installation_basis!==undefined||x.advisory)c.append(fireInstallationBasis(x));
  c.append(el('p','priority-state',state));if(x.rank<=5)grid.append(c);else if(extraGrid)extraGrid.append(c);
  const full=el('section','fire-priority-full');full.dataset.equipmentId=e.id;
  full.append(el('h3','',x.rank+'. '+e.name),el('p','priority-reason',x.reason),el('p','','대상: '+x.target_locations.join(' / ')));fireData(full,x.critical_checks);fireData(full,x.evidence);
  if(!printing){const go=el('button','btn','전체 설비 상세 보기 · '+e.name);go.onclick=()=>openPriorityEquipment(pack,e);full.append(go)}if(x.rank<=5)detail.append(full);else if(extra)extra.append(full);
 }
 detail.append(el('h3','','화재안전조사 필수 확인 · '+a.essential_checks.length+'항목'));
 for(const x of a.essential_checks){const c=el('section','fire-essential-check');c.append(el('h4','',x.title),el('p','',x.reason),el('p','','위치: '+x.locations.join(' / ')));fireData(c,x.checks);fireData(c,x.evidence);detail.append(c)}
 detail.append(el('p','','펌프실·수조 위치는 현장 확인 / 실제 설치·성능은 현장 기록으로만 확인합니다.'));const limits=el('div','fire-priority-limitations');fireData(limits,a.limitations);detail.append(limits);return p;
}
function renderFirePriority(){
 const root=$('#fire-priority');root.replaceChildren();
 for(const p of relevantFire()){
  if(tab==='overview'&&(selected!=='all'||titles().length===1))appendPublic(root,p.building_pk);
  if(tab==='overview'&&(selected!=='all'||titles().length===1))root.append(facadeCard(p));
  root.append(firePriorityPanel(p));
  if(['overview','fire','inspection'].includes(tab)&&selected!=='all')root.append(incidentBrief(p));
  else if(tab==='overview'&&titles().length===1)root.append(incidentBrief(p));
 }
 if(tab==='overview'&&selected==='all'&&titles().length>1)root.append(el('p','fine','관련 사고사례와 현장 중점 점검사항은 동을 선택하면 표시됩니다.'));
}
function fireSummary(){const p=panel('소방시설 설치대상 검토'),packs=relevantFire(),items=packs.flatMap(p=>p.equipment);p.append(el('p','','판정보류 '+items.filter(e=>e.applicability.status==='pending').length+' / 검토 항목 '+items.length+' · 실제 설치·성능은 별도 현장 기록입니다.'));p.append(el('p','fine',packs.some(p=>p.catalog_only)?'범용 후보 목록 · 건물별 법규 조사 결론 아님':packs.length?'작성자 근거 검토팩 · 법적 승인 아님':'연결된 근거팩 없음 · 판정보류'));const go=el('button','btn','소방시설·현장점검 열기');go.onclick=()=>{tab='fire';renderView()};p.append(go);return p}
function fireDetails(parent,title){const d=el('details','fire-details');d.append(el('summary','',title));parent.append(d);return d}
function fireLabel(a){return a.label||fireStatus[a.status]}
function fireCitation(parent,c,quote=true){const link=el('a','',c.title+' · '+c.provision+' · '+preEdition(c)+(c.effective_date_note?' · '+c.effective_date_note:'')+(c.version?' · '+c.version:''));try{const u=new URL(c.url);if(u.protocol==='https:'&&u.hostname.endsWith('.go.kr')&&!u.username&&!u.password){link.href=u.href;link.target='_blank';link.rel='noopener noreferrer'}}catch{}parent.append(link);if(quote)parent.append(el('blockquote','inspection-note',c.quote));else parent.append(el('p','fine',c.url))}
function fireAxis(parent,label,a){const box=el('div','fire-axis');box.append(el('h4','',label+' — '+fireLabel(a)),el('p','',a.reason));if(a.conditions?.length)box.append(el('p','','조건: '+a.conditions.join(' / ')));const citations=fireDetails(box,'공식 근거 인용 · '+a.citations.length+'건');for(const c of a.citations)fireCitation(citations,c);parent.append(box)}
function fireData(parent,value){if(value==null)return;if(Array.isArray(value)){const list=el('ul');for(const v of value){const li=el('li');fireData(li,v);list.append(li)}parent.append(list)}else if(typeof value==='object'){const dl=el('dl');const names={interpretation:'시점 해석',priority:'우선순위',location:'위치',focus:'확인 초점',authorization:'승인',isolation:'격리',stop_conditions:'중단 조건',restoration:'복구',warning:'주의',scope:'범위',reason:'이유',status:'연구 상태'};for(const [k,v] of Object.entries(value)){dl.append(el('dt','',names[k]||k));const dd=el('dd');fireData(dd,v);dl.append(dd)}parent.append(dl)}else parent.append(el('p','',String(value)))}
function fireCategory(e){return ['not_triggered','not_triggered_by_this_path'].includes(e.scope_status||e.research_scope_status)?'not_triggered':e.applicability.status}
const fireFindText=value=>value.normalize('NFKC').toLocaleLowerCase('ko').replace(/\s+/g,'');
const fieldFilters=new Map();
function fieldFilterKey(){const b=bundle();return draftKey(b.atlas_snapshot_id??'file-local',b.source_sha256,selected)}
function observationGroup(e){
 if(e.installation==='absent'||e.performance==='fault')return 'followup';
 if(e.installation==='unknown'||['unknown','not_tested'].includes(e.performance))return 'pending';
 return 'recorded';
}
const linkedFireCards=new WeakMap();
function openPriorityEquipment(pack,e){
 tab='fire';renderView();
 const view=$('#view');
 const card=[...view.querySelectorAll('.fire-item')].find(c=>c.dataset.equipmentId===e.id&&c.dataset.packId===pack.pack_id&&c.dataset.buildingPk===pack.building_pk);
 if(!card){toast('현재 동 범위에서 연결된 설비를 찾지 못했습니다.',true);return}
 const root=card.parentElement;
 if(card.hidden){linkedFireCards.set(root,{card,reason:'link'});fireFilterItems(root,root.querySelector('#fire-filter').value)}
 focusFieldRecord(card);
}
function clearLinkedFireCard(root,value){linkedFireCards.delete(root);fireFilterItems(root,value)}
const fieldRecordNavigation=new WeakMap();
function focusFieldRecord(heading){heading.scrollIntoView({block:'start'});heading.focus({preventScroll:true})}
function updateFieldRecordNavigation(cards){
 const visible=new Map();
 for(const card of cards){
  const nav=fieldRecordNavigation.get(card);
  nav.previous.disabled=nav.next.disabled=true;nav.previous.onclick=nav.next.onclick=null;
  if(card.dataset.linkedOnly==='true'){nav.position.textContent='현재 필터 결과에 포함되지 않음';continue}
  if(card.hidden)continue;
  if(!visible.has(nav.building))visible.set(nav.building,[]);
  visible.get(nav.building).push(nav);
 }
 for(const group of visible.values())group.forEach((nav,index)=>{
  nav.position.textContent=`이 동의 표시 설비 ${index+1} / ${group.length}`;
  for(const [button,target] of [[nav.previous,group[index-1]],[nav.next,group[index+1]]]){
   if(!target)continue;
   button.disabled=false;button.onclick=()=>{if(!target.card.hidden)focusFieldRecord(target.heading)};
  }
 });
}
function fireFilterItems(root,value){
 const raw=root.querySelector('#atlas-fire-search').value,term=fireFindText(raw);let count=0;
 const cards=root.querySelectorAll('.fire-item'),links=root.querySelectorAll('.fire-catalog a'),queue=root.querySelector('#atlas-observations'),ob=queue.dataset.active;
 fieldFilters.set(fieldFilterKey(),{raw,value,ob});
 const totals={all:0,followup:0,pending:0,recorded:0}, exception=linkedFireCards.get(root);
 let extraShown=false;
 cards.forEach((card,i)=>{const match=(value==='all'||card.dataset.category===value)&&card.dataset.findName.includes(term);if(match){totals.all++;totals[card.dataset.observation]++}const visible=match&&(ob==='all'||ob===card.dataset.observation),linkedOnly=!visible&&exception?.card===card;if(linkedOnly)extraShown=true;card.hidden=!(visible||linkedOnly);card.dataset.linkedOnly=String(linkedOnly);card.querySelector('.atlas-linked-notice').hidden=!linkedOnly;links[i].hidden=!visible;if(visible)count++});
 updateFieldRecordNavigation(cards);
 root.querySelector('#atlas-fire-count').textContent=`${cards.length}개 중 ${count}개가 필터와 일치${extraShown?(exception.reason==='edit'?' · 기록 중인 설비 1개 별도 표시':' · 링크로 연 설비 1개 별도 표시'):''} · 화면 필터는 점검 출력에 적용되지 않습니다.`;
 root.querySelector('#atlas-fire-empty').hidden=count!==0;
 queue.querySelectorAll('button').forEach(b=>{const key=b.dataset.observation;b.setAttribute('aria-pressed',String(key===ob));b.querySelector('strong').textContent=totals[key]});
}
// Inspection-only output builds detached nodes; never re-render the working view.
let fireInspectionReturn=null;
function fireInspectionRestore(){if(!fireInspectionReturn)return;const s=fireInspectionReturn;s.focus?.focus({preventScroll:true});window.scrollTo(s.x,s.y)}
$('#fire-inspection-print-menu').onclick=()=>{
 if($('.app').inert||busy)return;
 fireInspectionReturn={focus:document.activeElement,x:scrollX,y:scrollY};
 $('#fire-inspection-print-scope').textContent='선택 범위: '+selectedRows().map(r=>name(r)+' · '+printAddress(r)).join(' | ');
 $('input[name="fire-inspection-mode"][value="display"]').checked=true;
 $('#fire-inspection-print-modal').showModal();
 refreshInspectionPreview();
};
$('#fire-inspection-print-modal').addEventListener('close',fireInspectionRestore);
window.addEventListener('afterprint',()=>{fireInspectionRestore();fireInspectionReturn=null});
$('#do-fire-inspection-print').onclick=()=>fireInspectionPrint($('input[name="fire-inspection-mode"]:checked')?.value);
function fireBuildingSummary(row){
 const box=el('section','fire-building-summary'),fields=el('dl');
 box.setAttribute('aria-label','건물 기본정보 · 건축물대장');
 const value=(key,unit='')=>row[key]?.trim()?row[key].trim()+unit:'미제공';
 const floor=(key)=>value(key,'층');
 box.append(el('strong','','건물 기본정보 · 건축물대장'),fields);
 for(const [label,text] of [['주용도',value('주용도코드명')],['구조',value('구조코드명')],['층수','지상 '+floor('지상층수')+' / 지하 '+floor('지하층수')],['연면적',value('연면적',' ㎡')],['높이',/^0+(?:\.0+)?$/.test(row['높이'])?'미확인 (대장 0 m)':value('높이',' m')],['허가일',date(row['허가일'])],['사용승인일',date(row['사용승인일'])]]){
  const pair=el('div');pair.append(el('dt','',label),el('dd','',text));fields.append(pair);
 }
 box.append(facePrint(row));return box;
}
function inspectionEvidenceBrief(pack){
 const box=el('section','inspection-evidence-brief');
 box.append(el('h3','','화재관련 데이터 · 조사 확인사항'));
 const item=enrichments.find(x=>x.snapshot_id===pack.snapshot_id&&x.source_sha256===pack.source_sha256&&x.building_pk===pack.building_pk);
 if(!item){box.append(el('p','','미조회 · 별도 화재사례·법규 조회본 없음. 화재 이력·설치 의무 없음의 뜻이 아닙니다.'));return box}
 const {incidents,regulations}=item.lanes;
 const status={available:'근거 후보 확보',partial:'일부 근거 확보',unavailable:'조회 불가 / 공급자 미연결',no_verified_sources:'조회 범위 내 검증 근거 미확보'};
 box.append(el('p','','화재사례: '+status[incidents.status]+' · '+incidents.source+' · '+incidents.filters.year+'년 · 조회 '+incidents.queried_at));
 box.append(el('p','','법규 보강: '+status[regulations.status]+' · '+regulations.source+' · 기준일 '+regulations.filters.as_of+' · 조회 '+regulations.queried_at+' · 설비별 적용 판단은 별도 검토'));
 const check=incidents.field_checks.find(x=>x.source_ids.some(id=>incidents.candidates.some(c=>c.id===id&&c.identity_status==='analogous')));
 const c=check&&incidents.candidates.find(c=>check.source_ids.includes(c.id)&&c.identity_status==='analogous');
 if(c){
  const a=el('a','','출처 ['+c.id+']');a.href=c.url;
  box.append(el('p','','타 건물 유사 사례 · '+(c.date||'사건일 미제공')+' · '+c.title+' '));box.lastChild.append(a);
  box.append(el('p','','확인된 기록: '+c.quote),el('p','','차이·한계: '+c.differences),el('p','','위치: '+check.location+' → 확인: '+check.action+' → 확보 증거: '+check.evidence));
 }else if(incidents.candidates.length){box.append(el('p','','현장 확인과 연결된 유사 사례는 미확보. 동일 건물 여부와 조회 범위는 HTML 상세에서 확인합니다.'))}
 box.append(el('p','','조회 범위·전체 근거: HTML 사건·법규 연결 근거 참조. 유사성·근거 미확보는 동일 건물 이력, 설치 의무 또는 실제 설치·성능의 판정이 아닙니다.'));
 return box;
}
async function inspectionReportFragment(mode,onlyPack=null){
  if($('.app').inert||busy)throw Error('원천 검증 전 출력 불가');
  const before=JSON.stringify([active,selected,library,firePacks,enrichments]);
  for(const b of library)await AtlasData.validate(b);
  if($('.app').inert||busy||before!==JSON.stringify([active,selected,library,firePacks,enrichments]))throw Error('검증 중 자료·선택 변경: 다시 출력하세요.');
  if(!['display','priority','priority-extended','all','incidents'].includes(mode))throw Error('출력 범위 오류');
  // Validate before filtering: a damaged binding must not silently disappear.
  firePacks.forEach(p=>validateFire(p,library));
  validateEnrichments(enrichments,library);
  const rows=selectedRows(),selectedPacks=relevantFire();
  if(!rows.length||selectedPacks.length!==rows.length||rows.some(r=>selectedPacks.filter(p=>p.building_pk===r[PK]).length!==1))throw Error('선택 건물·근거팩 결속 오류');
  if(onlyPack&&!selectedPacks.includes(onlyPack))throw Error('출력 패널·선택 건물 불일치');
  const packs=onlyPack?[onlyPack]:selectedPacks;
  const fragment=document.createDocumentFragment();
  for(const pack of packs){
   if(mode==='display'){
    const r=rows.find(r=>r[PK]===pack.building_pk),report=el('article','report fire-display-report');
    report.dataset.buildingPk=pack.building_pk;
    report.append(el('h1','',printBuildingName(r)),el('p','fire-display-address',printAddress(r)),fireBuildingSummary(r));
    const panel=firePriorityPanel(pack);
    panel.querySelectorAll('details,button').forEach(e=>e.remove());
    report.append(panel);fragment.append(report);continue;
   }
   if(mode==='incidents'){
    const r=rows.find(r=>r[PK]===pack.building_pk),report=el('article','report fire-inspection-report');
    report.append(el('h1','','화재안전조사 · 사례 검토'),el('h2','',printBuildingName(r)),el('p','',printAddress(r)),fireBuildingSummary(r),incidentBrief(pack,true));
    fragment.append(report);continue;
   }
   const a=firePriorityAnalysis(pack),r=rows.find(r=>r[PK]===pack.building_pk),report=el('article','report fire-inspection-report');
   report.append(el('h1','',mode==='priority'?'주요5개·중점확인 요약':'전체설비 점검표'),el('h2','',printBuildingName(r)),el('p','',printAddress(r)),fireBuildingSummary(r),el('p','','조회 '+bundle().queried_at+' · 검토 기준일 '+pack.as_of),el('p','','작성자 조사 권고 · 법정 의무·설치·성능·위반 확정 아님. HTML 전용 현장 기록이며 DB와 자동 동기화되지 않습니다.'),el('p','','원문근거는 HTML의 소방시설 상세 참조'),el('p','',a.selection_basis));
   report.append(incidentBrief(pack,true),inspectionEvidenceBrief(pack));
   if(mode==='priority-extended')report.querySelector('h1').textContent='선택 확장 · 우선 '+a.selected.length+'개·중점확인 요약 (작성된 항목만)';
   const ranked=[...a.selected].sort((a,b)=>a.rank-b.rank).slice(0,mode==='priority'?5:10),ordered=['priority','priority-extended'].includes(mode)?ranked.map(x=>pack.equipment.find(e=>e.id===x.equipment_id)):[...ranked.map(x=>pack.equipment.find(e=>e.id===x.equipment_id)),...pack.equipment.filter(e=>!ranked.some(x=>x.equipment_id===e.id))];
   for(const e of ordered){
    const x=ranked.find(x=>x.equipment_id===e.id),s=el('section','fire-inspection-item');s.dataset.equipmentId=e.id;
    s.append(el('h3','',(x?x.rank+'. ':'')+e.name));
    if(x){
     if(x.advisory)s.append(el('p','','왜 중요한가: '+x.advisory.meaning),el('p','','조사 조언: '+x.advisory.assessment));else s.append(el('p','',x.reason),el('p','','작성자 조언 미기록 · 임시 후보는 법정 의무 확정이 아닙니다.'));
     if(x.installation_basis!==undefined||x.advisory)s.append(fireInstallationBasis(x));
     s.append(el('p','','대상: '+x.target_locations.join(' / ')));fireData(s,x.critical_checks);
    }
    if(mode==='all'){
     s.append(el('p','','설치대상 검토: '+fireLabel(e.applicability)));
     for(const [label,value] of [['확인할 문서',e.documents],['실물 확인',e.physical_checks],['통제시험 · 승인·격리·중단·복구',e.controlled_test],['확보할 증거',e.evidence||['증거 계획 미기록']]]){s.append(el('h4','',label));fireData(s,value)}
    }
    s.append(el('p','','실제 설치: '+({unknown:'미확인',present:'설치 관찰',absent:'미설치 관찰'})[e.installation]+' / 실제 성능: '+({unknown:'미확인',not_tested:'미시험',normal:'정상 관찰',fault:'이상 관찰'})[e.performance]),el('p','','작성자: '+(e.reviewed_by||'미기록')+' / '+(e.reviewed?'작성자 검토완료 (승인 아님)':'미검토')),el('p','inspection-note',e.note||'메모 미기록'));printFloorNotes(s,e);
    report.append(s);
   }
   report.append(el('h2','','필수 중점확인 · '+a.essential_checks.length+'항목'));
   for(const x of a.essential_checks){const s=el('section','fire-essential-check');s.append(el('h3','',x.title),el('p','',x.reason),el('p','','위치: '+x.locations.join(' / ')));fireData(s,x.checks);fireData(s,x.evidence);report.append(s)}
   appendPublic(report,pack.building_pk,true);
   report.append(el('h2','','통제시험 안전·복구'),el('p','','관리자 승인·전문인력·연동 격리·중단 기준·복구 확인을 확보한 뒤 시험합니다. 미확인 설비를 임의 작동하지 않습니다.'));if(pack.test_safety&&typeof pack.test_safety==='object'&&!Array.isArray(pack.test_safety)){const labels={classification:'시험관리 경계',before:'시험 전',prohibited:'금지사항',during:'시험 중',restore:'복구·인계'};for(const [k,v] of Object.entries(pack.test_safety)){report.append(el('h4','',labels[k]||k));fireData(report,v)}}else fireData(report,pack.test_safety);fragment.append(report);
  }
  return fragment;
}
let previewRequest=0;
const inspectionMode=()=>$('input[name="fire-inspection-mode"]:checked')?.value;
async function refreshInspectionPreview(message=''){
 const ticket=++previewRequest,doc=$('#atlas-print-document'),status=$('#atlas-preview-status'),btn=$('#do-fire-inspection-print'),modal=$('#fire-inspection-print-modal'),mode=inspectionMode();
 btn.disabled=true;doc.replaceChildren();status.textContent='선택한 자료를 검증하고 있습니다…';
 try{const fragment=await inspectionReportFragment(mode);if(ticket!==previewRequest||!modal.open||mode!==inspectionMode())return;doc.replaceChildren(fragment);doc.scrollTop=0;status.textContent=(typeof message==='string'&&message)||doc.childElementCount+'개 동 · 인쇄할 내용을 확인하세요.';btn.disabled=false}
 catch(e){if(ticket!==previewRequest||!modal.open)return;status.textContent='미리보기 불가: '+e.message}
}
$$('input[name="fire-inspection-mode"]').forEach(input=>input.addEventListener('change',()=>refreshInspectionPreview()));
$('#fire-inspection-print-modal').addEventListener('close',()=>{if($('#fire-inspection-print-modal').open)return;++previewRequest;$('#atlas-print-document').replaceChildren();$('#atlas-preview-status').textContent='';$('#do-fire-inspection-print').disabled=true});
async function fireInspectionPrint(mode,onlyPack=null){
 const area=$('#print-area'),modal=$('#fire-inspection-print-modal'),fromPreview=modal.open&&!onlyPack,ticket=previewRequest,btn=$('#do-fire-inspection-print');
 if(fromPreview&&btn.disabled)return;
 if(fromPreview)btn.disabled=true;
 try{const fragment=await inspectionReportFragment(mode,onlyPack);if(fromPreview&&(!modal.open||ticket!==previewRequest||mode!==inspectionMode()))return;
  if(fromPreview){const current=$('#atlas-print-document').cloneNode(false);current.append(fragment.cloneNode(true));if(current.innerHTML!==$('#atlas-print-document').innerHTML){await refreshInspectionPreview('자료가 변경됐습니다. 새 미리보기를 확인한 뒤 다시 인쇄하세요.');return}}
  area.replaceChildren(fragment);if(modal.open)modal.close();fireInspectionRestore();window.print();
 }catch(e){area.replaceChildren();if(fromPreview&&modal.open&&ticket===previewRequest){$('#atlas-print-document').replaceChildren();$('#atlas-preview-status').textContent='출력 불가: '+e.message}toast(e.message,true)}
}
function printFloorNotes(s,e){
 const rows=source(bundle(),'층별개요');
 for(const i of new Set([...Object.keys(e.floor_notes||{}),...Object.keys(e.floor_flags||{})])){
  const note=floorMemo(e,i);if(!note&&!e.floor_flags?.[i])continue;
  const v=(e.floor_flags?.[i]?'[재확인 요청] '+followName(e.floor_flags[i])+' · ':'')+(note||'메모 미기록');
  const r=rows[i];s.append(el('p','inspection-note',`층별 메모 · ${r['층구분코드명']||''} ${r['층번호명']||r['층번호']||'층 미제공'} · ${r['기타용도']||r['주용도코드명']||'용도 미제공'} (행 ${Number(i)+1}) : ${v}`));
 }
}
function firePrint(){
 if($('.app').inert)return;const packs=relevantFire();packs.forEach(p=>validateFire(p,library));const area=$('#print-area');area.replaceChildren();
 const report=el('article','report fire-report');report.append(el('h1','','소방시설 검토·현장 기록 요약'),el('p','','작성자 연구·현장 기록 / 적용확정·법적 승인 아님. 화면 필터와 무관하게 선택 건물의 모든 설비를 출력합니다.'));
 const refs=new Map();
 for(const pack of packs){const row=titles().find(r=>r[PK]===pack.building_pk);report.append(el('h2','',printBuildingName(row)),el('p','','관리PK '+pack.building_pk),el('p','',printAddress(row)),firePriorityPanel(pack,true),el('p','',pack.summary||''),el('p','','검토 기준일 '+pack.as_of+' · 허가 기준일 '+(pack.permit_basis_date||'미확인')+' · 작성자 '+(pack.author||'미기록')+' · 리비전 '+pack.revision),el('p','fine','원천 SHA-256 '+pack.source_sha256));report.append(el('h3','','미확보 범위'));fireData(report,pack.missing_coverage||['미기록']);
 for(const e of pack.equipment){const s=el('section','fire-print-item');s.append(el('h3','',e.name+' — '+fireLabel(e.applicability)),el('p','',e.applicability.reason));if(e.applicability.conditions?.length)fireData(s,e.applicability.conditions);
 s.append(el('p','','실제 설치: '+({unknown:'미확인',present:'설치 관찰',absent:'미설치 관찰'})[e.installation]+' / 실제 성능: '+({unknown:'미확인',not_tested:'미시험',normal:'정상 관찰',fault:'이상 관찰'})[e.performance]),el('p','','작성자: '+(e.reviewed_by||'미기록')+' / '+(e.reviewed?'작성자 검토완료 (승인 아님)':'미검토')),el('p','inspection-note',e.note||'메모 미기록'));printFloorNotes(s,e);
 const ids=new Set();for(const a of [e.applicability,...Object.values(e.axes),{citations:e.technical_citations||[]},{citations:e.exception_citations||[]},{citations:e.classification_citations||[]}])for(const c of a.citations){const key=JSON.stringify([c.title,c.provision,c.url,c.effective_date,c.version,c.effective_date_note]);if(!refs.has(key))refs.set(key,{id:refs.size+1,c});ids.add(refs.get(key).id)}s.append(el('p','fine','공식 근거 참조: '+[...ids].map(i=>'['+i+']').join(', ')));report.append(s)}
 }
 report.append(el('h2','','공식 근거 목록 · 원문 인용은 저장 HTML 참조'));for(const {id,c} of refs.values()){const r=el('div','fire-print-reference');r.append(el('strong','','['+id+'] '));fireCitation(r,c,false);report.append(r)}area.append(report);window.print();
}
function fireView(){const p=panel('소방시설·현장점검');p.append(fieldWorkScope());queueMicrotask(paintWorkScope);p.append(el('p','fine','자동 법규판정 아님. 허가 당시·현행·용도변경 적용축을 분리합니다. 공식 근거 미확보는 판정보류입니다. 구조 검증은 인용 내용의 진실성·적법성 승인이 아닙니다.'));p.append(el('p','fine','HTML 전용 현장 기록: 브라우저 메모리에서 편집 → HTML 저장으로 보존. 사용자별 로컬 SQLite와 자동 동기화되지 않습니다. 브라우저 저장소를 사용하지 않습니다. 파일을 닫기 전 저장하세요. 공유 전 메모·개인정보를 확인하세요.'));
 const packs=relevantFire();if(!packs.length){p.append(el('p','','판정보류 · 연결된 검토팩 없음. 새 자료의 공식 근거 검토가 필요합니다.'));return p}
 const print=el('button','btn','소방 검토·현장 기록 전체 요약 인쇄');print.id='fire-print';print.onclick=firePrint;p.append(print);
 const filter=el('select');filter.id='fire-filter';filter.setAttribute('aria-label','설비 검토상태 필터');for(const [v,t] of [['all','전체'],['candidate','후보'],['conditional','조건부'],['pending','판정보류'],['not_triggered','본 경로 미충족 · 최종 비대상 아님']]){const o=el('option','',t);o.value=v;filter.append(o)}filter.onchange=()=>clearLinkedFireCard(p,filter.value);
 const box=el('section','atlas-fire-find');box.setAttribute('aria-labelledby','atlas-fire-find-title');const title=el('h3','','설비 찾기');title.id='atlas-fire-find-title';const fields=el('div','atlas-find-controls');
 const search=el('input');search.type='search';search.id='atlas-fire-search';search.placeholder='예: 자동화재탐지, 스프링클러';search.maxLength=100;search.autocomplete='off';
 const searchLabel=el('label','','설비 이름');searchLabel.append(search);const statusLabel=el('label','','검토 상태');statusLabel.append(filter);const reset=el('button','','초기화');reset.type='button';reset.id='atlas-fire-reset';
 const queue=el('div','atlas-observation-queue');queue.id='atlas-observations';queue.dataset.active='all';queue.setAttribute('role','group');queue.setAttribute('aria-label','현장 관찰로 설비 좁히기');
 for(const [key,text] of [['all','전체'],['followup','이상·미설치 관찰'],['pending','미확인·미시험'],['recorded','설치·정상 관찰']]){const b=el('button');b.type='button';b.dataset.observation=key;b.append(el('span','',text),el('strong'));b.onclick=()=>{queue.dataset.active=key;clearLinkedFireCard(p,filter.value)};queue.append(b)}
 const remembered=fieldFilters.get(fieldFilterKey());
 if(remembered){search.value=remembered.raw;filter.value=remembered.value;queue.dataset.active=remembered.ob}
 const count=el('p');count.id='atlas-fire-count';count.setAttribute('role','status');const empty=el('p','','표시할 설비가 없습니다. 현장 관찰 선택을 바꾸거나 초기화하세요.');empty.id='atlas-fire-empty';empty.hidden=true;
 search.oninput=()=>clearLinkedFireCard(p,filter.value);reset.onclick=()=>{search.value='';filter.value='all';queue.dataset.active='all';clearLinkedFireCard(p,'all');search.focus()};
 search.onkeydown=e=>{if(e.key!=='Enter'||e.isComposing||e.keyCode===229)return;const first=p.querySelector('.fire-item:not([hidden]):not([data-linked-only="true"])');if(first){e.preventDefault();first.scrollIntoView({block:'start'});first.focus({preventScroll:true})}};
 fields.append(searchLabel,statusLabel,reset);box.append(title,el('p','atlas-observation-label','현장 관찰로 좁히기 · 동마다 이 창에서만 필터를 기억합니다'),queue,fields,count,empty);p.append(box);
 const catalog=el('nav','fire-catalog');catalog.setAttribute('aria-label','모든 설비 검토목록');p.append(catalog);let itemIndex=0;
 const titleRows=titles();
 for(const pack of packs){validateFire(pack,library);
  const ordinal=titleRows.findIndex(row=>row[PK]===pack.building_pk),row=titleRows[ordinal],name=row?.['동명칭']?.trim()||row?.['건물명']?.trim()||row?.['주용도코드명']?.trim()||'명칭 미제공';
  const scope=ordinal>=0?`${ordinal+1}번 동 · ${name}`:'동 정보 미제공';
  p.append(el('h3','',scope+' · '+(pack.catalog_only?'범용 후보 · 건물별 조사 결론 아님':'작성자 검토팩')),el('p','',pack.summary||''),el('p','fine','기준일 '+pack.as_of+' · 작성자 '+(pack.author||'미기록')+' · 리비전 '+pack.revision+' · SHA '+pack.source_sha256));
  p.append(enrichmentPanel(pack));
  p.append(el('p','','허가 기준일 '+(pack.permit_basis_date||'미확인')));if(pack.missing_coverage?.length){p.append(el('h4','','미확보 범위 · 적용확정 전'));fireData(p,pack.missing_coverage)}for(const [k,label] of [['temporal_review','시점별 해석과 적용 한계'],['field_priority_route','우선 현장 동선'],['test_safety','통제시험 안전 · 승인·중단·복구']])if(pack[k])fireData(fireDetails(p,label),pack[k]);
  for(const e of pack.equipment){const card=el('section','inspection-item fire-item');card.style.cssText='border-top:1px solid #d9e0eb;padding:16px 0;overflow-wrap:anywhere;min-width:0';card.id='fire-item-'+itemIndex++;card.tabIndex=-1;card.dataset.equipmentId=e.id;card.dataset.packId=pack.pack_id;card.dataset.buildingPk=pack.building_pk;card.dataset.category=fireCategory(e);card.dataset.observation=observationGroup(e);card.dataset.findName=fireFindText(e.name);const link=el('a','',e.name+' — '+fireLabel(e.applicability));link.href='#'+card.id;link.style.display='block';link.onclick=event=>{event.preventDefault();card.scrollIntoView({block:'start'});card.focus({preventScroll:true})};if(titleRows.length>1){link.prepend(el('span','atlas-equipment-scope',scope));card.append(el('p','atlas-equipment-scope',scope))}catalog.append(link);const record=el('section','atlas-record-editor'),recordTitle=el('h4','','현장 관찰·메모');
   record.id=card.id+'-record';recordTitle.id=record.id+'-title';recordTitle.tabIndex=-1;record.setAttribute('aria-labelledby',recordTitle.id);
   const identity=el('p','atlas-record-identity',scope+' / '+e.name);
   identity.id=record.id+'-identity';recordTitle.setAttribute('aria-describedby',identity.id);
   record.append(recordTitle,identity,el('p','fine','실제 설치·성능 관찰입니다. 법규상 설치 대상이나 적합 판정과는 별개입니다.'));
   const jump=el('button','btn atlas-record-jump','현장 기록으로');jump.type='button';jump.setAttribute('aria-controls',record.id);
   jump.onclick=()=>focusFieldRecord(recordTitle);
   const intro=el('div','atlas-record-intro');intro.append(el('h3','',e.name+' · 우선순위 '+e.priority),jump);card.append(intro);
   const notice=el('div','atlas-linked-notice'),noticeText=el('p','','현재 필터에 맞지 않는 설비입니다. 선택한 설비만 잠시 표시하며 필터는 그대로 유지합니다.');notice.hidden=true;
   const dismiss=el('button','btn','필터 결과로 돌아가기');dismiss.type='button';dismiss.onclick=()=>{clearLinkedFireCard(p,filter.value);search.focus()};
   notice.append(noticeText,dismiss);card.append(notice);
   fireAxis(card,'설치대상',e.applicability);const axes=fireDetails(card,'허가 당시 · 현행 · 용도변경 적용축');for(const [k,label] of [['historical','허가 당시'],['current','현행'],['changed_use','용도변경']])fireAxis(axes,label,e.axes[k]);const field=fireDetails(card,'층별 원천 · 문서 → 실물 → 통제시험');
   for(const [k,label] of [['scope','검토 범위'],['numerical_conditions','수치 조건·경로'],['evidence','확보할 증거'],['technical_boundary','기술 검토 한계'],['floor_binding_note','층별 연결 한계']])if(e[k])fireData(fireDetails(card,label),e[k]);for(const [k,label] of [['technical_citations','기술기준'],['exception_citations','예외 근거'],['classification_citations','용도·분류 근거']])if(e[k]?.length){const d=fireDetails(card,label+' · '+e[k].length+'건');e[k].forEach(c=>fireCitation(d,c))}
   const fr=source(bundle(),'층별개요');field.append(el('h4','','연결 층별 원천'),table(e.floor_rows.map(i=>({...fr[i],'원천행':String(i)})),[['원천행'],['층번호명','층'],['기타용도','용도'],['면적','면적 ㎡']]));field.append(el('p','','문서 → '+e.documents.join(' / ')),el('p','','실물 → '+e.physical_checks.join(' / ')));
   for(const [k,label] of [['authorization','통제시험 승인'],['isolation','격리·연동 영향'],['stop_conditions','중단 조건'],['restoration','복구 확인']])field.append(el('p','',label+' → '+e.controlled_test[k]));
   for(const [key,label,options] of [['installation','실제 설치',['unknown','present','absent']],['performance','실제 성능',['unknown','not_tested','normal','fault']]]){const l=el('label','',label+' '),select=el('select');for(const value of options){const o=el('option','',({unknown:'미확인',present:'설치 관찰',absent:'미설치 관찰',not_tested:'미시험',normal:'정상 관찰',fault:'이상 관찰'})[value]);o.value=value;select.append(o)}select.value=e[key];select.onchange=()=>{e[key]=select.value;pack.file_local_modified=true;markFileChange(pack);renderFirePriority();const previousGroup=card.dataset.observation;card.dataset.observation=observationGroup(e);
   if(!card.hidden&&previousGroup!==card.dataset.observation&&queue.dataset.active===previousGroup){
    linkedFireCards.set(p,{card,reason:'edit'});
    noticeText.textContent='관찰 상태가 달라져 현재 필터에는 맞지 않습니다. 메모를 이어서 입력할 수 있도록 이 설비만 잠시 표시합니다.';
    note.after(notice);
   }else if(linkedFireCards.get(p)?.card===card&&linkedFireCards.get(p)?.reason==='edit'&&queue.dataset.active===card.dataset.observation){linkedFireCards.delete(p)}
   fireFilterItems(p,filter.value)};l.append(select);record.append(l)}
   const author=el('input');author.value=e.reviewed_by;author.placeholder='검토 작성자';author.setAttribute('aria-label',e.name+' 검토 작성자');author.oninput=()=>{e.reviewed_by=author.value;if(!author.value.trim()){e.reviewed=false;review.checked=false}pack.file_local_modified=true;markFileChange(pack)};const review=el('input');review.type='checkbox';review.checked=e.reviewed;review.onchange=()=>{if(review.checked&&!author.value.trim()){review.checked=false;toast('검토 작성자를 먼저 입력하세요.',true)}e.reviewed=review.checked;pack.file_local_modified=true;markFileChange(pack)};const label=el('label','',' 작성자 검토완료 (승인 아님) ');label.prepend(review);record.append(el('p'),author,label);
   const note=el('textarea','fire-note');note.value=e.note;note.maxLength=12000;note.setAttribute('aria-label',e.name+' 현장 메모');note.style.cssText='display:block;width:100%;min-height:90px;margin-top:12px;font:inherit';note.oninput=()=>{e.note=note.value;pack.file_local_modified=true;markFileChange(pack)};const back=el('button','btn atlas-record-back','설비 상세로 돌아가기');back.type='button';
   back.onclick=()=>{intro.scrollIntoView({block:'start'});jump.focus({preventScroll:true})};
   const nav=el('div','atlas-record-sequence');nav.setAttribute('role','group');nav.setAttribute('aria-label','이 동의 표시 설비 이동');
   const position=el('p','atlas-record-position'),previous=el('button','btn','이전 설비'),next=el('button','btn','다음 설비');
   previous.type=next.type='button';nav.append(position,previous,next);
   fieldRecordNavigation.set(card,{card,building:pack.building_pk,heading:recordTitle,position,previous,next});
   record.append(note,nav,back);card.append(record);p.append(card);
  }
 }
 fireFilterItems(p,filter.value);return p;
}
function fireJSON(value){return JSON.stringify(value).replace(/</g,'\\u003c').replace(/>/g,'\\u003e').replace(/&/g,'\\u0026').replace(/\u2028/g,'\\u2028').replace(/\u2029/g,'\\u2029')}
