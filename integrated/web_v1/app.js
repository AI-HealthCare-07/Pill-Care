
"use strict";
const $=id=>document.getElementById(id);
const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
const sections=["home","loading","result","menu","detail","search"];
let current="home",searchBack="home",file=null,raw=[],entries=new Map(),chosen=new Set(),confirmed=false,epoch=0,controller=null,truncated=false;
function show(id){sections.forEach(x=>$(x).hidden=x!==id);current=id;$("error").textContent="";window.scrollTo(0,0)}
function err(e){$("error").textContent=e.message||String(e)}
async function api(path,opts={}){const r=await fetch("/api/"+path,{...opts,cache:"no-store"});const j=await r.json();if(!r.ok)throw Error(typeof j.detail==="string"?j.detail:"요청 실패");return j}
function button(text,fn,cls="secondary"){const b=node("button",text,cls);b.type="button";b.onclick=fn;return b}
function reset(){epoch++;controller?.abort();file=null;raw=[];entries.clear();chosen.clear();confirmed=false;truncated=false;$("cameraFile").value="";$("galleryFile").value="";$("filename").textContent="";$("consent").checked=false;$("analyze").disabled=true;window.speechSynthesis?.cancel();show("home")}
$("large").onclick=()=>{const big=document.documentElement.classList.toggle("big");$("large").setAttribute("aria-pressed",String(big));$("large").textContent=big?"기본 글씨":"큰 글씨"};
$("camera").onclick=()=>$("cameraFile").click();$("gallery").onclick=()=>$("galleryFile").click();
for(const id of ["cameraFile","galleryFile"])$(id).onchange=()=>{file=$(id).files[0]||null;$("filename").textContent=file?file.name:"";$("analyze").disabled=!file||!$("consent").checked};
$("consent").onchange=()=>$("analyze").disabled=!file||!$("consent").checked;
$("cancel").onclick=reset;document.querySelectorAll(".reset").forEach(b=>b.onclick=reset);
async function loadEntry(c,signal){try{const d=await api("drugs/"+encodeURIComponent(c.item_seq),{signal});return {c,d}}catch(e){if(e.name==="AbortError")throw e;return {c,d:null}}}
$("analyze").onclick=async()=>{
 if(!file||!$("consent").checked)return;
 if(file.size>10*1024*1024)return err(Error("이미지는 최대 10MB입니다."));
 const run=++epoch;controller?.abort();controller=new AbortController();const signal=controller.signal;
 entries.clear();chosen.clear();confirmed=false;truncated=false;raw=[];show("loading");
 try{const f=new FormData();f.append("file",file);f.append("consent","true");const res=await api("user/ocr",{method:"POST",body:f,signal});
 if(run!==epoch)return;
 raw=res.raw_pages||[];
 const candidates=res.db_candidates||[];truncated=candidates.length>20;
 // Look up every displayed candidate, but never silently confirm one.
 const list=await Promise.all(candidates.slice(0,20).map(c=>loadEntry(c,signal)));
 if(run!==epoch)return;
 for(const item of list)entries.set(String(item.c.item_seq),item);
 show("result");render();
 }catch(e){if(run===epoch){show("home");err(e)}}
};
const labels={"DW-01":"운전 회피 관련 문구","DW-02":"졸음·진정 관련 문구","DW-03":"어지러움·시야·인지 관련 문구","DW-04":"관련 정보 확인 필요"};
function selected(){return [...chosen].map(k=>entries.get(k)).filter(x=>x?.d)}
function warning(){
 const items=confirmed?selected():[...entries.values()].filter(x=>!x.c.selection_blocked);
 const codes=new Set(items.flatMap(x=>x.d?.warnings?.codes||[]));
 const unknown=!items.length||items.some(x=>!x.d||!x.d.warnings?.codes?.length||x.d.warnings.codes.includes("DW-04")||x.d.status!=="정상")||truncated||!confirmed;
 const red=codes.has("DW-01"),amber=codes.has("DW-02")||codes.has("DW-03");
 return {tone:red?"red":amber?"amber":"",title:red?"운전 회피 관련 문구 발견":amber?"운전 주의가 필요해요":"운전 주의정보 확인 필요",reason:[...codes].filter(x=>x!=="DW-04").map(x=>labels[x]).filter(Boolean).join(" · ")||"관련 경고를 확인하지 못했거나 정보가 부족합니다.",unknown};
}
function render(){
 const w=warning(),box=$("warning");box.className="warning "+w.tone;
 box.replaceChildren(node("div",w.tone?"⚠":"?", "signal"),node("h1",w.title),node("p",w.reason),node("p",confirmed?"사용자가 확인한 약품의 공식 문구 후보입니다.":"잠정 결과 · 인식된 후보 약품의 공식 문구입니다. 약품명을 먼저 확인하세요."));
 box.append(node("small","키워드 탐지 결과로 조건·부정 표현 등 원문 검토가 필요합니다. 운전 안전을 보장하지 않습니다."));
 if(w.unknown)box.append(node("p","일부 정보가 불확실합니다. 운전 전 의료진에게 확인하세요."));
 const root=$("candidates");root.replaceChildren();
 $("confirmnote").textContent=confirmed?"선택한 약품을 확인했습니다. 선택을 수정하면 다시 확인해야 합니다.":"사진과 일치하는 약품을 모두 선택하세요. 후보가 여러 개일 수 있습니다.";
 if(!entries.size)root.append(node("p","약품명 후보 미확인. 직접 검색하거나 다시 촬영하세요."));
 if(truncated)root.append(node("p","후보가 많아 상위 20개만 표시합니다. 나머지 약품은 직접 검색하세요."));
 for(const [id,{c,d}] of entries){
  const row=node("label",undefined,"candidate"),cb=node("input");cb.type="checkbox";cb.checked=chosen.has(id);cb.disabled=!!c.selection_blocked||!d||(!chosen.has(id)&&chosen.size>=20);
  cb.onchange=()=>{if(cb.checked)chosen.add(id);else chosen.delete(id);confirmed=false;render()};
  const text=node("div");text.append(node("strong",c.name||d?.name||id),node("small",id+" · "+(d?.status||c.status||"허가 상태 미확인")));
  if(c.selection_blocked)text.append(node("small","함량 불일치 · 직접 검색 필요"));
  else if(!d)text.append(node("small","공식 정보 조회 실패"));
  else text.append(node("small",(d.warnings?.codes||[]).map(k=>labels[k]||k).join(" · ")));
  row.append(cb,text);root.append(row);
 }
 $("confirm").disabled=!chosen.size||confirmed;$("more").disabled=!confirmed;
}
$("confirm").onclick=()=>{if(chosen.size){confirmed=true;render()}};
function openSearch(){searchBack=current;$("searchresults").replaceChildren();$("query").value="";show("search")}
$("manual").onclick=openSearch;$("searchmore").onclick=openSearch;$("backsearch").onclick=()=>show(searchBack);
$("searchform").onsubmit=async e=>{e.preventDefault();const root=$("searchresults");root.replaceChildren(node("p","검색 중…"));const run=epoch;try{const list=await api("drugs?q="+encodeURIComponent($("query").value.trim())+"&inactive=false");if(run!==epoch||current!=="search")return;root.replaceChildren();if(!list.length)root.append(node("p","일치 제품이 없습니다."));for(const c of list){const x=node("div",undefined,"panel");x.append(node("strong",c.name),node("p",c.item_seq),button("사진과 일치하는 약품 선택",async()=>{try{const item=await loadEntry(c);if(run!==epoch||current!=="search")return;if(!item.d)throw Error("공식 정보 조회 실패");if(chosen.size>=20&&!chosen.has(String(c.item_seq)))throw Error("한 번에 최대 20개 약품을 확인할 수 있습니다.");entries.set(String(c.item_seq),item);chosen.add(String(c.item_seq));confirmed=false;show("result");render()}catch(e){err(e)}}));root.append(x)}}catch(e){err(e)}};
const tiles=[["⚠","운전 주의사항","운전 관련 공식 문구"],["▤","공식 허가정보","효능·용법·주의사항 원문"],["▣","생활·복약 가이드","확인된 근거와 생활 안내"],["＋","대체 약물 상담","약사·의사에게 대안 문의"],["◷","복용시간 상담","운전 일정과 복용시간"],["✎","전문가 질문지","상담에 필요한 질문"],["☷","인식된 약품 확인","선택 약품과 OCR 원문"],["♪","음성 안내","주의 결과 읽어주기"]];
$("more").onclick=()=>{if(!confirmed)return;const w=warning();$("mini").replaceChildren(node("strong",w.title),node("p",w.reason));show("menu")};
document.querySelectorAll(".backresult").forEach(b=>b.onclick=()=>{show("result");render()});
$("backmenu").onclick=()=>show("menu");
for(const [icon,title,sub] of tiles){const b=button("",()=>detail(title),"tile");b.append(node("span",icon),node("strong",title),node("small",sub));$("tiles").append(b)}
function docs(root,items){for(const d of items||[]){const x=node("details");x.append(node("summary",`${d.name||""} ${d.source==="mfds"?"식약처 허가정보":"e약은요"} · ${d.section||""} · ${d.updated||"갱신일 미확인"}`),node("pre",d.text||""));root.append(x)}}
function detail(title){
 if(!confirmed){show("result");return}
 show("detail");$("detailtitle").textContent=title;const root=$("detailbody");root.replaceChildren();const ds=selected().map(x=>x.d),names=ds.map(d=>d.name).join(", ");
 const note="처방약을 임의로 변경하거나 중단하지 마세요. 복용시간 변경도 의료진과 상담하세요.";
 if(title==="공식 허가정보"||title==="운전 주의사항"){for(const d of ds){root.append(node("h2",d.name));const items=title==="공식 허가정보"?d.documents:d.warnings?.evidence;if(!items?.length)root.append(node("p","해당 공식 문구를 확인하지 못했습니다."));docs(root,items)}}
 else if(title==="인식된 약품 확인"){root.append(node("p",names),button("선택 수정",()=>{show("result");render()}));const x=node("details");x.append(node("summary","OCR 원문 (개인정보 주의)"),node("pre",raw.map(p=>p.native_text||"").join("\n\n")));root.append(x)}
 else if(title==="음성 안내"){const w=warning();const text=w.title+". "+w.reason+". 운전 가능 여부를 확정하지 않습니다.";root.append(node("p",text),button("읽어주기",()=>{if(!window.speechSynthesis)return err(Error("음성 합성 미지원 브라우저"));speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(text);u.lang="ko-KR";speechSynthesis.speak(u)}),button("중지",()=>window.speechSynthesis?.cancel()))}
 else if(title==="생활·복약 가이드"){root.append(node("p","선택한 약품: "+names),node("p","졸음·어지러움 등 이상 증상이 있으면 운전하지 말고 의료진에게 확인하세요."));const answer=node("div");root.append(button("공식 운전 관련 근거 조회",async()=>{answer.replaceChildren(node("p","조회 중…"));try{const r=await api("chat",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({ids:ds.map(d=>String(d.item_seq)),question:"운전 관련 주의사항은?",use_ai:false})});answer.replaceChildren(node("pre",r.answer));docs(answer,r.evidence)}catch(e){answer.replaceChildren(node("p",e.message))}}),answer)}
 else {const q=title==="대체 약물 상담"?"운전이 필요한데 같은 치료 목적의 다른 약물이 적합한지, 졸음 위험은 어떻게 비교해야 하는지 상담하고 싶습니다.":title==="복용시간 상담"?"운전 일정과 처방된 복용시간을 어떻게 조율해야 하는지 상담하고 싶습니다.":"운전할 때 주의할 약품과 증상, 대체 약물 및 복용시간 상담이 필요한지 확인해 주세요.";root.append(node("h2","의료진 상담용 질문"),node("p","현재 확인한 약품: "+names),node("p",q),node("p",note),node("small","자동 대체약 추천 또는 처방 변경 기능은 제공하지 않습니다."))}
}
show("home");
