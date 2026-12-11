"use strict";
/* E0: clicks, keys, inputs, and the start of the page. Every write goes through post(). */
function resetReader(){S.tmode="p";S.cmp="ref";S.src=false;S.si=-1;S.dd=false;S.cpos=0;S.rp={};S.sw={};S.pc={};S.scm=false;S.pick=null}
function openTest(uid){thide();ncClose(true);S.ps=null;S.test=uid;resetReader();render()}
function rctx(q){
 const t=X.tests[S.test];if(!t)return null;
 const R=t._.items.find(i=>i.req&&i.req.uid===q);if(!R)return null;
 const c=flatUnits(t);
 return {t,R,flat:c.flat,vs:c.vs};
}
function sendMark(c,unit,anchor,value,comment){
 return post("/api/mark",{test:c.t.uid,request:c.R.req.uid,unit,anchor,value,vs:c.vs,comment:comment||""});
}
/* Better / Worse again takes the rating back; a comment keeps the mark alive as a comment */
function rate(unit,anchor,val,q){
 const c=rctx(q);if(!c||RO())return;
 const m=markOf(c.t,c.R.req,c.vs,unit,anchor),cm=m?m.comment||"":"";
 if(m&&m.value===val)sendMark(c,unit,anchor,cm?"none":"clear",cm);
 else sendMark(c,unit,anchor,val,cm);
}
function saveComment(unit,anchor,text,q){
 const c=rctx(q);if(!c||RO()||!anchor)return;
 const m=markOf(c.t,c.R.req,c.vs,unit,anchor),val=m?m.value:"none";
 if(!text.trim()&&val==="none"){if(m)sendMark(c,unit,anchor,"clear","");return}
 if(m&&(m.comment||"")===text)return;
 sendMark(c,unit,anchor,val,text);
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
/* Shift + wheel, or a sideways swipe, pages the columns; the wheel over the repeat numbers of a column switches its repeat */
let WHT=0,WRT=0;
document.addEventListener("wheel",e=>{
 if(!B||S.test==null||S.ps||S.m||S.tx||S.dl)return;
 const dt=e.target.closest&&e.target.closest(".rdots");
 if(dt){
  e.preventDefault();const now=performance.now();if(now-WRT<110)return;WRT=now;
  const t=X.tests[S.test],a=+dt.dataset.a,cur=(S.rp&&S.rp[a])||1,n=Math.max(1,Math.min(t.repeats,cur+(e.deltaY>0?1:-1)));
  if(n!==cur){setRep(a,n);render()}return;
 }
 if(!e.target.closest||!e.target.closest("#msc")||LAY.nd<=LAY.vis)return;
 const dx=Math.abs(e.deltaX)>Math.abs(e.deltaY)?e.deltaX:e.shiftKey?(e.deltaY||e.deltaX):0;
 if(!dx)return;
 e.preventDefault();const now=performance.now();if(now-WHT<320)return;WHT=now;
 pageCols(dx>0?1:-1);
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
function afterRender(){
 pulseRun();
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
   if(p.all){const o={};B.tests.forEach(t=>{o[t.uid]=true});delete o[u];S.e0pk=o}else if(p[u])delete p[u],S.e0pk=p;else S.e0pk=Object.assign({},p,{[u]:true});
   render();return true}
  case "e0all":thide();S.e0pk={all:true};render();return true;
  case "e0hide":thide();S.e0pk={};render();return true;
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
  case "srate":{if(S.si<0)return true;const t=X.tests[S.test],u=t&&flatUnits(t).flat[S.si];if(!u)return true;rate("s",u.id,d.v,d.q);return true}
  case "scm":{if(S.si<0)return true;const o=S.scm!==d.q;cmClose(true);if(o)S.scm=d.q;render();const x=document.querySelector(".dcm textarea");if(x)x.focus();return true}
  case "prate":rate("p",d.a,d.v,d.q);return true;
  case "pbase":{
   const t=X.tests[S.test];if(!t)return true;
   const cols=colsOf(t),ci=+d.ci,nx=pbNext(cols.length,ci,baseCol(t,cols,ci),!!(S.pick&&S.pick.ci===ci));
   if(nx==="pick")S.pick={ci};else{S.pick=null;if(nx!=null)S.pbase=Object.assign({},S.pbase,{[t.uid+":"+cols[ci].arm]:cols[nx].arm})}
   render();if(nx==="pick")pickFlash(ci);return true}
  case "pdot":{
   const t=X.tests[S.test];if(!t)return true;
   const cols=colsOf(t),ci=+d.ci,to=+d.to;if(!cols[ci]||!cols[to]||ci===to)return true;
   S.pick=null;S.pbase=Object.assign({},S.pbase,{[t.uid+":"+cols[ci].arm]:cols[to].arm});
   render();return true}
  case "ppick":{
   const t=X.tests[S.test],pk=S.pick;S.pick=null;if(!t||!pk){render();return true}
   const cols=colsOf(t),from=cols[pk.ci],to=cols[+d.ci];
   if(from&&to)S.pbase=Object.assign({},S.pbase,{[t.uid+":"+from.arm]:to.arm});
   render();return true}
  case "pset":{
   const t=X.tests[S.test];if(!t||RO())return true;
   const v=+d.v,now=pairOf(t,d.q,d.b,d.u,d.a);
   post("/api/pair",{test:t.uid,a:d.q,b:d.b,unit:d.u,anchor:d.a,score:now===v?"clear":v,blind:!pk0(t.uid)});return true}
  case "pcom":{const o=!S.pc[d.k];cmClose(true);if(o)S.pc={[d.k]:true};render();const x=document.querySelector(".dcm textarea");if(x)x.focus();return true}
  case "note":thide();ncOpen(S.test,d.nk,el);return true;
  case "rerun":post("/api/test/rerun_cut",d.n?{uid:d.uid,max_tokens:+d.n}:{uid:d.uid}).then(j=>{if(j)toast("Queued again")});return true;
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
 }
 /* the New test window */
 const f=S.m;if(!f)return false;
 if(a!=="mdd"&&a!=="mmodel"&&a!=="mmadd")f.dd=false;if(a!=="mcopy"&&a!=="mcp")f.cp=false;
 switch(a){
  case "mdd":f.dd=f.dd==="set"?false:"set";f.cp=false;render();return true;
  case "mmadd":f.dd=f.dd==="add"?false:"add";f.cp=false;render();return true;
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
   const fresh=!f.ptext.trim(),bd=el.closest(".pbd"),st=bd?bd.scrollTop:0,col=getComputedStyle(el).color;
   let at=-1;
   if(fresh&&ev&&document.caretRangeFromPoint){
    const r=document.caretRangeFromPoint(ev.clientX,ev.clientY);
    if(r&&el.contains(r.startContainer)){const w=document.createRange();w.setStart(el,0);w.setEnd(r.startContainer,r.startOffset);at=w.toString().length}
   }
   if(fresh){f.ptext=P.text;f.ph=el.offsetHeight}
   f.edit=true;render();
   const x=document.querySelector('textarea[data-f="ptext"]');if(!x)return true;
   x.getAnimations().forEach(a=>a.cancel());
   ptFit(x);if(bd)bd.scrollTop=st;
   if(fresh)x.animate([{color:col},{color:getComputedStyle(x).color}],{duration:360,easing:MEASE});
   const k=at>=0?Math.min(at,x.value.length):x.value.length;
   x.setSelectionRange(k,k);x.focus({preventScroll:true});if(bd)bd.scrollTop=st;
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
/* a click outside a menu closes it */
document.addEventListener("click",e=>{
 if(!B||!e.target.closest)return;
 if(S.dd&&!e.target.closest(".cmpb")){S.dd=false;render()}
 if(S.pick&&!e.target.closest(".pba,.pkt,.pdt")){S.pick=null;render()}
 if(S.m&&S.m.dd&&!e.target.closest(".mdm,.mchp")){S.m.dd=false;render()}
 if(S.m&&S.m.cp&&!e.target.closest(".cpm,[data-act=mcopy]")){S.m.cp=false;render()}
 if(S.ps&&S.ps.tdd&&!e.target.closest(".cmpb")){S.ps.tdd=false;render()}
});
document.addEventListener("contextmenu",e=>{
 if(!B||RO()||!e.target.closest)return;
 const row=e.target.closest("#L .xr[data-uid]"),pr=e.target.closest("#mdl .mrow[data-pid]");
 if(row){e.preventDefault();ctxMenu(e.clientX,e.clientY,[["tdel",row.dataset.uid,"Delete test"]]);return}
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
document.addEventListener("keydown",e=>{
 if(!B)return;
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
  if(S.pick){S.pick=null;render()}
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
 if(t.dataset.rk&&S.m){S.m.arms[S.m.cur].set[t.dataset.rk]=String(Math.round(+t.value*100)/100);render();return}
 if(t.dataset.tx&&S.tx){const T=S.tx;T[t.dataset.tx]=t.value;const ok=T.name.trim()&&T.source.trim()&&T.reference.trim();const b=document.querySelector("#mdl .mfoot .mpl");if(b){b.classList.toggle("off",!ok);b.dataset.act=ok?"txadd":"nop"}return}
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
 try{const c=localStorage.getItem("evalhub.cols");if(/^(auto|[234])$/.test(c))S.col=c;S.refc=localStorage.getItem("evalhub.refc")==="1";S.rsync=localStorage.getItem("evalhub.rsync")==="1"}catch(e){}
 qInit();
 await getBundle();
 draftLoad();
 livePoll();pingLoop();
})();
/* the arrow of a pair scale lights the reply it compares with (not the circle: it asks for a choice), and so do
   its digits; a like / dislike lights the reference (or the compared test) on the left. It is set again after
   every render, so a click keeps the light on the reply it points to now */
function pblSel(t){
 if(!t||!t.closest)return null;
 let x=t.closest(".pba");if(!x){const d=t.closest(".pd");x=d?d.closest(".psc").querySelector(".pba"):null}
 if(x){if(x.classList.contains("pk"))return null;let q=`.prow[data-k="${x.dataset.k}"] .cc.pc[data-ci="${x.dataset.bci}"]`;if(x.dataset.g)q+=` .sn[data-g="${x.dataset.g}"]`;return q}
 const r=t.closest(".rt");if(!r||S.src)return null;
 const p=r.closest(".prow");if(!p)return null;
 let q=`.prow[data-k="${p.dataset.k}"] .cc.pl`;if(r.dataset.g)q+=` .sn[data-g="${r.dataset.g}"]`;return q;
}
function pblSync(sel,rebuilt){litSync(LIT.pbl,sel,rebuilt)}
/* the hovered value, said by the column it compares with, in its head: Better, Worse or Same (owner, E15) */
function cvlOf(t){
 if(!t||!t.closest)return null;
 const d=t.closest(".pd");
 if(d){const a=d.closest(".psc").querySelector(".pba"),v=+d.dataset.v;return {sel:`.cgh.dc[data-ci="${a.dataset.bci}"] .cvl`,w:v>0?"Worse":v<0?"Better":"Same"}}
 const r=t.closest(".rt");
 if(r&&!S.src)return {sel:".cgh.cr .cvl",w:r.dataset.v==="better"?"Worse":"Better"};
 return null;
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
const LIT={pbl:{cls:"pbl",sel:null},pkh:{cls:"pkh",sel:null}};
function litSync(L,sel,rebuilt){
 if(rebuilt&&L.sel)document.querySelectorAll(L.sel).forEach(o=>{if(!o.classList.contains(L.cls)){o.style.transition="none";o.classList.add(L.cls);void o.offsetWidth;o.style.transition=""}});
 if(sel===L.sel)return;
 document.querySelectorAll("."+L.cls).forEach(n=>n.classList.remove(L.cls));
 const ns=sel?[...document.querySelectorAll(sel)]:[];
 ns.forEach(n=>{void getComputedStyle(n).backgroundColor;n.classList.add(L.cls)});
 L.sel=ns.length?sel:null;
}
/* while picking, the column under the pointer lights as a whole */
function pkhSync(c,rebuilt){litSync(LIT.pkh,c?`.cc.pc.pkt[data-ci="${c.dataset.ci}"]`:null,rebuilt)}
/* The hover chain of the rating block. A like, a dislike, a digit or a dot entered from outside the block: the
   element brightens at once (CSS), the compared column lights at 120 ms, its label shows at 420 ms, the tooltip
   at 900 ms (shell.js asks phFirst). Leaving waits 80 ms (so a short step over a gap keeps everything), then the
   light, the label and the card fade out together. Inside the block, after the chain ran, another value of the
   same column only changes the label text; another column lights at once and shows its label 300 ms later.
   A dot of a column that is off screen shows a card with that column's reply instead of a light. */
const PH={in:false,chain:false,lab:false,lw:false,d:null,t0:0,tl:0,tc:0,th:0,tw:0};
const PHB=".prb,.psc";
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
 const pd=t.closest(".pdt");
 if(pd){
  if(pd.classList.contains("own")||pd.classList.contains("na"))return null;
  const to=+pd.dataset.to,w=pd.dataset.w,K=pd.dataset.k,g=pd.dataset.g,key="d|"+K+"|"+to+"|"+g;
  if(LAY&&to>=S.cpos&&to<S.cpos+LAY.vis){
   const q=`.prow[data-k="${K}"] .cc.pc[data-ci="${to}"]`+(g?` .sn[data-g="${g}"]`:"");
   return {key,psel:q,cvl:w?{sel:`.cgh.dc[data-ci="${to}"] .cvl`,w}:null,card:null};
  }
  return {key,psel:null,cvl:null,card:{key,to,w,g,cell:pd.closest(".cc.pc"),row:pd.closest(".prow")}};
 }
 const pa=t.closest(".pba"),dg=t.closest(".pd"),rt=t.closest(".rt");
 if(!pa&&!dg&&!rt)return null;
 const psel=pblSel(t),cvl=pa?null:cvlOf(t);
 /* a digit or the arrow of a column compared with one that is off screen: the card of that column, the same card a
    tile of it shows, so the pointer can go from the tile to the digits and the card stays (owner 2026-12-11) */
 const ba=(pa||dg)&&(pa||dg.closest(".psc").querySelector(".pba"));
 if(ba&&!ba.classList.contains("pk")&&LAY){
  const to=+ba.dataset.bci,K=ba.dataset.k,g=ba.dataset.g||"";
  if(to<S.cpos||to>=S.cpos+LAY.vis){const key="d|"+K+"|"+to+"|"+g;return {key,psel:null,cvl:null,instant:!!pa,card:{key,to,w:cvl?cvl.w:"",g,cell:ba.closest(".cc.pc"),row:ba.closest(".prow")}}}
 }
 if(!psel&&!cvl)return null;
 return {key:(psel||"")+"|"+(cvl?cvl.sel:""),psel,cvl,card:null,instant:!!pa};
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
 const r=c.cell.getBoundingClientRect(),w=(LAY&&LAY.cw)||r.width,vw=innerWidth,vh=innerHeight;
 const rr=vw-8-(r.right+8),lr=r.left-8-8;
 /* the card stands on the side where its column is hidden and slides in from there */
 const hs=c.to<S.cpos?"l":"r",os=hs==="r"?"l":"r",room={r:rr,l:lr};
 let side=hs,cw=w;
 if(room[hs]>=w)side=hs;else if(room[os]>=w)side=os;else{side=room[hs]>=room[os]?hs:os;cw=Math.max(160,Math.min(w,room[side]))}
 el.style.width=cw+"px";
 const h=el.offsetHeight;
 el.style.left=(side==="r"?r.right+8:r.left-8-cw)+"px";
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
 pkhSync(t&&t.closest(".cc.pc.pkt"));
 const blk=t&&t.closest(PHB),d=phOf(t);
 if(blk&&PH.th){clearTimeout(PH.th);PH.th=0}
 if(d){if(PH.in)phGo(d);else phEnter(d)}
 else if(!blk)phLeave();
 else phTick();
},{passive:true});
document.documentElement.addEventListener("mouseleave",phLeave);
function pairHoverReapply(){
 const h=document.querySelectorAll(":hover"),t=h[h.length-1];
 pkhSync(t&&t.closest(".cc.pc.pkt"),true);
 if(PH.in){
  const blk=t&&t.closest&&t.closest(PHB),d=phOf(t);
  if(blk){clearTimeout(PH.th);PH.th=0;if(d||t.closest(".pba,.pd,.rt,.pdt"))PH.d=d}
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
/* entering the circle with three or more columns on screen: the columns it can pick flash one after another */
function pickFlash(ci){
 if(!LAY||LAY.vis<3)return;
 const order=[];for(let k=S.cpos;k<S.cpos+LAY.vis;k++)if(k!==ci)order.push(k);
 /* a wave, not a blink: each column rises slowly and fades slower; the next one starts rising while the one
    before is still near its top */
 order.forEach((k,i)=>setTimeout(()=>{
  if(!S.pick||S.pick.ci!==ci)return;
  document.querySelectorAll(`.cc.pc.pkt[data-ci="${k}"]`).forEach(n=>n.animate(
   [{backgroundColor:"rgba(255,255,255,0)",easing:"cubic-bezier(.45,0,.55,1)"},
    {backgroundColor:"rgba(255,255,255,.075)",offset:.38,easing:"cubic-bezier(.45,0,.55,1)"},
    {backgroundColor:"rgba(255,255,255,0)"}],
   {duration:1500,easing:"linear"}));
 },120+i*430));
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
