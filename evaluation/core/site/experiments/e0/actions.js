"use strict";
/* E0: clicks, keys, inputs, and the start of the page. Every write goes through post(). */
/* an opened comment box is focused and scrolled clear of the floating sentence dock and of the window bottom */
function cmShow(){
 const x=document.querySelector(".dcm textarea");if(!x)return;x.focus({preventScroll:true});
 const sc=$("msc"),bx=x.closest(".dcm");if(!sc||!bx)return;
 const dk=document.querySelector(".rdock"),lim=Math.min(sc.getBoundingClientRect().bottom,dk?dk.getBoundingClientRect().top:Infinity)-12;
 const over=bx.getBoundingClientRect().bottom-lim;if(over>0)sc.scrollBy({top:over,behavior:"smooth"});
}
function resetReader(){S.tmode="p";S.cmp="ref";S.src=false;S.si=-1;S.dd=false;S.cpos=0;S.rp={};S.sw={};S.pc={};S.scm=false}
function openTest(uid){thide();ncClose(true);S.ps=null;S.test=uid;resetReader();render()}
function rctx(q){
 const t=X.tests[S.test];if(!t)return null;
 const R=t._.items.find(i=>i.req&&i.req.uid===q);if(!R)return null;
 const c=flatUnits(t);
 return {t,R,flat:c.flat,vs:c.vs};
}
/* the grade of one reply, on the page at once and then on the server; the rules are the server's:
   a rank forces its grade, a new grade drops a rank that does not fit, and one best and one worst stand per place */
function gradeLocal(t,req,unit,anchor,body){
 const old=gradeOf(t,req,unit,anchor),g={request:req.uid,unit,anchor,grade:old.grade,rank:old.rank,comment:old.comment};
 if("grade" in body){g.grade=body.grade;if(!((g.rank==="best"&&g.grade===1)||(g.rank==="worst"&&g.grade===-1)))g.rank=null}
 if("rank" in body){g.rank=body.rank;if(g.rank==="best")g.grade=1;else if(g.rank==="worst")g.grade=-1}
 if("comment" in body)g.comment=body.comment;
 /* anchors repeat in every passage: one best / worst per place of ONE passage */
 const pas=uid=>((t.requests||[]).find(r=>r.uid===uid)||{}).passage;
 const rest=(t.grades||[]).filter(x=>!(x.request===req.uid&&x.unit===unit&&x.anchor===anchor)).map(x=>
  g.rank&&x.unit===unit&&x.anchor===anchor&&x.rank===g.rank&&pas(x.request)===req.passage?Object.assign({},x,{rank:null}):x);
 t.grades=rest.concat(hasGrade(g)?[g]:[]);t._.gx=null;
}
function sendGrade(c,unit,anchor,body,draw){
 gradeLocal(c.t,c.R.req,unit,anchor,body);
 if(draw!==false)render();
 return post("/api/grade",Object.assign({test:c.t.uid,request:c.R.req.uid,unit,anchor},body)).then(j=>{if(!j){lastText="";getBundle()}return j});
}
function saveComment(unit,anchor,text,q){
 const c=rctx(q);if(!c||RO()||!anchor)return;
 const g=gradeOf(c.t,c.R.req,unit,anchor);
 if((g.comment||"")===text)return;
 sendGrade(c,unit,anchor,{comment:text},false);
}
/* a repeat is chosen in one column; with the link on, every column that has that repeat follows */
function setRep(a,n){
 S.rp[a]=n;
 if(!S.rsync)return;
 const t=X.tests[S.test];if(!t||n>t.repeats)return;
 t.arms.forEach((_,b)=>{S.rp[b]=n});
}
function stepS(d){
 const t=X.tests[S.test];if(!t)return;
 const c=flatUnits(t);if(!c.flat.length)return;
 S.si=S.si<0?(d>0?0:c.flat.length-1):Math.max(0,Math.min(c.flat.length-1,S.si+d));
 S.follow=true;render();
}
function layoutTables(){
 const tws=[...document.querySelectorAll("#msc .tw")];if(!tws.length)return;
 const sc=$("msc");
 tws.forEach(tw=>tw.style.setProperty("--wx","0px"));
 tws.forEach(tw=>{
  const s=tw.querySelector(".ts"),t=s&&s.querySelector("table.lt");if(!t)return;
  t.style.minWidth="";t.style.width="1px";const need=Math.ceil(t.getBoundingClientRect().width);t.style.width="";
  const avail=s.clientWidth-12;t.style.minWidth=need+"px";
  if(need>avail&&sc){
   const col=tw.parentElement.getBoundingClientRect(),r=sc.getBoundingClientRect();
   const room=Math.max(0,Math.min(col.left-r.left,r.right-col.right)-14);
   tw.style.setProperty("--wx",Math.min(room,Math.ceil((need-avail)/2))+"px");
  }
 });
 tws.forEach(tw=>{const s=tw.querySelector(".ts"),f=()=>{tw.classList.toggle("fl",s.scrollLeft>2);tw.classList.toggle("fr",s.scrollLeft+s.clientWidth<s.scrollWidth-2)};s.onscroll=f;f()});
}
addEventListener("resize",()=>requestAnimationFrame(layoutTables));
/* the columns: one step to the left or right, the reference stays */
function pageCols(d){
 const n=Math.max(0,LAY.nd-LAY.vis),p=Math.max(0,Math.min(n,(S.cpos||0)+d));
 if(p===S.cpos)return;S.cpos=p;render();
}
/* the paging strips cover the side gutters of the grid, from the top of what is seen of it to its bottom */
function placeArrows(){
 const m=document.querySelector(".M"),g=document.querySelector(".cgx"),l=document.querySelector(".cpa.l"),r=document.querySelector(".cpa.r");
 if(!m||!g||!l||!r)return;
 const mr=m.getBoundingClientRect(),gr=g.getBoundingClientRect(),sc=$("msc"),sr=sc?sc.getBoundingClientRect():mr;
 const top=Math.max(gr.top,sr.top),bot=Math.min(gr.bottom,sr.bottom),pg=LAY.pg||PGW;
 const put=(e,x)=>{const v=`left:${Math.round(x)}px;top:${Math.round(top-mr.top)}px;height:${Math.max(0,Math.round(bot-top))}px;width:${pg}px`;if(e.dataset.pos!==v){e.dataset.pos=v;e.style.cssText=v}};
 put(l,gr.left-mr.left+LAY.refw);put(r,gr.right-mr.left-pg);
}
/* the grid moves without a render (the list slides, the page scrolls): the strips follow it every frame */
(function stripLoop(){requestAnimationFrame(stripLoop);if(document.querySelector(".cpa.on"))placeArrows()})();
function fitColumns(){
 if(S.test==null||S.ps||!document.querySelector(".cgx")){LAYN=0;return false}
 const avail=colAvail();
 if(Math.abs(avail-LAY.avail)>.5&&LAYN<3){LAYN++;render();return true}
 LAYN=0;return false;
}
let CWT=0;
addEventListener("resize",()=>{clearTimeout(CWT);CWT=setTimeout(()=>{if(S.test!=null&&!S.ps&&document.querySelector(".cgx"))render()},120)});
if(window.ResizeObserver){const ro=new ResizeObserver(()=>{clearTimeout(CWT);CWT=setTimeout(()=>{if(S.test!=null&&!S.ps&&document.querySelector(".cgx")&&Math.abs(colAvail()-LAY.avail)>.5)render()},140)});ro.observe($("lw"));ro.observe($("body"))}
/* the wheel outside the column text, or a sideways swipe, pages the columns; the wheel over the repeat numbers of a column switches its repeat */
let WGL=0,WRT=0;
document.addEventListener("wheel",e=>{
 if(!B||S.test==null||S.ps||S.m||S.tx||S.dl)return;
 const dt=e.target.closest&&e.target.closest(".rdots");
 if(dt){
  e.preventDefault();const now=performance.now();if(now-WRT<110)return;WRT=now;
  const t=X.tests[S.test],a=+dt.dataset.a,cur=(S.rp&&S.rp[a])||1,n=Math.max(1,Math.min(t.repeats,cur+(e.deltaY>0?1:-1)));
  if(n!==cur){setRep(a,n);render()}return;
 }
 const tg=e.target;if(!tg.closest||e.ctrlKey||tg.closest("textarea,input,select,[contenteditable]")||rvOff()||!tg.closest(".M")||LAY.nd<=LAY.vis)return;
 const now=performance.now(),fresh=now-WGL>200;WGL=now;
 /* over a column's text the wheel scrolls the page; the columns move together */
 const sc=$("msc"),canV=!!sc&&sc.scrollHeight>sc.clientHeight+1,hx=Math.abs(e.deltaX)>Math.abs(e.deltaY);
 if(!hx&&canV&&tg.closest(".cgx .cc"))return;
 const d=hx?e.deltaX:(e.deltaY||0);if(!d)return;
 e.preventDefault();
 /* one page for a whole gesture: it ends after a pause without wheel events */
 if(!fresh)return;
 pageCols(d>0?1:-1);
},{passive:false});
/* the prompt editor is as tall as its text (the box around it scrolls, as it does for the saved text) */
function ptFit(x){
 const bd=x.parentElement,st=bd.scrollTop;
 x.style.height="0px";const h=Math.max(66,x.scrollHeight);x.style.height=h+"px";bd.scrollTop=st;
 if(S.m)S.m.ph=h;
}
/* A test that was not run has one thing to do. On entering it the Run button glows red and fades, once; a render
   while staying does not repeat it. Not when the red next-step mark already shows on the button, nor on a problem. */
const PZ={uid:null};
function pulseRun(){
 if(S.test==null||S.ps){PZ.uid=null;return}
 if(PZ.uid===S.test)return;
 PZ.uid=S.test;
 const t=X.tests[S.test],b=document.querySelector('.M>.fdet[data-act="trun"]');
 if(!t||!b||t._.ts!=="new"||b.classList.contains("nx")||RO()||problemsOf().length)return;
 b.animate([
  {color:"#f4f4f4",boxShadow:"0 10px 28px rgba(0,0,0,.78),0 2px 6px rgba(0,0,0,.6),inset 0 1px 0 rgba(255,255,255,.08),0 0 0 0 rgba(229,56,59,0)"},
  {color:"#e5383b",boxShadow:"0 10px 28px rgba(0,0,0,.78),0 2px 6px rgba(0,0,0,.6),inset 0 1px 0 rgba(255,255,255,.08),0 0 26px 3px rgba(229,56,59,.5)",offset:.4},
  {color:"#f4f4f4",boxShadow:"0 10px 28px rgba(0,0,0,.78),0 2px 6px rgba(0,0,0,.6),inset 0 1px 0 rgba(255,255,255,.08),0 0 0 0 rgba(229,56,59,0)"}
 ],{duration:1800,easing:"ease-in-out"});
}
/* model data: hidden data is not drawn. Its boxes stay in the page. Only the part of a box that really moves the
   text below is animated: a column head never gets lower than the reference head beside it, so a box that shrinks
   past that floor moves nothing, and easing the whole box made the text stop early with a jolt. The move of the text
   is measured with the boxes closed and open, and the boxes run over exactly that distance. */
const RVMS=300,RVE="cubic-bezier(.4,0,.2,1)";let RVA=null;
const mdBoxes=()=>[...document.querySelectorAll(".M .mdbox")];
/* where the text under the model data starts: the prompt bar (one model) or the first cell (several) */
function mdY(){const e=document.querySelector(".M .cgx .prow .cc.pc")||document.querySelector(".M .pfw");return e?e.getBoundingClientRect().top:0}
function mdShut(on){const m=document.querySelector(".M");if(m)m.classList.toggle("mdm",on);void document.body.offsetHeight}
function mdRun(bs,from,to,op,done){
 RVA&&RVA.forEach(a=>a.cancel());
 RVA=bs.map((b,i)=>b.animate([{height:from[i]+"px",opacity:op[0]},{height:to[i]+"px",opacity:op[1]}],{duration:RVMS,easing:RVE,fill:"forwards"}));
 const a0=RVA[0];if(!a0){done&&done();return}
 a0.onfinish=()=>{const all=RVA;RVA=null;done&&done();all.forEach(a=>a.cancel())};
}
function mdReveal(change){
 const y0=mdY();change();render();
 const bs=mdBoxes(),h=bs.map(b=>b.getBoundingClientRect().height),d=Math.max(0,mdY()-y0);
 mdRun(bs,h.map(x=>Math.max(0,x-d)),h,[0,1]);
}
function mdFold(key,change){
 const bs=mdBoxes();if(!bs.length){change();render();return}
 const h=bs.map(b=>b.getBoundingClientRect().height),y1=mdY();
 mdShut(true);const d=Math.max(0,y1-mdY());mdShut(false);
 S.rvf=key;render();
 mdRun(bs,h,h.map(x=>Math.max(0,x-d)),[1,0],()=>{S.rvf=null;change();render()});
}
function afterRender(){
 pulseRun();
 {const x=document.querySelector(".rni");if(x&&document.activeElement!==x)x.focus()}
 mdlMore();
 {const x=document.querySelector('#mdl textarea[data-f="ptext"]');if(x)ptFit(x)}
 if(fitColumns())return;
 placeArrows();
 layoutTables();
 if(typeof hvReapply==="function")hvReapply();
 rhReapply();pairAnim();pairHoverReapply();
 if(S.follow){S.follow=false;showAnchor()}
}
function showAnchor(){
 const a=document.querySelector(".pl .sn.hl, .pc .sn.hl"),sc=$("msc");if(!a||!sc)return;
 const r=a.getBoundingClientRect(),s=sc.getBoundingClientRect();
 if(r.top<s.top+70||r.bottom>s.bottom-120)sc.scrollTop+=r.top-s.top-s.height/3;
}
function swToggle(sw){
 const p=sw.querySelector(".swp");if(sw._a)sw._a.cancel();
 const opening=!sw.classList.contains("so")||!!sw._closing;sw._closing=!opening;sw.classList.add("so");
 const h=p.offsetHeight,cs=getComputedStyle(p),full={height:h+"px",paddingTop:cs.paddingTop,paddingBottom:cs.paddingBottom,opacity:1},zero={height:"0px",paddingTop:"0px",paddingBottom:"0px",opacity:0};
 p.style.overflow="hidden";
 const a=sw._a=p.animate(opening?[zero,full]:[full,zero],{duration:opening?360:220,easing:opening?MEASE:MOUT});
 a.onfinish=()=>{p.style.overflow="";sw._a=null;sw._closing=false;if(!opening)sw.classList.remove("so")};
 a.oncancel=()=>{p.style.overflow=""};
}
const SW_KEY=sw=>{const r=sw.closest(".prow");return r?r.dataset.k:sw.closest(".pfw")?"prompt":null};

let PTXD=null;   /* where the button went down: a click far from it ended a drag */
document.addEventListener("mousedown",e=>PTXD=[e.clientX,e.clientY],true);
const ptOffset=(el,node,off)=>{const w=document.createRange();w.setStart(el,0);w.setEnd(node,off);return w.toString().length};
/* the saved prompt's text becomes the editor of a new version; from..to is selected there (-1: the end).
   A new version kept from before has its own text, so it gets the caret at the end */
function ptStart(el,P,from,to){
 const f=S.m,fresh=!f.ptext.trim(),bd=el.closest(".pbd"),st=bd?bd.scrollTop:0,col=getComputedStyle(el).color;
 if(fresh){f.ptext=P.text;f.ph=el.offsetHeight}
 f.edit=true;render();
 const x=document.querySelector('textarea[data-f="ptext"]');if(!x)return;
 x.getAnimations().forEach(a=>a.cancel());
 ptFit(x);if(bd)bd.scrollTop=st;
 if(fresh)x.animate([{color:col},{color:getComputedStyle(x).color}],{duration:360,easing:MEASE});
 const at=k=>fresh&&k>=0?Math.min(k,x.value.length):x.value.length;
 x.setSelectionRange(at(from),at(to));x.focus({preventScroll:true});if(bd)bd.scrollTop=st;
}
/* typing, deleting, cutting or pasting over text selected in the saved prompt: the new version opens with the
   same selection before the key does its work, so it applies there. Copying changes nothing */
document.addEventListener("keydown",e=>{
 if(!B||!S.m||S.m.edit||S.m.ptext.trim()||RO())return;
 const cmd=e.ctrlKey||e.metaKey,edits=cmd&&!e.altKey?e.code==="KeyV"||e.code==="KeyX"||e.key==="Backspace"||e.key==="Delete":e.key.length===1||["Backspace","Delete","Enter"].includes(e.key);
 const sel=getSelection(),el=document.querySelector('#mdl .ptx[data-act="ptxed"]');
 if(!edits||!el||!sel.rangeCount||sel.isCollapsed||e.target.closest("input,textarea"))return;
 const r=sel.getRangeAt(0),P=B.prompts.find(p=>p.uid===S.m.prompt);
 if(!P||!el.contains(r.startContainer)||!el.contains(r.endContainer))return;
 ptStart(el,P,ptOffset(el,r.startContainer,r.startOffset),ptOffset(el,r.endContainer,r.endOffset));
});
function act(a,d,el,ev){
 if(a==="nop")return true;
 if(psAct(a,d,ev))return true;
 switch(a){
  case "tgl":toggleList();return true;
  case "exp":thide();S.ps=null;S.test=null;S.seg="got";S.dd=false;render();return true;
  case "seg":S.ps=null;S.test=null;S.seg=d.v;S.dd=false;render();return true;
  case "back":S.ps=null;S.test=null;S.seg="got";S.dd=false;render();return true;
  case "e0t":case "run":openTest(d.uid);return true;
  case "newtest":if(RO())return true;thide();if(!B.hosts.length)return toast("No host is set up"),true;S.m=S.draft||newForm();S.m.dd=false;S.m.cp=false;render();return true;
  case "newtestp":{if(RO())return true;thide();const had=S.draft;S.m=had||newForm();if(!(had&&S.m.ptext.trim())){S.m.prompt=d.p;S.m.edit=false;if(!had)S.m._0=sig(S.m)}render();return true}
  case "trun":nxSet("run");post("/api/queue/add",{test:d.uid}).then(j=>{if(j)post("/api/queue/continue",{})});return true;
  case "qpause":post("/api/queue/pause",{});return true;
  case "qcont":post("/api/queue/continue",{});return true;
  case "qpall":post(B.status&&B.status.paused?"/api/queue/continue":"/api/queue/pause",{});return true;
  case "qtog":S.open=!S.open;thide();render();return true;
  case "qrm":post("/api/queue/remove",{test:d.uid});return true;
  case "qadd":{
   const inq=new Set(B.queue||[]),items=testList().filter(t=>!inq.has(t.uid)&&t._.done<t._.total).map(t=>["qaddt",t.uid,esc(t.name)+" · "+esc(promptOf(t).name)]);
   const r=el.getBoundingClientRect();
   if(!items.length){toast("Every test is queued or done");return true}
   ctxMenu(r.right,r.top,items,true);return true}
  case "qaddt":ctxClose();post("/api/queue/add",{test:d.id});return true;
  case "stop":stopAsk();return true;
  case "restart":thide();{const c=B.status&&B.status.code;post("/api/restart",{}).then(j=>{if(j){RST=c;render()}})}return true;
  case "probs":thide();S.pb=true;render();return true;
  case "hretry":post("/api/hosts/refresh",{}).then(()=>{toast("Asking again");setTimeout(()=>{if(typeof getBundle==="function")getBundle()},5000)});return true;
  case "stopnow":post("/api/stop",{mode:"pause_stop"}).then(()=>{S.stop=false;toast("Stopping");render()});return true;
  case "stopbg":post("/api/stop",{mode:"background"}).then(()=>{S.stop=false;toast("The tests go on. You can close this page.");render();try{window.close()}catch(e){}});return true;
  case "mclose":if(S.pv){pvClose();return true}if(S.tx&&S.tx.ret)txBack();else mdlClose();return true;
  case "e0pk":{
   thide();const u=d.uid,p=S.e0pk||{};
   const flip=()=>{if(p.all){const o={};B.tests.forEach(t=>{o[t.uid]=true});delete o[u];S.e0pk=o}else if(p[u])delete p[u],S.e0pk=p;else S.e0pk=Object.assign({},p,{[u]:true})};
   if(S.rvf||RVA)return true;
   if(pk0(u))mdFold(u,flip);else mdReveal(flip);
   return true}
  case "e0all":thide();S.rvf=null;S.e0pk={all:true};render();return true;
  case "e0hide":thide();S.rvf=null;S.e0pk={};render();return true;
  case "tmode":S.tmode=d.v;if(d.v==="s"&&S.si<0)S.si=0;S.scm=false;render();return true;
  case "cmpm":if(S.src){S.src=false;S.dd=false}else S.dd=!S.dd;render();return true;
  case "srcv":S.src=true;S.dd=false;render();return true;
  case "cpg":pageCols(+d.d);return true;
  case "colsw":S.col=d.v;try{localStorage.setItem("evalhub.cols",S.col)}catch(e){}S.cpos=0;render();return true;
  case "rp":setRep(d.a,+d.v);render();return true;
  case "rsync":S.rsync=!S.rsync;try{localStorage.setItem("evalhub.rsync",S.rsync?"1":"")}catch(e){}render();return true;
  case "refx":S.refc=!S.refc;try{localStorage.setItem("evalhub.refc",S.refc?"1":"")}catch(e){}render();return true;
  case "cmp":S.cmp=d.v;S.dd=false;S.si=S.tmode==="s"?0:-1;render();return true;
  case "sa":{const t=X.tests[S.test];if(!t)return true;const i=flatUnits(t).flat.findIndex(u=>u.id===d.g&&u.pi===+d.pi);S.si=i===S.si?-1:i;if(S.si<0)S.scm=false;render();return true}
  case "sstep":stepS(+d.d);return true;
  case "grade":case "rank":{
   const c=rctx(d.q);if(!c||RO())return true;
   const g=gradeOf(c.t,c.R.req,d.u,d.a);
   sendGrade(c,d.u,d.a,a==="grade"?(g.grade===+d.v?{grade:null,rank:null}:{grade:+d.v}):{rank:g.rank===d.r?null:d.r});return true}
  case "scm":{if(S.si<0)return true;const o=S.scm!==d.q;cmClose(true);if(o)S.scm=d.q;render();cmShow();return true}
  case "pdot":{
   const t=X.tests[S.test];if(!t)return true;
   const cols=colsOf(t),ci=+d.ci,to=d.to==="ref"?"ref":+d.to;if(!cols[ci]||(to!=="ref"&&(!cols[to]||ci===to)))return true;
   S.pbase=Object.assign({},S.pbase,{[t.uid+":"+colId(cols[ci])]:to==="ref"?"ref":colId(cols[to])});
   render();return true}
  case "pset":{
   const t=X.tests[S.test];if(!t||RO())return true;
   const v=+d.v,now=scoreOf(t,d.q,d.b,d.u,d.a);
   post("/api/pair",{test:t.uid,a:d.q,b:d.b,unit:d.u,anchor:d.a,score:now===v?"clear":v,blind:!pk0(t.uid)});return true}
  case "pcom":{const o=!S.pc[d.k];cmClose(true);if(o)S.pc={[d.k]:true};render();cmShow();return true}
  case "note":thide();ncOpen(S.test,d.nk,el);return true;
  case "rerun":post("/api/test/rerun_cut",d.n?{uid:d.uid,max_tokens:+d.n}:{uid:d.uid}).then(j=>{if(j)toast("Queued again")});return true;
  case "exmenu":{const r=el.getBoundingClientRect();ctxMenu(r.left,r.bottom+4,EXPORT_ITEMS(d.uid));return true}
  case "exai":ctxClose();forAiCopy(d.id);return true;
  case "exaimd":ctxClose();forAiSave(d.id);return true;
  case "exdata":case "exall":ctxClose();exportTest(d.id,a==="exdata"?"data":"all");return true;
  case "tdel":ctxClose();S.dl={test:d.id,reason:""};render();return true;
  case "ddel":{
   const dl=S.dl;if(!dl)return true;
   const rs=dl.reason.trim(),body=rs?{reason:rs}:{};
   /* remembered for Undo: the name, and the place in the queue */
   const q=(B.queue||[]),qi=dl.test?q.indexOf(dl.test):-1,after=qi>0?q[qi-1]:null;
   const what=dl.ps?"Passage "+passTitle(passOf(dl.ps)):"Test "+(X.tests[dl.test]?X.tests[dl.test].name:"");
   const p=dl.ps?post("/api/passage/delete",Object.assign({uid:dl.ps},body)):post("/api/test/delete",Object.assign({uid:dl.test},body));
   p.then(j=>{if(!j)return;const was=dl.test,ps=dl.ps;mdlClose(()=>{if(was&&S.test===was){S.test=null;S.seg="got"}if(ps&&S.ps){S.ps={v:"list"}}render()});
    undoToast(what+" deleted",()=>{(ps?post("/api/passage/undelete",{uid:ps}):post("/api/test/undelete",{uid:was,queued:qi>=0,after})).then(r=>{if(r)toast(what+" is back")})})});return true}
  case "addtext":if(RO())return true;S.m=null;S.tx=newTx(null);render();return true;
  case "txl":S.tx[d.half==="source"?"label_source":"label_reference"]=d.v;render();return true;
  case "txadd":addText();return true;
  case "txla":{const h=d.half+"_links";S.tx[h]=S.tx[h].concat("");render();const q=document.querySelectorAll('[data-txl="'+d.half+'"]');if(q.length)q[q.length-1].focus();return true}
  case "txlx":{const h=d.half+"_links";S.tx[h]=S.tx[h].filter((_,i)=>i!==+d.i);render();return true}
 }
 /* the New test window */
 const f=S.m;if(!f)return false;
 if(a!=="mdd"&&a!=="mmodel"&&a!=="mmadd")f.dd=false;if(a!=="mcopy"&&a!=="mcp")f.cp=false;
 switch(a){
  case "mdd":f.dd=f.dd==="set"?false:"set";f.cp=false;render();return true;
  case "mmadd":f.dd=f.dd==="add"?false:"add";f.cp=false;render();return true;
  case "hcheck":{const h=B.hosts.find(x=>x.id===d.host);if(h&&h.check&&h.check.state!=="idle")return true;post("/api/hosts/check",{host:d.host}).then(()=>{if(typeof getBundle==="function")getBundle()});return true}
  case "mmodel":if(f.dd==="add"&&f.arms.length<MAXARMS){f.arms.push(newArm(d.v));f.cur=f.arms.length-1}else applyModel(f.arms[f.cur],d.v);f.dd=false;render();return true;
  case "mchip":f.cur=+d.i;render();return true;
  case "mchipx":{const i=+d.i;if(f.arms.length>1){f.arms.splice(i,1);if(i<f.cur||f.cur>=f.arms.length)f.cur=Math.max(0,f.cur-1)}render();return true}
  case "mset":f.arms[f.cur].set[d.k]=d.v;render();return true;
  case "mmax":f.arms[f.cur].set[d.k]=d.v;render();return true;
  case "mprompt":f.prompt=d.v;f.edit=false;render();return true;
  case "medit":{const P=B.prompts.find(p=>p.uid===f.prompt);f.edit=true;if(!f.ptext.trim())f.ptext=P?P.text:"";render();return true}
  /* a click in the text of a saved prompt starts a new version from it in place: the editor takes the text's
     place with the same layout and scroll, the caret where the click was; only the new tab and the button change */
  case "ptxed":{
   const P=B.prompts.find(p=>p.uid===f.prompt);if(!P)return true;
   /* a drag or a shift-click that selects text ends in a click too: leave the selection, to be copied */
   if(ev&&(ev.shiftKey||PTXD&&Math.hypot(ev.clientX-PTXD[0],ev.clientY-PTXD[1])>4))return true;
   let at=-1;
   if(ev&&document.caretRangeFromPoint){
    const r=document.caretRangeFromPoint(ev.clientX,ev.clientY);
    if(r&&el.contains(r.startContainer))at=ptOffset(el,r.startContainer,r.startOffset);
   }
   ptStart(el,P,at,at);
   return true}
  case "mpcancel":f.edit=false;f.ptext="";render();return true;
  case "mpres":f.edit=true;render();return true;
  case "mptx":S.tx=newTx(f);render();return true;
  case "mpas":f.pas=f.pas.includes(d.v)?f.pas.filter(x=>x!==d.v):f.pas.concat(d.v);render();return true;
  case "mrep":f.reps=Math.max(1,Math.min(9,f.reps+ +d.d));render();return true;
  case "mdown":{const bd=document.querySelector("#mdl .mbd");if(bd)bd.scrollBy({top:bd.clientHeight,behavior:"smooth"});return true}
  case "mcopy":f.cp=!f.cp;render();return true;
  case "mcp":{const t=X.tests[d.v];if(t)fromTest(f,t);f.cp=false;render();return true}
  case "mrun":addTest();return true;
 }
 return false;
}
document.addEventListener("click",e=>{
 const sw=e.target.closest&&e.target.closest(".swh[data-sw]");
 if(sw){const box=sw.closest(".sw"),k=SW_KEY(box),opening=!box.classList.contains("so")||!!box._closing;swToggle(box);if(k!=null)S.sw[k]=opening;return}
 const el=e.target.closest&&e.target.closest("[data-act]");
 if(!el||!B)return;
 if(el.closest("#ncard"))return;
 const a=el.dataset.act;
 if(a!=="sa"&&a!=="cmp"&&a!=="mdd"&&a!=="mmodel"&&a!=="mmadd")thide();
 if(act(a,el.dataset,el,e))e.stopPropagation();
});
/* the two downloads of a test: the menu items and the download itself (a link click, the page stays) */
const EXPORT_ITEMS=u=>[["exai",u,"Copy for AI"],["exaimd",u,"Save for AI (.md)"],"-",["exdata",u,"Ratings and comments"],["exall",u,"Everything"]];
/* "For AI" (owner 2026-12-14, Q148-Q150): a short Markdown text to paste into a chat with another model, to ask how to
   change the prompt. The prompt, goal and models once, a tally per model, then only the cases: every rating with a
   comment and every dislike / worst, with its source, reference and reply; identical cases of repeats are merged */
const GWORD={1:"like",0:"so-so","-1":"dislike"};
function forAiOf(t){
 const arms=t.arms||[],names=arms.map((_,a)=>modelOf(t,a).name);
 const label=a=>names.filter(n=>n===names[a]).length>1?names[a]+" #"+(a+1):names[a];
 const L=[],goal=goalOf(t),pr=promptOf(t);
 L.push("# Translation prompt test: "+t.name);
 if(goal)L.push("","Goal: "+goal);
 if(commentOf(t))L.push("","Human comment on the whole test: "+commentOf(t));
 L.push("","## Prompt","","```",pr.text.replace(/```/g,"'''"),"```","","## Models");
 arms.forEach((_,a)=>{
  const M=modelOf(t,a),s=armOf(t,a).settings||{},kv=Object.keys(s).filter(k=>s[k]!=null&&s[k]!=="").map(k=>k+" "+s[k]);
  L.push("- "+label(a)+(M.model&&M.model!==M.name?" ("+M.model+")":"")+(kv.length?": "+kv.join(", "):": default settings"));
 });
 L.push("","## Tally","","Marks by the human reader, per sentence or paragraph. Vs reference: -2..+2, + means the reply was better than the human reference translation.");
 arms.forEach((_,a)=>{
  const g=gradeCounts(t,a),r=scoreRef(t,a);
  L.push("- "+label(a)+": like "+g.like+", so-so "+g.so_so+", dislike "+g.dislike+", best "+g.best+", worst "+g.worst+
   (r.n?", vs reference "+(r.mean>0?"+":"")+(Math.round(r.mean*100)/100)+" (n "+r.n+")":""));
 });
 const cases=new Map();
 t._.items.filter(i=>i.req).forEach(item=>{
  const p=passOf(item.pu);
  readRows(t,item,null).forEach(row=>{
   const pa=row.pa,units=row.units.map((u,k)=>({u,src:row.whole?pa.srcText:pa.units[k].src,ref:row.whole?pa.refText:pa.units[k].ref,out:u.out.join(" ")}));
   if(row.paraUnit)units.push({u:row.paraUnit,src:pa.units.map(x=>x.src).join(" "),ref:pa.units.map(x=>x.ref).join(" "),out:row.units.map(u=>u.out.join(" ")).filter(Boolean).join(" ")});
   units.forEach(({u,src,ref,out})=>{
    const g=gradeOf(t,item.req,u.unit,u.id);
    if(!g.comment&&g.grade!==-1&&g.rank!=="worst")return;
    const vr=scoreOf(t,item.req.uid,"reference",u.unit,u.id);
    const marks=[g.grade!=null?GWORD[g.grade]:null,g.rank,vr!=null?"vs reference "+(vr>0?"+":"")+vr:null].filter(Boolean).join(", ");
    const where=passTitle(p)+", "+(u.unit==="p"?"paragraph "+pa.pn:"paragraph "+pa.pn+", sentence "+u.id);
    const key=[item.arm,where,out,marks,g.comment].join("\u0001");
    const c=cases.get(key);
    if(c){c.reps.push(item.rep);return}
    cases.set(key,{arm:item.arm||0,where,src,ref,out,marks,comment:g.comment,reps:[item.rep]});
   });
  });
 });
 L.push("","## Cases","");
 if(!cases.size)L.push("No rating with a comment, no dislike and no worst yet.");
 let n=0;
 cases.forEach(c=>{
  n++;
  const reps=t.repeats>1?" — repeat"+(c.reps.length>1?"s ":" ")+c.reps.join(", "):"";
  L.push("### "+n+". "+c.where+(arms.length>1?" — "+label(c.arm):"")+reps);
  if(c.marks)L.push("Marks: "+c.marks);
  L.push("Source: "+c.src,"Reference: "+c.ref,"Reply: "+(c.out||"(nothing)"));
  if(c.comment)L.push("Comment: "+c.comment);
  L.push("");
 });
 return L.join("\n").replace(/\n{3,}/g,"\n\n").trim()+"\n";
}
/* a rough token count: about 4 characters per token in Latin text, 2.5 in other scripts */
const tokEst=s=>{const lat=(s.match(/[\x00-\x7f]/g)||[]).length;return Math.round(lat/4+(s.length-lat)/2.5)};
const kFmt=n=>n>=1000?(Math.round(n/100)/10)+"k":String(n);
function forAiCopy(uid){
 const t=X.tests[uid];if(!t)return;
 const s=forAiOf(t),done=()=>toast("Copied for AI · ~"+kFmt(tokEst(s))+" tokens");
 const old=()=>{const ta=document.createElement("textarea");ta.value=s;ta.style.position="fixed";ta.style.opacity="0";document.body.appendChild(ta);ta.select();
  let ok=false;try{ok=document.execCommand("copy")}catch(x){}ta.remove();ok?done():toast("Could not copy")};
 if(navigator.clipboard&&window.isSecureContext)navigator.clipboard.writeText(s).then(done,old);else old();
}
function forAiSave(uid){
 const t=X.tests[uid];if(!t)return;
 const blob=new Blob([forAiOf(t)],{type:"text/markdown"});
 const a=document.createElement("a"),url=URL.createObjectURL(blob);
 a.href=url;a.download="test-"+(String(t.name).replace(/[^A-Za-z0-9._-]+/g,"-").replace(/^[-.]+|[-.]+$/g,"")||uid)+"-for-ai.md";
 a.style.display="none";document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function exportTest(uid,kind){
 const a=document.createElement("a");
 a.href="/api/export?test="+encodeURIComponent(uid)+"&kind="+kind;a.download="";a.style.display="none";
 document.body.appendChild(a);a.click();a.remove();
}
/* a click outside a menu closes it */
document.addEventListener("click",e=>{
 if(!B||!e.target.closest)return;
 if(S.dd&&!e.target.closest(".cmpb")){S.dd=false;render()}
 if(S.m&&S.m.dd&&!e.target.closest(".mdm,.mchp")){S.m.dd=false;render()}
 if(S.m&&S.m.cp&&!e.target.closest(".cpm,[data-act=mcopy]")){S.m.cp=false;render()}
});
document.addEventListener("contextmenu",e=>{
 if(!B||RO()||!e.target.closest)return;
 const row=e.target.closest("#L .xr[data-uid]"),pr=e.target.closest("#mdl .mrow[data-pid]");
 if(row){e.preventDefault();ctxMenu(e.clientX,e.clientY,[...EXPORT_ITEMS(row.dataset.uid),"-",["tdel",row.dataset.uid,"Delete test"]]);return}
 if(pr){
  e.preventDefault();const u=pr.dataset.pid;
  ctxMenu(e.clientX,e.clientY,[["pcview",u,"View"],["pcfrom",u,"New version from it"],["pcret",u,"Retire"]]);
 }
});
{const _a=act;act=function(a,d,el,ev){
 if(a==="pcfrom"){d=Object.assign({},d,{uid:d.id,win:1});return psAct("psfrom",d,ev)}
 if(a==="pcview"||a==="pcret"){d=Object.assign({},d,{uid:d.id});return psAct(a,d,ev)}
 return _a(a,d,el,ev);
}}
/* in-place rename of a passage title: Enter or leaving the field saves, Esc cancels */
function renEnd(save,inp){
 const uid=S.ren;if(!uid)return;
 S.ren=null;
 const p=X.passages[uid],v=(inp?inp.value:S.renv||"").trim();S.renv=null;
 if(save&&p&&v&&v!==passTitle(p))post("/api/passage/rename",{uid,title:v});else render();
}
document.addEventListener("focusout",e=>{
 if(!(B&&S.ren&&e.target.dataset&&e.target.dataset.ren))return;
 const v=e.target.value;
 /* a redraw of the list takes the field away and puts it back: only a real leave saves */
 setTimeout(()=>{const a=document.activeElement;if(S.ren&&!(a&&a.dataset&&a.dataset.ren)){S.renv=v;renEnd(true,null)}},0);
});
document.addEventListener("keydown",e=>{
 if(!B)return;
 if(S.ren&&e.target.dataset&&e.target.dataset.ren){
  if(e.key==="Enter"){e.preventDefault();renEnd(true,e.target);return}
  if(e.key==="Escape"){e.preventDefault();e.stopPropagation();renEnd(false,e.target);return}
 }
 const inField=e.target.closest&&e.target.closest("input,textarea");
 if(e.key==="Escape"){
  if(NC){ncClose();return}
  if(document.querySelector(".dcm")){cmClose();return}
  if($("ctxm")){ctxClose();return}
  if(S.pv){pvClose();return}
  if(S.tx&&S.tx.ret&&!S.dl&&!S.stop&&!S.pb){txBack();return}
  if(S.m||S.dl||S.tx||S.stop||S.pb){mdlClose();return}
  if(S.ps&&!inField){psBack();return}
  if(S.dd){S.dd=false;render()}
  return;
 }
 /* columns page by the arrows and by A / D (physical keys, so any keyboard layout works) */
 const pgd=e.key==="ArrowRight"||e.code==="KeyD"?1:e.key==="ArrowLeft"||e.code==="KeyA"?-1:0;
 if(pgd&&S.test!=null&&!S.ps&&!S.m&&!S.tx&&!S.dl&&!S.stop&&!S.pb&&!inField&&!e.altKey&&!e.ctrlKey&&!e.metaKey&&LAY.nd>LAY.vis){e.preventDefault();pageCols(pgd);return}
 if(S.test==null||S.ps||S.tmode!=="s"||S.m||S.tx||S.dl||S.stop||S.pb||inField||RO())return;
 /* sentences step by W / S (the physical key, so a Cyrillic layout works too) and by Up / Down */
 if(e.altKey||e.ctrlKey||e.metaKey)return;
 const sd=e.key==="ArrowDown"||e.code==="KeyS"?1:e.key==="ArrowUp"||e.code==="KeyW"?-1:0;
 if(sd){e.preventDefault();stepS(sd)}
});
function syncMfoot(on){const b=document.querySelector("#mdl .mfoot .mpl");if(!b)return;b.classList.toggle("off",!on)}
document.addEventListener("input",e=>{
 const t=e.target;if(!B||!t.dataset)return;
 if(t.dataset.f&&S.m){
  const f=S.m,k=t.dataset.k,v=t.value;
  const A=f.arms[f.cur];
  if(t.dataset.f==="set")A.set[k]=v;else if(t.dataset.f==="lim")A.lim[k]=v;else if(t.dataset.f==="cm")A.cm=v;else f[t.dataset.f]=v;
  if(t.dataset.f==="ptext")ptFit(t);
  if(t.dataset.f==="set"||t.dataset.f==="lim")render();else draftSync();
  return;
 }
 if(t.dataset.rk&&S.m){const st=+t.step||0.05,v=Math.max(+t.min,Math.round(+t.value/st)*st);S.m.arms[S.m.cur].set[t.dataset.rk]=String(Math.round(v*100)/100);render();return}
 if(t.dataset.tx&&S.tx){const T=S.tx;T[t.dataset.tx]=t.value;const ok=T.name.trim()&&T.source.trim()&&T.reference.trim();const b=document.querySelector("#mdl .mfoot .mpl");if(b){b.classList.toggle("off",!ok);b.dataset.act=ok?"txadd":"nop"}return}
 if(t.dataset.ren&&S.ren){S.renv=t.value;return}
 if(t.dataset.txl&&S.tx){S.tx[t.dataset.txl+"_links"][+t.dataset.i]=t.value;return}
 if(t.dataset.dr&&S.dl){S.dl.reason=t.value;return}
 if(t.dataset.pn&&S.ps){S.ps.title=t.value;S.ps.auto=t.value.trim()===""}
});
document.addEventListener("change",e=>{
 const t=e.target;if(!B||!t.dataset||!t.dataset.cm)return;
 saveComment(t.dataset.cm,t.dataset.a,t.value,t.dataset.q);
});
/* the floating comment card: one at a time; closing saves what was typed; a click outside it closes it */
function cmClose(quiet){
 const x=document.querySelector(".dcm textarea");
 if(x&&x.dataset.cm)saveComment(x.dataset.cm,x.dataset.a,x.value,x.dataset.q);
 const was=!!x||S.scm||Object.keys(S.pc).length;
 S.pc={};S.scm=false;
 if(was&&!quiet)render();
}
document.addEventListener("mousedown",e=>{if(B&&document.querySelector(".dcm")&&!e.target.closest(".dcm,.cmt"))cmClose()},true);
/* a text area that loses focus saves its comment too (change fires then, but not on every browser path) */
document.addEventListener("focusout",e=>{
 const t=e.target;if(!B||!t.dataset||!t.dataset.cm)return;
 saveComment(t.dataset.cm,t.dataset.a,t.value,t.dataset.q);
});

(async function init(){
 try{const c=localStorage.getItem("evalhub.cols");if(/^(auto|[2-6])$/.test(c))S.col=c;S.refc=localStorage.getItem("evalhub.refc")==="1";S.rsync=localStorage.getItem("evalhub.rsync")==="1"}catch(e){}
 qInit();
 await getBundle();
 draftLoad();
 livePoll();pingLoop();
})();
/* the tile a pair scale compares with lights the reply it stands for (the reference on the left, or a column), and
   so do its digits. It is set again after every render, so a click keeps the light on the reply it points to now */
function pblSel(K,g,to){
 if(to==="ref"){
  if(S.src||!LAY||!LAY.open)return null;
  return `.prow[data-k="${K}"] .cc.pl`+(g?` .sn[data-g="${g}"]`:"");
 }
 return `.prow[data-k="${K}"] .cc.pc[data-ci="${to}"]`+(g?` .sn[data-g="${g}"]`:"");
}
function pblSync(sel,rebuilt){litSync(LIT.pbl,sel,rebuilt)}
/* the hovered value, said by the compared reply's head: Better, Worse or Same (owner, E15) */
function cvlOf(to,w){
 if(to==="ref")return !LAY||!LAY.open||S.src?null:{sel:".cgh.cr .cvl",w};
 return {sel:`.cgh.dc[data-ci="${to}"] .cvl`,w};
}
const CVL={sel:null,w:""};
function cvlSync(x,rebuilt){
 const sel=x?x.sel:null,w=x?x.w:"";
 if(rebuilt&&CVL.sel)document.querySelectorAll(CVL.sel).forEach(o=>{o.textContent=CVL.w;if(!o.classList.contains("on")){o.style.transition="none";o.classList.add("on");void o.offsetWidth;o.style.transition=""}});
 if(sel===CVL.sel&&w===CVL.w)return;
 document.querySelectorAll(".cvl.on").forEach(n=>{if(!sel||!n.matches(sel))n.classList.remove("on")});
 if(sel)document.querySelectorAll(sel).forEach(n=>{n.textContent=w;void getComputedStyle(n).opacity;n.classList.add("on")});
 CVL.sel=sel;CVL.w=w;
}
/* a light (a class with a background transition) fades in and out, also across a render: the render rebuilds
   the nodes, so the node lit before gets the class back without a transition, and only a real change fades */
const LIT={pbl:{cls:"pbl",sel:null}};
function litSync(L,sel,rebuilt){
 if(rebuilt&&L.sel)document.querySelectorAll(L.sel).forEach(o=>{if(!o.classList.contains(L.cls)){o.style.transition="none";o.classList.add(L.cls);void o.offsetWidth;o.style.transition=""}});
 if(sel===L.sel)return;
 document.querySelectorAll("."+L.cls).forEach(n=>n.classList.remove(L.cls));
 const ns=sel?[...document.querySelectorAll(sel)]:[];
 ns.forEach(n=>{void getComputedStyle(n).backgroundColor;n.classList.add(L.cls)});
 L.sel=ns.length?sel:null;
}
/* The hover chain of the rating block. A like, a dislike, a digit or a dot entered from outside the block: the
   element brightens at once (CSS), the compared column lights at 120 ms, its label shows at 420 ms, the tooltip
   at 900 ms (shell.js asks phFirst). Leaving waits 80 ms (so a short step over a gap keeps everything), then the
   light, the label and the card fade out together. Inside the block, after the chain ran, another value of the
   same column only changes the label text; another column lights at once and shows its label 300 ms later.
   A dot of a column that is off screen shows a card with that column's reply instead of a light. */
const PH={in:false,chain:false,lab:false,lw:false,d:null,t0:0,tl:0,tc:0,th:0,tw:0};
const PHB=".psc";
function phText(c){
 const t=X.tests[S.test];if(!t||!c.row)return "";
 const col=colsOf(t)[c.to],pi=parseInt(c.row.dataset.k),ri=+c.row.dataset.r,it=col&&col.items[pi];
 if(!it||!it.req)return "";
 const rw=readRows(t,it,null)[ri];if(!rw)return "";
 if(c.g){const u=rw.units.find(x=>x.id===c.g);if(u)return u.out.join(" ")}
 return rw.whole?rw.right:rw.units.map(u=>u.out.join(" ")).join(" ");
}
function phOf(t){
 if(!t||!t.closest)return null;
 const pd=t.closest(".pdt"),dg=!pd&&t.closest(".pd");
 let to,w,K,g;
 if(pd){
  if(pd.classList.contains("own")||pd.classList.contains("na"))return null;
  to=pd.dataset.to;w=pd.dataset.w;K=pd.dataset.k;g=pd.dataset.g;
 }else if(dg){
  const sc=dg.closest(".psc"),v=+dg.dataset.v;
  to=sc.dataset.bt;w=cmpWord(v);K=sc.dataset.k;g=sc.dataset.g;
 }else return null;
 const key="d|"+K+"|"+to+"|"+g;
 if(to==="ref"){
  const psel=pblSel(K,g,"ref");
  return psel?{key,psel,cvl:w?cvlOf("ref",w):null,card:null}:null;
 }
 to=+to;
 if(LAY&&to>=S.cpos&&to<S.cpos+LAY.vis)return {key,psel:pblSel(K,g,to),cvl:w?cvlOf(to,w):null,card:null};
 /* the compared column is off screen: the card of that column, the same card a tile of it shows, so the pointer
    can go from the tile to the digits and the card stays (owner 2026-12-11) */
 const blk=(pd||dg);
 return {key,psel:null,cvl:null,card:{key,to,w,g,cell:blk.closest(".cc.pc"),row:blk.closest(".prow")}};
}
const phCol=d=>d.card?d.key:(d.psel||d.key);
function phTick(){
 if(!PH.in||PH.th)return;
 const e=performance.now()-PH.t0;
 if(!PH.chain&&e>=120)PH.chain=true;
 if(PH.chain&&!PH.lab&&e>=420)PH.lab=true;
 phApply();
}
function phApply(rebuilt){
 const d=PH.d,c=PH.chain&&d;
 litSync(LIT.pbl,c&&d.psel?d.psel:null,rebuilt);
 cvlSync(c&&PH.lab&&!PH.lw&&d.cvl?d.cvl:null,rebuilt);
 phCard(c&&d.card?d.card:null,PH.lab,rebuilt);
}
function phEnter(d){
 PH.in=true;PH.chain=!!d.instant;PH.lab=false;PH.lw=false;PH.d=d;PH.t0=performance.now();
 clearTimeout(PH.tl);clearTimeout(PH.tc);clearTimeout(PH.th);PH.th=0;
 PH.tl=setTimeout(phTick,120);PH.tc=setTimeout(phTick,420);
 phApply();
}
function phGo(d){
 const old=PH.d;PH.d=d;
 if(!PH.chain){phTick();return}
 if(PH.lab&&old&&phCol(old)!==phCol(d)){PH.lw=true;clearTimeout(PH.tw);PH.tw=setTimeout(()=>{PH.lw=false;phApply()},300)}
 phApply();
}
function phLeave(){if(PH.in&&!PH.th)PH.th=setTimeout(phHide,80)}
function phHide(){
 clearTimeout(PH.tl);clearTimeout(PH.tc);clearTimeout(PH.tw);
 PH.in=false;PH.chain=false;PH.lab=false;PH.lw=false;PH.d=null;PH.th=0;
 phApply();
}
/* the tooltip engine: the first element met on entering the block waits for the full delay */
function phFirst(){return !PH.in||(!PH.chain&&!PH.th)}
/* the card of an off-screen column */
const CARD={el:null,key:null,shown:false};
function phCardEl(){
 if(!CARD.el){const e=document.createElement("div");e.id="hvc";e.innerHTML='<div class="hvi"></div>';document.body.appendChild(e);CARD.el=e}
 return CARD.el;
}
function phCardHTML(c){return `<div class="hvh"><b>Column ${c.to+1}</b><span class="hvl">${esc(c.w)}</span></div><p>${esc(phText(c))}</p>`}
function phPlace(c){
 const el=CARD.el;if(!el||!c.cell||!c.cell.isConnected)return;
 const r=c.cell.getBoundingClientRect(),w=Math.round(r.width),vw=innerWidth,vh=innerHeight;
 /* the card stands on the side where its column is, over the area of the column next to the hovered one, and slides in from there */
 const hs=c.to<S.cpos?"l":"r",cw=Math.min(w,vw-16);
 el.style.width=cw+"px";
 const h=el.offsetHeight;
 el.style.left=Math.max(8,Math.min(vw-8-cw,hs==="r"?r.right:r.left-cw))+"px";
 /* the card's text stands level with the text of the cell: its header goes above that line */
 const pt=c.cell.querySelector(".pt"),ty=pt?pt.getBoundingClientRect().top:r.top,cp=el.querySelector(".hvi p"),py=cp?cp.offsetTop:0;
 el.style.top=Math.max(8,Math.min(ty-py,vh-8-h))+"px";
 el.style.setProperty("--hx",(hs==="r"?56:-56)+"px");
}
function phCard(c,lab,rebuilt){
 if(!c){
  if(CARD.shown){CARD.shown=false;CARD.key=null;CARD.el.classList.remove("on")}
  return;
 }
 const el=phCardEl(),inn=el.querySelector(".hvi");
 if(!CARD.shown){
  inn.innerHTML=phCardHTML(c);CARD.key=c.key;
  phPlace(c);
  el.classList.remove("on");void el.offsetWidth;
  CARD.shown=true;el.classList.add("on");
 }else if(CARD.key!==c.key){
  const old=inn.cloneNode(true);old.classList.add("hvo2");el.appendChild(old);
  old.animate([{opacity:1},{opacity:0}],{duration:150,easing:"linear"}).onfinish=()=>old.remove();
  inn.innerHTML=phCardHTML(c);CARD.key=c.key;
  phPlace(c);
  inn.animate([{opacity:0},{opacity:1}],{duration:150,easing:"linear"});
 }else phPlace(c);
 const l=el.querySelector(".hvi .hvl");if(l){if(c.w)l.textContent=c.w;l.classList.toggle("on",!!lab&&!!c.w)}
}
addEventListener("scroll",()=>{if(CARD.shown&&PH.d&&PH.d.card)phPlace(PH.d.card)},true);
document.addEventListener("mouseover",e=>{
 const t=e.target.closest?e.target:null;
 const blk=t&&t.closest(PHB),d=phOf(t);
 if(blk&&PH.th){clearTimeout(PH.th);PH.th=0}
 if(d){if(PH.in)phGo(d);else phEnter(d)}
 else if(!blk)phLeave();
 else phTick();
},{passive:true});
document.documentElement.addEventListener("mouseleave",phLeave);
function pairHoverReapply(){
 const h=document.querySelectorAll(":hover"),t=h[h.length-1];
 if(PH.in){
  const blk=t&&t.closest&&t.closest(PHB),d=phOf(t);
  if(blk){clearTimeout(PH.th);PH.th=0;if(d||t.closest(".pd,.pdt"))PH.d=d}
  else if(!PH.th)PH.th=setTimeout(phHide,80);
  phApply(true);
 }
}
/* a digit or a dot that changes state in a render fades from its old look: the old classes go back on without a
   transition, then the new ones come on with it */
const PRV={};
function pairAnim(){
 const cur={};
 document.querySelectorAll(".psc[data-pk]").forEach(p=>{
  const k=p.dataset.pk,v=p.dataset.v,dts=[...p.querySelectorAll(".pdt")],ds=dts.map(x=>x.dataset.s);
  cur[k]={v,ds};
  const o=PRV[k];if(!o)return;
  const dif=dts.filter((x,i)=>o.ds[i]!==undefined&&o.ds[i]!==x.dataset.s);
  if(o.v===v&&!dif.length)return;
  p.classList.add("nt");
  p.querySelectorAll(".pd").forEach(d=>d.classList.toggle("on",d.dataset.v===o.v));
  dif.forEach(x=>{x.className=o.ds[dts.indexOf(x)]});
  void p.offsetWidth;
  p.classList.remove("nt");
  p.querySelectorAll(".pd").forEach(d=>d.classList.toggle("on",d.dataset.v===v));
  dif.forEach(x=>{x.className=x.dataset.s});
 });
 Object.keys(PRV).forEach(k=>delete PRV[k]);Object.assign(PRV,cur);
}
/* Sentence mode of the reading: the pointer lights the nearest sentence of the cell under it. Lines of one
   sentence have gaps between them; with :hover the light dropped in every gap and came back on the next line. */
const RH={el:null,x:-1,y:-1,near:12,keep:22};
function rhFind(x,y){
 const at=document.elementFromPoint(x,y);
 if(!at||!at.closest||at.closest(".pr1,.dcm,textarea"))return null;
 const cell=at.closest(".cgx .cc");if(!cell)return null;
 let best=null,bd=1e9;
 cell.querySelectorAll(".pt .sn").forEach(sp=>{const d=hvDist(x,y,sp);if(d<bd){bd=d;best=sp}});
 if(!best)return null;
 if(bd<=RH.near||(bd<=RH.keep&&RH.el&&RH.el.isConnected&&RH.el===best))return best;
 return null;
}
function rhSet(el){
 if(el===RH.el&&(!el||el.classList.contains("rh")))return;
 if(RH.el)RH.el.classList.remove("rh");
 RH.el=el;if(el)el.classList.add("rh");
 const c=el&&el.closest(".cc");document.querySelectorAll(".cgx .cc.rhc").forEach(n=>{if(n!==c)n.classList.remove("rhc")});if(c)c.classList.add("rhc");
}
function rhMove(x,y){RH.x=x;RH.y=y;rhSet(document.querySelector(".cgx")?rhFind(x,y):null)}
document.addEventListener("mousemove",e=>rhMove(e.clientX,e.clientY),{passive:true});
document.documentElement.addEventListener("mouseleave",()=>rhSet(null));
document.addEventListener("scroll",()=>{if(RH.x>=0)rhMove(RH.x,RH.y)},true);
function rhReapply(){RH.el=null;document.querySelectorAll(".cgx .rhc").forEach(n=>n.classList.remove("rhc"));if(RH.x>=0)rhMove(RH.x,RH.y)}
/* a click in a gap between the lines goes to the sentence that is lit */
document.addEventListener("click",e=>{
 if(!e.target.closest||e.target.closest("[data-act],.pr1,.dcm,textarea"))return;
 if(RH.el&&RH.el.isConnected&&e.target.closest(".cgx .cc")===RH.el.closest(".cc"))RH.el.click();
});
