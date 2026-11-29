/* TB TECH v2 - aesthetic layer: section colours, theme, progress bar, sliding tab indicator, reveal, ripple, shortcuts. */
(function(){
"use strict";
var $=function(s,r){return(r||document).querySelector(s)};
var SECS=["new","rec","dash","val","ins","sys"];
function store(k,v){try{if(v===undefined)return localStorage.getItem(k);localStorage.setItem(k,v)}catch(e){return null}}
function tr(k,f){try{return(window.T&&T[window.L]&&T[window.L][k])||f}catch(e){return f}}

/* section colour follows the visible view */
function setSec(n){document.body.setAttribute("data-sec",n);moveInd()}
var _tab=window.tab;
if(typeof _tab==="function"){window.tab=function(n){var r=_tab.apply(this,arguments);setSec(n);return r}}
setSec("new");

/* sliding indicator */
var tabs=$(".tabs"),ind=document.createElement("span");ind.className="ind";if(tabs)tabs.appendChild(ind);
function moveInd(){if(!tabs)return;var b=tabs.querySelector('button[aria-selected="true"]');
 if(!b){ind.style.width="0";return}
 var rtl=document.documentElement.dir==="rtl",tr_=tabs.getBoundingClientRect(),br=b.getBoundingClientRect();
 ind.style.width=Math.max(br.width-24,10)+"px";ind.style.top=(br.bottom-tr_.top-3)+"px";ind.style.bottom="auto";
 ind.style[rtl?"insetInlineStart":"insetInlineStart"]=(rtl?(tr_.right-br.right+12):(br.left-tr_.left+12))+"px"}
window.addEventListener("resize",moveInd);setTimeout(moveInd,60);setTimeout(moveInd,600);
if(document.fonts&&document.fonts.ready)document.fonts.ready.then(moveInd);

/* theme toggle */
var rt=document.createElement("div");rt.className="rt";
var bar=$(".bar"),lang=$(".lang");
var tb=document.createElement("button");tb.type="button";tb.className="themebtn";
if(bar&&lang){bar.insertBefore(rt,lang);rt.appendChild(tb);rt.appendChild(lang)}
function theme(m,save){document.documentElement.setAttribute("data-theme",m);tb.textContent=m==="dark"?"☀":"☾";
 var lbl=tr(m==="dark"?"th_light":"th_dark",m==="dark"?"Light mode":"Dark mode");tb.title=lbl;tb.setAttribute("aria-label",lbl);
 var mt=$('meta[name="theme-color"]');if(mt)mt.setAttribute("content",m==="dark"?"#0E1420":"#14213D");if(save)store("tbt_theme",m)}
var saved=store("tbt_theme");theme(saved||(window.matchMedia&&matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"));
tb.addEventListener("click",function(){theme(document.documentElement.getAttribute("data-theme")==="dark"?"light":"dark",true)});
["len","lur"].forEach(function(id){var e=document.getElementById(id);if(e)e.addEventListener("click",function(){setTimeout(function(){theme(document.documentElement.getAttribute("data-theme")||"light");moveInd()},50)})});

/* scroll progress + back to top */
var pg=document.createElement("div");pg.id="prog";document.body.appendChild(pg);
var up=document.createElement("button");up.id="totop";up.type="button";up.textContent="↑";document.body.appendChild(up);
up.addEventListener("click",function(){window.scrollTo({top:0,behavior:"smooth"})});
var tick=false;function onScroll(){if(tick)return;tick=true;requestAnimationFrame(function(){tick=false;
 var h=document.documentElement,max=h.scrollHeight-h.clientHeight,y=h.scrollTop||document.body.scrollTop;
 pg.style.transform="scaleX("+(max>0?Math.min(y/max,1):0)+")";up.classList.toggle("on",y>500);
 up.title=up.ariaLabel=tr("to_top","Back to top")})}
window.addEventListener("scroll",onScroll,{passive:true});onScroll();

/* reveal cards when they enter the screen (only below the first screenful) */
var io=("IntersectionObserver" in window)?new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){e.target.classList.add("in");io.unobserve(e.target)}})},{threshold:.08}):null;
function watch(){if(!io)return;document.querySelectorAll(".card:not(.rv),.insc:not(.rv),.kpi:not(.rv)").forEach(function(c){
 var r=c.getBoundingClientRect();if(r.top>window.innerHeight*.9){c.classList.add("rv");io.observe(c)}})}
watch();new MutationObserver(function(){watch()}).observe($("main")||document.body,{childList:true,subtree:true});

/* ripple on buttons */
document.addEventListener("pointerdown",function(e){var b=e.target.closest&&e.target.closest(".go,button.btn,.modes button,.tabs button");
 if(!b||b.disabled)return;var r=b.getBoundingClientRect(),d=Math.max(r.width,r.height)*.5,s=document.createElement("span");
 s.className="ripple";s.style.cssText="width:"+d+"px;height:"+d+"px;left:"+(e.clientX-r.left-d/2)+"px;top:"+(e.clientY-r.top-d/2)+"px";
 b.appendChild(s);setTimeout(function(){s.remove()},650)});

/* hero parallax on pointer move */
var hero=$("header.hero"),mas=$("#heromas");
if(hero&&mas&&matchMedia("(pointer:fine)").matches&&!matchMedia("(prefers-reduced-motion:reduce)").matches){
 hero.addEventListener("pointermove",function(e){var r=hero.getBoundingClientRect(),x=(e.clientX-r.left)/r.width-.5,y=(e.clientY-r.top)/r.height-.5;
  mas.style.transform="translate("+(x*18)+"px,"+(y*12)+"px)";document.querySelectorAll(".orb").forEach(function(o,i){o.style.translate=(-x*(20+i*10))+"px "+(-y*(14+i*8))+"px"})});
 hero.addEventListener("pointerleave",function(){mas.style.transform="";document.querySelectorAll(".orb").forEach(function(o){o.style.translate=""})});
 mas.style.transition="transform .4s ease-out"}

/* keyboard: 1-6 switch sections */
document.addEventListener("keydown",function(e){if(e.ctrlKey||e.metaKey||e.altKey)return;var t=e.target,tag=t&&t.tagName;
 if(tag==="INPUT"||tag==="TEXTAREA"||tag==="SELECT"||(t&&t.isContentEditable))return;
 var i=parseInt(e.key,10);if(i>=1&&i<=6){var b=document.getElementById("t_"+SECS[i-1]);if(b&&b.offsetParent&&!b.disabled)b.click()}});
})();
