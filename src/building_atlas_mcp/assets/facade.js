// Field photographs belong only to the offline copy, not the source ledger.
let facadePhotos=[];
const faceKey=(b,pk)=>draftKey(b.atlas_snapshot_id??'file-local',b.source_sha256,pk);
const faceFor=row=>facadePhotos.find(v=>v.key===faceKey(bundle(),row[PK]));
const faceDay=()=>{const d=new Date();return new Date(+d-d.getTimezoneOffset()*60000).toISOString().slice(0,10)};
async function faceHash(v){
 const buf=new TextEncoder().encode(JSON.stringify([v.key,v.date,v.credit,v.jpeg]));
 return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',buf)),x=>x.toString(16).padStart(2,'0')).join('');
}
function faceCheck(ok){if(!ok)throw Error('전경 사진의 대상·파일·출처 또는 크기를 확인하세요.')}
function faceScope(photos,lib){
 faceCheck(Array.isArray(photos)&&photos.length<=40);
 const allowed=new Set(lib.flatMap(b=>source(b,'표제부').map(row=>faceKey(b,row[PK]))));let size=0;
 for(const v of photos){
  faceCheck(v&&allowed.delete(v.key)&&Object.keys(v).sort().join(',')==='credit,date,hash,jpeg,key');
  faceCheck(typeof v.credit==='string'&&v.credit.trim()&&v.credit.length<=220&&!/[\x00-\x1f\u202a-\u202e]/.test(v.credit));
  faceCheck(typeof v.date==='string'&&(!v.date||(/^\d{4}-\d\d-\d\d$/.test(v.date)&&Number.isFinite(Date.parse(v.date))&&new Date(v.date).toISOString().slice(0,10)===v.date)));
  faceCheck(typeof v.jpeg==='string'&&v.jpeg.length<=800000&&(size+=v.jpeg.length)<=5500000&&/^data:image\/jpeg;base64,\/9j\/[A-Za-z0-9+/]+=*$/.test(v.jpeg));
 }
}
async function readFaces(doc,lib){
 const scripts=doc.querySelectorAll('#atlas-facades');faceCheck(scripts.length<=1);
 if(!scripts.length)return [];
 faceCheck(scripts[0].matches('script[type="application/json"]'));
 const photos=JSON.parse(scripts[0].textContent);faceScope(photos,lib);
 for(const v of photos){
  faceCheck(v.hash===await faceHash(v));const img=new Image();img.src=v.jpeg;await img.decode();
  faceCheck(img.naturalWidth>0&&img.naturalHeight>0&&Math.max(img.naturalWidth,img.naturalHeight)<=1600);Object.freeze(v);
 }return photos;
}
function mergeFaces(incoming,next){
 const m=new Map(facadePhotos.map(v=>[v.key,v]));
 for(const v of incoming){if(m.has(v.key)&&m.get(v.key).hash!==v.hash)throw Error('동일한 동의 전경이 다릅니다. 두 파일을 따로 열어 확인하세요.');m.set(v.key,v)}
 const values=[...m.values()];faceScope(values,next);return values;
}
function saveFaces(clone){
 clone.querySelector('#atlas-facades').textContent=fireJSON(facadePhotos);
 clone.querySelectorAll('.facade-card,.facade-dialog,.facade-print').forEach(n=>n.remove());
 clone.querySelector('#atlas-print-document')?.replaceChildren();
}
function faceCaption(v){return '건물 전경 · '+v.credit+' · '+(v.date?'촬영 '+v.date:'촬영일 미상')}
function faceImage(src){const img=el('img');img.src=src;img.alt='건물 전경';return img}
function facePrint(row){
 const fragment=document.createDocumentFragment(),v=faceFor(row);if(!v)return fragment;
 const fig=el('figure','facade-print');fig.append(faceImage(v.jpeg),el('figcaption','',faceCaption(v)));fragment.append(fig);return fragment;
}
function faceDialog(title){
 const d=el('dialog','facade-dialog'),bar=el('div','facade-tools'),close=el('button','btn','닫기');d.setAttribute('aria-label',title);
 bar.append(el('strong','',title),close);d.append(bar);close.onclick=()=>d.close();d.onclose=()=>d.remove();document.body.append(d);return d;
}
async function compactFace(f){
 if(!f||f.size>16*1024*1024)throw Error('16MB 이하의 사진을 선택하세요.');
 const a=new Uint8Array(await f.slice(0,12).arrayBuffer());
 if(!((a[0]===255&&a[1]===216&&a[2]===255)||(a[0]===137&&a[1]===80&&a[2]===78&&a[3]===71)))throw Error('JPG 또는 PNG 사진을 선택하세요.');
 const image=await createImageBitmap(f);
 try{
  if(image.width*image.height>50000000)throw Error('5천만 화소 이하의 사진을 선택하세요.');
  const c=el('canvas');for(const limit of [1600,1200,900,650]){
   const k=Math.min(1,limit/Math.max(image.width,image.height));c.width=Math.max(1,Math.round(image.width*k));c.height=Math.max(1,Math.round(image.height*k));
   const ctx=c.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,c.width,c.height);ctx.drawImage(image,0,0,c.width,c.height);
   const src=c.toDataURL('image/jpeg',.83);if(src.length<=800000&&src.startsWith('data:image/jpeg;base64,/9j/'))return src;
  }throw Error('이미지가 너무 큽니다. 크기를 줄여 주세요.');
 }finally{image.close()}
}
function faceCommit(row,pack,card,v){
 faceCheck(!busy&&card.isConnected&&faceKey(bundle(),row[PK])===draftKey(pack.snapshot_id,pack.source_sha256,pack.building_pk));
 const next=facadePhotos.filter(p=>p.key!==faceKey(bundle(),row[PK]));if(v)next.push(Object.freeze(v));faceScope(next,library);
 facadePhotos=next;markFileChange(pack);$('#print-area').replaceChildren();$('#atlas-print-document')?.replaceChildren();
 renderFirePriority();$('.facade-edit')?.focus({preventScroll:true});toast('전경을 변경했습니다. HTML 저장으로 새 파일을 보관하세요.');
}
function editFace(row,pack,card){
 const d=faceDialog(faceFor(row)?'전경 사진 교체':'전경 사진 등록'),file=el('input','facade-file'),preview=el('div','facade-preview'),dateInput=el('input'),credit=el('input','facade-credit'),confirmBox=el('input','facade-confirm'),ok=el('button','btn primary facade-apply','이 사진 사용'),msg=el('div','facade-message');
 const field=(label,control)=>{const l=el('label','',label);l.append(control);d.append(l)};
 d.append(el('p','',name(row)+' · '+printAddress(row)));file.type='file';file.accept='image/jpeg,image/png';field('촬영 또는 파일 선택 · JPG, PNG / 16MB 이하',file);d.append(preview);
 dateInput.type='date';dateInput.max=faceDay();field('촬영일 (모르면 비워 두세요)',dateInput);
 credit.maxLength=220;credit.placeholder='예: 현장 직접 촬영 / 저작자 · 출처 · 이용조건';field('사진 출처 (필수)',credit);
 const label=el('label','facade-check');confirmBox.type='checkbox';label.append(confirmBox,'선택한 동의 실제 전경이며, 사용·인쇄 권한과 얼굴·차량번호 등 개인정보를 확인했습니다.');
 d.append(label,el('small','','새 HTML과 인쇄물에 포함됩니다. 원본 사진의 위치정보는 복사하지 않습니다. 조사 DB에는 저장되지 않습니다.'),msg,ok);msg.setAttribute('role','alert');
 let jpeg='',seq=0;const update=()=>{ok.disabled=!(jpeg&&confirmBox.checked&&credit.value.trim()&&dateInput.checkValidity())};
 confirmBox.onchange=credit.oninput=dateInput.oninput=update;update();
 file.onchange=async()=>{const ticket=++seq;jpeg='';confirmBox.checked=false;preview.replaceChildren();msg.textContent='사진 준비 중…';update();
  try{const result=await compactFace(file.files[0]);if(ticket!==seq||!d.open)return;jpeg=result;preview.append(faceImage(jpeg));msg.textContent='';update()}
  catch(e){if(ticket===seq)msg.textContent=e.name==='Error'?e.message:'사진을 열 수 없습니다.'}};
 ok.onclick=async()=>{if(ok.disabled)return;ok.disabled=true;const v={key:faceKey(bundle(),row[PK]),date:dateInput.value,credit:credit.value.trim(),jpeg};
  try{v.hash=await faceHash(v);if(!d.open||v.jpeg!==jpeg||!confirmBox.checked||v.credit!==credit.value.trim()||v.date!==dateInput.value)return;faceCommit(row,pack,card,v);d.close()}
  catch(e){msg.textContent=e.message}finally{update()}};d.showModal();
}
function faceLink(text,url){const a=el('a','',text+' ↗');a.href=url;a.target='_blank';a.rel='noopener noreferrer';a.referrerPolicy='no-referrer';return a}
function facePoint(row){return ''}
function facadeCard(pack){
 const b=bundle(),row=titles().find(r=>r[PK]===pack.building_pk),v=faceFor(row),card=el('section','facade-card'),main=el('div','facade-main'),tools=el('div','facade-tools');
 const address=(row['도로명대지위치']||row['대지위치']||b.resolved_address).split('(')[0].trim(),q=encodeURIComponent(address),point=facePoint(row);
 const edit=el('button','btn primary facade-edit',v?'사진 교체':'사진 등록');edit.onclick=()=>editFace(row,pack,card);
 if(v){const zoom=el('button','facade-zoom');zoom.append(faceImage(v.jpeg),el('span','','확대'));zoom.onclick=()=>{const d=faceDialog('전경 확대');d.classList.add('facade-large');d.append(faceImage(v.jpeg),el('p','',faceCaption(v)));d.showModal()};card.append(zoom)}
 const head=el('div','facade-tools');head.append(el('strong','','건물 전경'),el('span','facade-state',v?'등록됨':'사진 미등록'));main.append(head);
 if(v)main.append(el('p','',faceCaption(v)));
 tools.append(edit,faceLink(point?'카카오 로드뷰':'카카오맵에서 로드뷰 선택',point?'https://map.kakao.com/link/roadview/'+point:'https://map.kakao.com/link/search/'+q),faceLink('네이버 지도','https://map.naver.com/p/search/'+q));
 if(v){const remove=el('button','btn facade-delete','삭제');remove.onclick=()=>{if(window.confirm('이 동의 전경을 삭제할까요? 기존 파일은 바뀌지 않습니다.'))faceCommit(row,pack,card,null)};tools.append(remove)}
 const results=b.facade_search,entry=results?.base===b.source_sha256?results.entries?.[row[PK]]:null;
 const ids=Array.isArray(entry?.ids)?entry.ids.filter(id=>Number.isSafeInteger(id)&&id>0).slice(0,4):[];
 const status=entry?.status==='ok'&&ids.length?'후보 '+ids.length+'건':entry?.status==='empty'?'후보 0건':entry?.status==='failed'?'조회 실패':'미조회';
 const more=el('details');more.append(el('summary','','전경 사진 검색 · 위키미디어 공용 '+status));
 const refs=el('div','facade-tools');if(entry?.status==='ok')ids.forEach((id,i)=>refs.append(faceLink('후보 '+(i+1),'https://commons.wikimedia.org/?curid='+id)));
 refs.append(faceLink('네이버 이미지','https://search.naver.com/search.naver?where=image&query='+q+'%20건물%20전경'),faceLink('구글 이미지','https://www.google.com/search?udm=2&q='+q+'%20건물%20전경'));
 more.append(refs,el('p','',address+' · 외부 링크는 새 창에서 열립니다. 검색 결과와 거리뷰는 주변 건물일 수 있습니다. 대상 동과 이용조건을 확인한 사진만 등록하세요.'));
 main.append(tools,more);card.append(main);return card;
}
