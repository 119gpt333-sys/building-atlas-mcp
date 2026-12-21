/* Source verification runs locally. No network requests or credentials. */
(()=>{'use strict';
const REQUIRED=['총괄표제부','표제부','층별개요','부속지번','오수정화시설','지역지구구역'];
const NF="\n\n⚠️ 이 도구는 요청한 데이터를 찾지 못했습니다. 추측하거나 지어내지 말고, 사용자에게 '해당 데이터 없음'을 명시하세요.\n\n재시도 제안:\n  - find_region으로 코드 재확인\n  - bun/ji 없이 동 전체로 조회\n  - 조회 유형(type_name) 변경";
const stable=v=>JSON.stringify(sort(v));
function sort(v){if(Array.isArray(v))return v.map(sort);if(v&&typeof v==='object'){const o={};Object.keys(v).sort().forEach(k=>{if(k==='__proto__'||k==='constructor'||k==='prototype')throw Error('지원하지 않는 객체 키');o[k]=sort(v[k])});return o}return v}
async function digest(v){if(!globalThis.crypto?.subtle)throw Error('이 브라우저에서 해시 검증을 사용할 수 없습니다. 최신 Chrome 또는 Edge로 열어주세요.');const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(stable(v)));return [...new Uint8Array(bytes)].map(x=>x.toString(16).padStart(2,'0')).join('')}
const norm=v=>String(v||'').trim().replace(/\s+/g,' ');
function parse(text,permit=false){
 const pk=permit?'관리허가대장PK':'관리건축물대장PK';
 if(typeof text!=='string')throw Error('원문 형식 오류');
 const n=(permit?text.trim().replace(/^\[NOT_FOUND\] 건축인허가 /,'[NOT_FOUND] 건축물대장 '):text.trim()).match(/^\[NOT_FOUND\] 건축물대장 '([^'\n]+)' 결과 없음 \(sigungu=(\d{5}), bdong=(\d{5})\)/);
 if(n){if(text.trim()!==(permit?n[0].replace('건축물대장','건축인허가'):n[0])+NF)throw Error('빈 결과 응답 형식 변경');return {type:n[1],total:0,page:1,rows:[],region:[n[2],n[3]]}}
 const m=text.match(/유형=(.*?) · 전체 ([\d,]+)건 · page=(\d+)/);if(!m||/오류|요청 실패|에러|error|exception/i.test(text))throw Error('원문 메타데이터 누락 또는 조회 오류');
 const out={type:m[1],total:Number(m[2].replaceAll(',','')),page:Number(m[3]),rows:[]};
 if(out.total===0){if(!/^\s*(?:총\s*0건\n)?유형=[^\n]+ · 전체 0건 · page=\d+\n(?:조회 결과가 없습니다\.?|데이터가 없습니다\.?|총 0건)(?:\n출처: [^\n]+)?\s*$/.test(text))throw Error('0건 응답에 행이 있거나 형식이 모순됩니다.');return out}
 const lines=text.split(/\r?\n/),hi=lines.findIndex(s=>s.includes(pk));if(hi<0)throw Error('관리 식별자 열 없음');
 const header=lines[hi],tokens=[...header.matchAll(/(?:내진 설계 적용 여부|내진 능력)(?!\S)|\S+/g)],names=tokens.map(m=>m[0]);if(new Set(names).size!==names.length)throw Error('중복 헤더');
 const ends=tokens.map(m=>Array.from(header.slice(0,m.index+m[0].length)).length),starts=[0,...ends.slice(0,-1).map(n=>n+1)];
 for(const line of lines.slice(hi+1)){if(!line.trim()){if(out.rows.length)break;else continue}if(line.startsWith('출처:'))break;const chars=Array.from(line);if(chars.length>ends.at(-1)||ends.slice(0,-1).some(e=>e<chars.length&&chars[e]!==' '))throw Error('원문 열 경계 불일치');const row={};names.forEach((k,i)=>row[k]=chars.slice(starts[i],ends[i]).join('').trim());if(!/^\d+$/.test(row[pk]||''))throw Error('관리 식별자 오류');out.rows.push(row)}
 if(!out.rows.length)throw Error('원문 행 누락');return out;
}
async function validate(b){
 if(!b||b.schema_version!==1||!Array.isArray(b.sources)||typeof b.input_address!=='string'||typeof b.resolved_address!=='string'||typeof b.queried_at!=='string'||!b.region||typeof b.region_response!=='string')throw Error('지원되는 대장 자료 파일이 아닙니다.');
 if(!Number.isFinite(Date.parse(b.queried_at))||!b.validation||b.validation.passed!==true||!Array.isArray(b.validation.errors)||b.validation.errors.length||!Array.isArray(b.validation.warnings)||b.validation.warnings.some(w=>typeof w!=='string'))throw Error('조회시각 또는 검증 상태가 올바르지 않습니다.');
 if(b.sources.length!==6||stable([...b.sources.map(s=>s.type)].sort())!==stable([...REQUIRED].sort()))throw Error('필수 자료 6종이 모두 필요합니다.');
 const expected=await digest({region_response:b.region_response,sources:b.sources.map(s=>({type:s.type,pages:s.pages}))});if(expected!==b.source_sha256)throw Error('원천 해시가 다릅니다. 변경된 자료는 불러올 수 없습니다.');
 let candidates=[...b.region_response.matchAll(/^([^\n]+?)[ \t]+(\d{5})[ \t]+(\d{5})[ \t]*\r?$/gm)],input=b.input_address.match(/^(.+(?:동|읍|면|리|[1-9][0-9]?가))\s+([1-9]\d{0,3})(?:-([1-9]\d{0,3}))?\s*$/);const count=b.region_response.match(/^총 ([0-9]+)건\s/);
 if(count&&count[1]!==String(candidates.length))throw Error('지역 검색 건수 불일치');
 if(input&&count&&candidates.length>1&&candidates.length<20&&norm(input[1]).split(' ').length>=3)candidates=candidates.filter(c=>norm(c[1])===norm(input[1]));
 if(candidates.length!==1||!input)throw Error('일반 지번주소 확인이 필요합니다.');
 const c=candidates[0],label=norm(c[1]),region=b.region;if(region.sigungu_code!==c[2]||region.bdong_code!==c[3]||region.bun!==input[2]||region.ji!==(input[3]||''))throw Error('주소 코드·본부번 불일치');const it=norm(input[1]).split(' '),lt=label.split(' ');if(it.some(t=>!lt.includes(t))||it.at(-1)!==lt.at(-1))throw Error('입력 지역 불일치');
 const addr=label+' '+input[2]+(input[3]?'-'+input[3]:'')+'번지';if(norm(b.resolved_address)!==addr)throw Error('확정 주소 불일치');
 for(const s of b.sources){if(!Array.isArray(s.rows)||!Number.isInteger(s.total)||s.total!==s.rows.length||!Array.isArray(s.pages)||!s.pages.length||new Set(s.pages).size!==s.pages.length)throw Error(s.type+': 원천·건수 오류');const rows=[];for(let i=0;i<s.pages.length;i++){const p=parse(s.pages[i]);if(p.type!==s.type||p.total!==s.total||p.page!==i+1||(s.pages.length>1&&!p.rows.length))throw Error(s.type+': 페이지·유형·총건수 불일치');if(p.region&&(p.region[0]!==region.sigungu_code||p.region[1]!==region.bdong_code))throw Error('빈 결과 지역 불일치');rows.push(...p.rows)}if(stable(rows)!==stable(s.rows)||new Set(rows.map(stable)).size!==rows.length)throw Error(s.type+': 원문 대응 오류');for(const row of rows){if(Object.values(row).some(v=>typeof v!=='string')||norm(row['대지위치'])!==addr||row['대지구분코드']!=='0'||!/^\d+$/.test(row['번']||'')||!/^\d+$/.test(row['지']||'')||Number(row['번'])!==Number(region.bun)||Number(row['지'])!==Number(region.ji||'0'))throw Error('원천 주소 불일치')}}
 const titles=b.sources.find(s=>s.type==='표제부').rows,pks=titles.map(r=>r['관리건축물대장PK']);if(!titles.length||new Set(pks).size!==pks.length||titles.some(r=>!((r['대장구분코드명']==='일반'&&r['대장종류코드명']==='일반건축물')||(r['대장구분코드명']==='집합'&&r['대장종류코드명']==='표제부'))))throw Error('일반/일반건축물 또는 집합/표제부 확인 필요');const totals=b.sources.find(s=>s.type==='총괄표제부').rows;if(totals.length>1)throw Error('총괄표제부 복수');const all=new Set([...pks,...totals.map(r=>r['관리건축물대장PK'])]);for(const s of b.sources)if(s.rows.some(r=>!all.has(r['관리건축물대장PK'])))throw Error('연결되지 않은 관리 식별자');if(b.sources.find(s=>s.type==='층별개요').rows.some(r=>!pks.includes(r['관리건축물대장PK'])))throw Error('층별 식별자 불일치');
 if('public_ledger' in b)await verifyPublic(b,titles);
 if('arch_context' in b){
  const c=b.arch_context,check=v=>{if(!v)throw Error('ArchHub 참고자료 결속·형식 또는 해시 불일치')};
  check(c&&Object.keys(c).sort().join(',')==='base,items,mode,original_query,queried_at,sha256'&&c.base===b.source_sha256&&c.original_query===b.queried_at&&['auto','full'].includes(c.mode));
  check(typeof c.queried_at==='string'&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(c.queried_at)&&Number.isFinite(Date.parse(c.queried_at))&&new Date(c.queried_at).toISOString()===c.queried_at.replace('Z','.000Z'));
  check(Array.isArray(c.items)&&c.items.length<=12);
  for(const i of c.items){check(i&&Object.keys(i).sort().join(',')==='reason,status,text,tool');for(const [k,n] of Object.entries({tool:100,status:60,text:65536,reason:1024}))check(typeof i[k]==='string'&&Array.from(i[k]).length<=n);check(i.tool.trim()&&/^[a-z_]+$/.test(i.status))}
  check(new Set(c.items.map(i=>i.tool)).size===c.items.length);
  const {sha256,...body}=c;check(sha256===await digest(body));
 }
 return true;
}
const books=new WeakMap();
async function verifyPublic(b,titles){
 const check=x=>{if(!x)throw Error('추가 공공자료의 주소·원문·조회 범위 또는 해시 불일치')};
 const d=b.public_ledger, spec=[['ledger','기본개요'],['permit','기본개요']];
 if(titles.some(r=>r['대장구분코드명']==='집합'))spec.push(['ledger','전유부'],['ledger','전유공용면적']);
 check(d&&Object.keys(d).length===4&&d.base===b.source_sha256&&typeof d.queried_at==='string'&&Number.isFinite(Date.parse(d.queried_at))&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)$/.test(d.queried_at)&&new Date(d.queried_at.slice(0,10)).toISOString().slice(0,10)===d.queried_at.slice(0,10));
 check(Array.isArray(d.items)&&stable(d.items.map(i=>[i.kind,i.type]))===stable(spec));
 check(d.sha256===await digest({base:d.base,queried_at:d.queried_at,items:d.items}));
 const tables=d.items.map(item=>{
  const {pages,status,type,kind}=item,permit=kind==='permit',rows=[];
  check(Object.keys(item).length===4&&Array.isArray(pages));
  if(['failed','rejected','limit'].includes(status)){check(!pages.length);return rows}
  check(pages.length>0&&pages.length<=100&&new Set(pages).size===pages.length);
  let count;
  pages.forEach((text,i)=>{
   const p=parse(text,permit);count??=p.total;
   check(p.type===type&&p.page===i+1&&p.total===count&&(p.rows.length||(!count&&pages.length===1)));
   if(p.region)check(p.region[0]===b.region.sigungu_code&&p.region[1]===b.region.bdong_code);
   rows.push(...p.rows);
  });
  check(count===rows.length&&status===(count?'ok':'empty')&&new Set(rows.map(stable)).size===count);
  if(type!=='전유공용면적')check(new Set(rows.map(r=>r[permit?'관리허가대장PK':'관리건축물대장PK'])).size===count);
  for(const r of rows){
   check(norm(r['대지위치'])===norm(b.resolved_address)&&r['대지구분코드']==='0');
   for(const [k,q] of [['번','bun'],['지','ji']])check(/^\d{1,4}$/.test(r[k])&&Number(r[k])===Number(b.region[q]||0));
   if(type!=='기본개요')check(r['대장구분코드명']==='집합'&&r['대장종류코드명']==='전유부');
  }
  return rows;
 });
 books.set(b,tables);
}
window.AtlasData={validate,parse,stable,digest,publicTables:b=>books.get(b)};
})();
