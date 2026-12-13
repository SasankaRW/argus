const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)],P=$("#P"),sh=$("#sh"),calm=matchMedia("(prefers-reduced-motion:reduce)").matches;
const E="cubic-bezier(.05,.7,.1,1)",S="cubic-bezier(.34,1.56,.64,1)",NS="http://www.w3.org/2000/svg";
// shape: lobes given as [count, depth] pairs, so one outline melts into another
const shape=(R,L,rot)=>{let d="";for(let i=0;i<120;i++){const a=i/120*6.28319;let r=R;for(const [n,k] of L)r+=R*k*Math.cos(n*a);d+=(i?"L":"M")+(r*Math.cos(a+rot)).toFixed(1)+" "+(r*Math.sin(a+rot)).toFixed(1)}return d+"Z"};
for(const [id,cy] of [["#f1",126],["#f2",173]])for(let i=0;i<5;i++){const p=document.createElementNS(NS,"path");p.setAttribute("d","M0 -4Q9 -9 5 -18Q-5 -19 -4 -8Z");p.dataset.a=i*72;$(id).append(p);$(id).dataset.y=cy}
const N=window.ArgusCard;  // the app; missing in a browser
let run=0,s="ask",t0=0,fan=0,fv=0,fT=0,w=0,wT=0,A=[.06,0,0],AT=[.06,0,0],rot=0,rv=.12,rT=.12,last=0;
const set=v=>{s=v;P.dataset.s=v};
function draw(t){const L=[[12,A[0]],[8,A[1]],[6,A[2]]],pul=s==="wake"?1+.035*Math.sin(t/210):1;
 $("#big").setAttribute("d",shape(104*pul,L,rot));$("#big").setAttribute("transform","translate(170 122)");$("#bs").setAttribute("d",shape(35,L,-rot*2));$("#ts").setAttribute("d",shape(35,L,rot*3));
 for(const f of ["#f1","#f2"]){const g=$(f);g.setAttribute("transform",`translate(279 ${g.dataset.y}) rotate(${f==="#f1"?fan:-fan})`);if(!g.dataset.k){[...g.children].forEach(c=>c.setAttribute("transform",`rotate(${c.dataset.a})`));g.dataset.k=1}}
 let d="M6 34";for(let x=6;x<=204;x+=3){const e=Math.min(1,(x-6)/24,(204-x)/24);d+=`L${x} ${(34+w*e*Math.sin(x/10-t/90)).toFixed(1)}`}$("#wv path").setAttribute("d",d);
 if(s==="wake"){const c=t/420,sw=2.6+1.6*Math.sin(t/520);let a="";for(let i=0;i<=40;i++){const th=c+i/40*sw,r=27+1.8*Math.sin(th*9-t/130);a+=(i?"L":"M")+(158+r*Math.cos(th)).toFixed(1)+" "+(116+r*Math.sin(th)).toFixed(1)}$("#arc").setAttribute("d",a);$("#sec").textContent=Math.floor((performance.now()-t0)/1000)}}
function tick(t){const dt=Math.min(50,t-last)/1000;last=t;const k=1-Math.exp(-5*dt);fv+=(fT-fv)*(1-Math.exp(-1.6*dt));fan=(fan+fv*dt)%360;w+=(wT-w)*k;A=A.map((v,i)=>v+(AT[i]-v)*k);rv+=(rT-rv)*k;rot+=rv*dt;draw(t);requestAnimationFrame(tick)}
calm?draw(0):requestAnimationFrame(tick);
$$(".ring").forEach(r=>{r.setAttribute("d",shape(104,[[8,.06]],0))});
const wait=ms=>new Promise(r=>setTimeout(r,calm?Math.min(ms,900):ms)),an=(e,k,d,o={})=>e.animate(k,{duration:calm?1:d,fill:"both",easing:E,...o,delay:calm?0:o.delay||0,iterations:calm?1:o.iterations||1});
const clear=()=>document.getAnimations().forEach(a=>{const e=a.effect.target;if(P.contains(e)&&!(a instanceof CSSTransition)&&!(a instanceof CSSAnimation))a.cancel()});
const text=id=>$$("#tx>div").forEach(d=>{if(d.id!==id){d.hidden=true;return}d.hidden=false;[...d.children].forEach((c,i)=>an(c,[{transform:"translateY(26px) scale(.96)",opacity:0},{transform:"none",opacity:1}],600,{delay:80+i*80}))});
const park=(m=0)=>{$("#th").style.transform=`translateX(${m}px)`;$("#lb").style.opacity=""};
async function open(){++run;$("#sl").textContent="Slide to wake";clear();set("ask");park();$("#fl").style.clipPath="";fT=0;fv=0;wT=0;AT=[.06,0,0];rT=.12;$$("#tx>div").forEach(d=>d.hidden=d.id!=="t-ask");
 an($("#dim"),[{opacity:0},{opacity:1}],450);
 const c={width:"104px",height:"104px",borderRadius:"52px"};
 an(sh,[{...c,transform:"translate(-50%,180px)"},{...c,transform:"translate(-50%,-58px)",offset:.34,easing:"cubic-bezier(.4,0,.7,.3)"},{...c,transform:"translate(-50%,0)",offset:.5,easing:"cubic-bezier(.3,1.25,.5,1)"},{width:"340px",height:"462px",borderRadius:"36px",transform:"translate(-50%,0)"}],1500,{easing:"cubic-bezier(.15,.8,.35,1)"});
 an($("#bub"),[{transform:"translate(128px,368px) scale(1.65) rotate(-220deg)"},{transform:"translate(128px,368px) scale(1.65)",offset:.5},{transform:"none"}],1500);
 an($("#wn"),[{fill:"#06305f"},{fill:"#06305f",offset:.45},{fill:"#f8d8fe",offset:.5},{fill:"#f8d8fe"}],1500);
 an($("#big"),[{opacity:0,scale:.2},{opacity:1,scale:1}],800,{delay:640});$("#big").style.transformOrigin="170px 122px";
 an($("#dk"),[{transform:"scaleX(0)"},{transform:"none"}],600,{delay:740});$("#dk").style.transformOrigin="170px 218px";
 ["#gm","#gt","#gl"].forEach((q,i)=>an($(q),[{transform:"translateY(-70px) scale(.8)",opacity:0},{transform:"none",opacity:1}],620,{delay:820+i*110,easing:S}));
 an($("#tx"),[{opacity:0,transform:"translateY(30px)"},{opacity:1,transform:"none"}],600,{delay:980});an($("#tr"),[{opacity:0,transform:"translateY(40px) scale(.9)"},{opacity:1,transform:"none"}],650,{delay:1080,easing:S});an($("#no"),[{opacity:0},{opacity:1}],400,{delay:1300}).finished.then(a=>a.cancel()).catch(()=>{});
 $$(".z").forEach((z,i)=>an(z,[{opacity:0,transform:"translate(-4px,10px)"},{opacity:1,offset:.4},{opacity:0,transform:"translate(8px,-16px)"}],2600,{delay:1900+i*420,iterations:Infinity,easing:"ease-in-out"}))}
const still=()=>$$(".ring,#gt").forEach(r=>r.getAnimations().forEach(a=>a.cancel()));
async function wake(){if(s!=="ask")return;const me=++run;N?.tick();$("#th").style.transition="transform .35s "+E;park(232);$$(".z").forEach(z=>z.getAnimations().forEach(a=>a.cancel()));
 set("wake");t0=performance.now();text("t-wake");fT=900;wT=10;AT=[0,.1,0];rT=.9;
 $$(".ring").forEach((r,i)=>an(r,[{opacity:.8,scale:.75},{opacity:0,scale:1.75}],1800,{delay:i*600,iterations:Infinity,easing:"ease-out"}));
 an($("#gt"),[{transform:"translateX(0)"},{transform:"translateX(1px)"},{transform:"translateX(-1px)"},{transform:"none"}],130,{iterations:Infinity,easing:"linear"});
 if(N)N.wake();else{await wait(5200);if(me===run)on(5)}}
async function on(secs){if(s==="on")return;const me=++run;$("#rd").textContent=Math.max(1,Math.round(secs));set("on");N?.tick();still();
 an($("#fl"),[{clipPath:"circle(0px at 158px 116px)"},{clipPath:"circle(480px at 158px 116px)"}],900,{easing:"cubic-bezier(.3,0,.1,1)"});
 fT=260;wT=0;AT=[0,0,.12];rT=.2;text("t-on");an($("#ck"),[{strokeDashoffset:30},{strokeDashoffset:0}],500,{delay:250});
 an($("#gm"),[{transform:"scale(1)"},{transform:"scale(1.1,.94)"},{transform:"scale(.97,1.05)"},{transform:"none"}],650);
 [...$("#ui").children].forEach((e,i)=>an(e,[{opacity:0,scale:.2},{opacity:1,scale:1}],480,{delay:180+i*85,easing:S}));
 if(!calm)for(let i=0;i<22;i++){const e=document.createElement("b"),a=i/22*6.283+Math.random()*.3,r=110+Math.random()*110;e.style.background=["#9bd5a8","#a8c8ff","#f8d8fe","#b6f2c3"][i%4];e.style.borderRadius=["50%","4px","50% 50% 50% 4px"][i%3];$("#bu").append(e);
  an(e,[{transform:"scale(0)"},{transform:`translate(${Math.cos(a)*r}px,${Math.sin(a)*r*.8}px) scale(1.2) rotate(200deg)`,offset:.5,easing:"ease-in"},{transform:`translate(${Math.cos(a)*r*1.15}px,${Math.sin(a)*r*.8+80}px) scale(0) rotate(420deg)`}],1200+Math.random()*500,{easing:"cubic-bezier(.1,.8,.3,1)"}).finished.then(()=>e.remove()).catch(()=>e.remove())}
 await wait(4200);if(me===run)close()}
// no answer, or Argus couldn't send the signal: back to the slider, with the reason
function fail(why){if(s!=="wake")return;++run;still();set("ask");$("#why").textContent=why||"Check that the PC has power";text("t-fail");$("#sl").textContent="Slide to try again";
 $("#th").style.transition="transform .5s "+S;park();fT=0;wT=0;AT=[.06,0,0];rT=.12}
let shut=false;function close(){if(shut)return;shut=true;++run;const c={width:"104px",height:"104px",borderRadius:"52px"};["#tx","#tr","#sc","#no"].forEach(q=>an($(q),[{opacity:1},{opacity:0}],200));an($("#bub"),[{transform:"none"},{transform:"translate(128px,368px) scale(1.65)"}],480);an($("#dim"),[{opacity:1},{opacity:0}],800);
 an(sh,[{width:"340px",height:"462px",borderRadius:"36px",transform:"translate(-50%,0)"},{...c,transform:"translate(-50%,0)",offset:.52,easing:"cubic-bezier(.4,-.5,1,.6)"},{...c,transform:"translate(-50%,260px)"}],920).finished.then(()=>{shut=false;N?.closed()}).catch(()=>{})}
// slide, or just tap / press Enter
const th=$("#th");let x0=null,mv=0;
th.onpointerdown=e=>{if(s!=="ask")return;x0=e.clientX;mv=0;th.setPointerCapture(e.pointerId);th.style.transition="none"};
th.onpointermove=e=>{if(x0===null)return;mv=Math.max(0,Math.min(232,e.clientX-x0));th.style.transform=`translateX(${mv}px)`;$("#lb").style.opacity=1-mv/150;fT=mv*1.5;rT=.12+mv/200;wT=0};
th.onpointerup=th.onpointercancel=()=>{if(x0===null)return;x0=null;if(mv>150)wake();else if(mv>6){th.style.transition="transform .5s "+S;park();fT=0;rT=.12}};
th.onclick=()=>{if(mv<=6)wake()};$("#no").onclick=close;$("#dim").onclick=close;
// what the app calls
window.card={on,fail,close,show(o){document.documentElement.style.setProperty("--nav",(o.nav||0)+"px");$("#off").textContent=o.off||"Your PC is off";$("#hint").textContent=o.hint||"This can take a minute";open()}};
N?N.ready():card.show({off:"Your PC is off, since 16:10"});
