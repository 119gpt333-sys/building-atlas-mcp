// Parsed only from the validated page set belonging to this particular library entry.
const publicStatus={failed:'조회 실패',rejected:'원문 검증 보류',limit:'수집 한도 초과 · 상세자료 미수집(0건 아님)',empty:'조회 결과 0건',ok:'조회됨'};
const publicType=i=>i.kind==='permit'?'건축인허가 기본개요':i.type;
function publicSources(p,b){
 const tables=AtlasData.publicTables(b);if(!tables)return;
 p.append(el('h3','','추가 공공자료 · 국토교통부 건축HUB'),el('p','hash',b.public_ledger.queried_at+' · SHA-256 '+b.public_ledger.sha256));
 b.public_ledger.items.forEach((item,i)=>{
  const d=el('details');d.append(el('summary','',publicType(item)+' · '+(item.status==='ok'?tables[i].length+'행':publicStatus[item.status])));
  for(const text of item.pages)d.append(el('pre','public-raw',text));
  if(!item.pages.length)d.append(el('p','fine','검증된 원문이 없습니다. 새로 조회하세요.'));
  p.append(d);
 });
}
const floorKey=r=>JSON.stringify([r['층구분코드명'],r['층번호']]);
const areaValid=v=>typeof v==='string'&&/^\d{1,10}(?:\.\d{1,8})?$/.test(v);
function areaSum(rows){
 if(!rows.length||rows.some(r=>!areaValid(r['면적'])))return null;
 return rows.reduce((sum,r)=>{const [whole,part='']=r['면적'].split('.');return sum+BigInt(whole+part.padEnd(8,'0'))},0n);
}
function areaText(value){
 const s=(value<0n?-value:value).toString().padStart(9,'0');
 return (value<0n?'-':'')+s.slice(0,-8)+'.'+s.slice(-8).replace(/0+$/,'').padEnd(2,'0')+'㎡';
}
function publicFacts(b,tables){
 const [basic,permits,units=[],areas=[]]=tables;
 const index=new Map(basic.map(r=>[r[PK],r])), groups=new Map(),valid=new Map();
 const consistent=chain=>['도로명대지위치','동명칭'].every(k=>new Set(chain.map(r=>r[k]).filter(Boolean).map(v=>v.trim().replace(/\s+/g,' '))).size<=1);
 for(const title of source(b,'표제부')){
  const pk=title[PK],head=index.get(pk),levels=new Map();
  const match=head&&consistent([title,head])&&['대장구분코드명','대장종류코드명'].every(k=>title[k]===head[k]);
  groups.set(pk,{head:match?head:null,title,levels,units:[],areas:[]});
 }
 for(const f of source(b,'층별개요')){
  const levels=groups.get(f[PK]).levels,k=floorKey(f);
  if(!levels.has(k))levels.set(k,{floors:[],units:[],areas:[]});
  levels.get(k).floors.push(f);
 }
 for(const u of units){
  const child=index.get(u[PK]),group=groups.get(child?.['관리상위건축물대장PK']),level=group?.levels.get(floorKey(u));
  if(!group?.head||!level||group.title['대장구분코드명']!=='집합'||child['대장구분코드명']!=='집합'||child['대장종류코드명']!=='전유부')continue;
  const chain=[group.title,group.head,child,u];
  if(!u['호명칭']||!u['층번호']||!u['층구분코드명']||!consistent(chain))continue;
  valid.set(u[PK],{u,chain,level,group});group.units.push(u);level.units.push(u);
 }
 let held=0;
 for(const row of areas){
  const info=valid.get(row[PK]);
  if(!info||!consistent([...info.chain,row])||floorKey(info.u)!==floorKey(row)||row['호명칭']!==info.u['호명칭']||!['전유','공용'].includes(row['전유공용구분코드명'])||!areaValid(row['면적'])){held++;continue}
  info.level.areas.push(row);info.group.areas.push(row);
 }
 return {groups,permits,held,unbound:units.length-valid.size};
}
function appendPublic(root,pk,printing=false,onlyFloor=null){
 const b=bundle(),tables=AtlasData.publicTables(b);if(!tables)return;
 const {groups,permits,held,unbound}=publicFacts(b,tables), g=groups.get(pk);if(!g)return;
 const joint=g.title['대장구분코드명']==='집합';if(onlyFloor&&!joint)return;
 const node=el('section','public-book'),items=b.public_ledger.items;
 const body=el(printing||onlyFloor?'div':'details','public-detail');
 const matched=new Set(g.areas.map(r=>r[PK])),unitCount=g.units.length;
 const label=joint&&[0,2,3].some(j=>items[j].status!=='ok')?'호별 자료 연결 보류':joint?`전유부 ${unitCount}호 연결 · ${matched.size}호의 면적 ${g.areas.length}행`:'기본개요와 인허가 대조';
 const permitStatus=items[1].status==='ok'?permits.length+'건':publicStatus[items[1].status];
 node.append(el('h3','',onlyFloor?'이 층의 호별 기재':joint?'호별 용도와 면적':'공공자료 대조'));
 if(!printing&&!onlyFloor)body.append(el('summary','',label+'  ·  필지 인허가 '+permitStatus+'  ›'));
 else if(!onlyFloor)body.append(el('p','',label+' · 필지 인허가 '+permitStatus));
 const issues=items.filter(i=>i.status!=='ok').map(i=>publicType(i)+' '+publicStatus[i.status]);
 if(!g.head&&items[0].status==='ok')issues.push('기본개요와 동 연결 보류');
 if(held||unbound)issues.push(`필지 전체 연결 보류: 전유부 ${unbound}행, 면적 ${held}행`);
 if(issues.length)node.append(el('p','public-warn',issues.join(' / ')+' · 자료 부재를 뜻하지 않습니다.'));
 if(!onlyFloor&&g.head){
  const zones=['지역코드명','지구코드명','구역코드명'].map(k=>g.head[k]).filter(Boolean);
  if(zones.length)body.append(el('p','',`기본개요 기재 · ${zones.join(' / ')} (현행 규제 확정 아님)`));
 }
 if(joint){
  body.append(el('p','fine','건축물대장 기재입니다. 실제 영업장 경계·현재 영업·소방시설 상태는 현장에서 확인하세요.'));
  const list=[...g.levels.values()].filter(x=>!onlyFloor||x.floors.includes(onlyFloor));
  list.sort((a,b)=>{const n=r=>Number(r['층번호'])*(r['층구분코드명']==='지하'?-1:1);return n(a.floors[0])-n(b.floors[0])});
  for(const level of list){
   const f=level.floors[0],total=areaSum(level.floors),sum=areaSum(level.areas),floor=f['층구분코드명']+' '+f['층번호']+'층';
   if(!level.units.length){if(onlyFloor)body.append(el('p','fine','이 층에 연결된 전유부 기재가 없습니다.'));continue}
   const section=el('div','public-level');
   section.append(el('strong','',floor+(total===null?'':' · 층별개요 '+areaText(total))));
   if(sum!==null){
    const diff=total===null?'':total===sum?' · 합계 일치':' · 차이 '+areaText(total-sum);
    section.append(el('p',total!==null&&total!==sum?'public-warn':'public-sum','전유·공용 행 합계 '+areaText(sum)+diff));
   }
   for(const u of level.units.filter(u=>!matched.has(u[PK])))section.append(el('p','public-warn',u['호명칭']+' · 면적 연결 보류'));
   for(const r of [...level.areas].sort((a,b)=>a['호명칭'].localeCompare(b['호명칭'],'ko',{numeric:true}))){
    const line=el('div','unit-value');line.append(el('b','',r['호명칭']),el('span','',[...new Set([r['주용도코드명'],r['기타용도']].filter(Boolean))].join(' · ')||'용도 미제공'),el('strong','',r['전유공용구분코드명']+' '+r['면적']+'㎡'));section.append(line);
   }
   body.append(section);
  }
  body.append(el('p','fine','차이 = 층별개요 − 연결된 면적 행 합계. 차이를 특정 호의 면적이나 공용면적으로 간주하지 않습니다.'));
 }
 if(permits.length&&!onlyFloor){
  body.append(el('strong','','같은 필지의 인허가 · 동 연결 보류'),el('p','fine','선택 동의 최초 허가일 또는 용도변경 이력으로 적용하지 않습니다. 허가서와 동별 도면을 대조하세요.'));
  for(const r of permits){
   const facts=[r['건축구분코드명']||r['건축구분코드'],r['주용도코드명'],r['연면적(㎡)']&&r['연면적(㎡)']+'㎡',r['호수(호)']&&r['호수(호)']+'호'];
   for(const k of ['건축허가일','착공일','사용승인일','착공연기일'])if(r[k])facts.push(k+' '+date(r[k]));
   body.append(el('p','public-permit',facts.filter(Boolean).join(' · ')||'표시할 항목 미제공'));
  }
 }
 body.append(el('p','fine','국토교통부 건축HUB · 추가 조회 '+dateTime(b.public_ledger.queried_at)+' · 조회 원문은 출처 탭 참조'));
 node.append(body);root.append(node);
}
