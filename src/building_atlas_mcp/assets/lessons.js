// Case library v1. Derived views only; no mutable state or implicit provider calls.
function caseLessons(rows, building){
 const stage=[],assembly=[];
 for(const row of rows){
  if(row['관리건축물대장PK']!==building)continue;
  const words=[row['주용도코드명'],row['기타용도']].map(v=>String(v||'').replace(/\s/g,''));
  if(words.some(x=>/주차장|기계실|계단실|보일러실|창고/.test(x)))continue;
  const tokens=words.flatMap(x=>x.split(/[(),，、/·（）]/));
  const floor=(row['층번호명']||'층 확인 필요').replace(/^지(?:하)?\s*(\d+)층$/,'지하 $1층');
  if(tokens.some(x=>['공연장','기타공연장','연극장','극장','음악당','콘서트홀'].includes(x)))stage.push(floor);
  else if(tokens.some(x=>['집회장','종교집회장','교회','성당','예배당','강당','공회당'].includes(x)))assembly.push(floor);
 }
 const floors=[...new Set(stage.length?stage:assembly)].sort((a,b)=>a.localeCompare(b,'ko',{numeric:true}));
 if(!floors.length)return [];
 const below=floors.some(f=>/^지하|^B\d/i.test(f));
 const where=floors.join('·')+(stage.length?' 공연장':' 집회 공간 후보');
 const items=[];
 if(stage.length)items.push({id:'1',title:'서울 예술의전당 오페라극장 무대 화재',date:'2007.12',publisher:'중앙일보 보도 2012.12.26',url:'https://www.joongang.co.kr/article/10261480',
  fact:'오페라 「라보엠」에서 성냥불을 벽난로에 던지는 장면을 연기하던 중 불이 났다고 보도됐다.',fit:'공연마다 달라지는 열원과 무대 소품',limit:'보도만으로 최종 발화 원인이나 피해 확대 요인은 확정할 수 없다.',
  location:where+' · 무대 양옆과 대기실',action:'실제 불꽃을 쓰는 장면이 있는지 묻고 연출표와 현장을 대조한다. 막·소품과 열원의 간격, 공연 중단과 비상방송 담당자를 확인한다. 불꽃을 재현하지 않는다.'+(below?' 지하에서는 지상 출구까지 계단 합류부와 연기 유입 경로를 확인한다.':''),record:'연출표·사용 승인자료·배치 사진·담당자'});
 
 return items;
}

function incidentBrief(pack,printing=false){
 const b=bundle(), row=titles().find(t=>t[PK]===pack.building_pk);
 if(!row||pack.snapshot_id!==(b.atlas_snapshot_id??'file-local')||pack.source_sha256!==b.source_sha256)throw Error('사고사례 연결 대상 불일치');
 const floors=source(b,'층별개요').filter(r=>r[PK]===pack.building_pk);
 const list=caseLessons(floors.length?floors:[row],pack.building_pk);
 const lane=enrichments.find(x=>x.snapshot_id===pack.snapshot_id&&x.source_sha256===pack.source_sha256&&x.building_pk===pack.building_pk)?.lanes.incidents;
 const block=el('section','case-lessons');
 block.append(el('h3','','관련 사고사례 및 점검 시사점'),el('p','case-scope','국내 발생이 확인된 화재만 다룹니다. 해당 건물 이력과 용도·구조·피난 조건이 비슷한 다른 건물의 사례를 구분합니다. 아래 사례만으로 전체 조사 완료나 무사고를 판단할 수 없습니다.'));
 const stated=lane?.candidates.some(c=>c.identity_status==='same_building');
 block.append(el('p','case-history','이 건물 사고이력 · '+(stated?'공급자 연결 후보가 있어 독립 확인 필요':'미확인')+' — 관리일지와 조사서의 주소·동·층을 대조하세요.'));
 const localNote=caseScopeNote(row);
 if(localNote)block.append(el('p','case-scope',localNote));
 if(lane){
  const status={available:'분류 후보 확보',partial:'일부 자료',unavailable:'조회 불가 또는 미지원',no_verified_sources:'검증된 사례 미확보'};
  let scope='';try{const s=JSON.parse(lane.scope),q=s.query_filters;if(s.coverage?.complete&&q?.sggNmIn)scope=` · ${q.ctpvNmIn} ${q.sggNmIn} 건축·구조물 ${s.coverage.unique_records}건 중 로컬 분류 후보 ${s.matched_candidates}건`}catch{}
  block.append(el('p','case-scope',lane.source+' · '+lane.filters.year+'년 '+status[lane.status]+scope+' · 조회 '+lane.queried_at.slice(0,10)+' · 분류 일치는 동일 건물 확인이 아닙니다.'));
 }else if(!localNote)block.append(el('p','case-scope','지역 화재기록 별도 조회본 없음 · Atlas enrich로 조회 후 다시 내보내세요.'));
 const checks=[];
 for(const c of list){
  const line=el('article','case-fact'),a=el('a','',`[${c.id}] ${c.publisher}`);
  a.href=c.url;a.target='_blank';a.rel='noopener noreferrer';
  line.append(el('b','',`[${c.id}] ${c.title} · ${c.date}`),el('p','',c.fact));
  const more=el(printing?'div':'details','case-source');
  if(!printing)more.append(el('summary','','비교 조건과 한계 · 출처'));
  more.append(el('span','',c.fit+' / '+c.limit+' '),a);line.append(more);block.append(line);checks.push(c);
 }
 // The complete, dated provider lane stays on the equipment tab. Summarize distinct actions here.
 if(lane){
  const seen=new Set();let shown=0;
  for(const check of lane.field_checks){
   const c=lane.candidates.find(c=>c.identity_status==='analogous'&&check.source_ids.includes(c.id));
   if(!c||seen.has(check.action))continue;
   seen.add(check.action);if(seen.size>4)break;
   if(!checks.some(x=>x.sourceId===c.id)){
    let fact=c.quote;
    try{const r=JSON.parse(c.quote);if(String(r.wrinvNo)===c.id&&r.fcltPlcSclsfNm)fact=[r.fcltPlcSclsfNm,r.igtnDmntLclsfNm,r.igtnDmntSclsfNm].filter(Boolean).join(' · ')}catch{}
    block.append(el('p','case-fact',`조사서번호 ${c.id} · ${c.date||'일자 미제공'} · ${fact} / 분류 유사, 규모·피난 조건은 별도 대조`));
   }
   checks.push({id:'조사서 '+c.id,sourceId:c.id,location:check.location,action:check.action,record:check.evidence});shown++;
  }
  if(lane.field_checks.length>shown||lane.candidates.length)block.append(el('p','case-scope','조회본에서 서로 다른 점검 행동을 최대 4개까지 선별합니다. 원문·전체 위치·동일성 미확인 후보는 소방시설·점검 탭에서 확인하세요.'));
 }
 if(!checks.length){block.append(el('p','','현재 연결할 국내 사례가 없습니다. 무사고를 뜻하지 않습니다. 실제 용도와 사고기록부터 확인하세요.'));return block}
 block.append(el('h3','','현장 중점 점검사항'),el('p','case-scope','다른 시설의 사례와 대장 용도로 도출한 권고입니다. 현장 결함·설비 작동·법정 의무 판정이 아닙니다.'));
 for(const c of checks){
  const task=el('article','case-check');
  task.append(el('b','',`[${c.id}] ${c.location}`),el('p','',c.action),el('span','','기록　'+c.record));
  if(printing)task.append(el('p','case-result','결과 / 미확인 사유 _________________________________'));
  block.append(task);
 }
 return block;
}
function caseScopeNote(row){return ''}

