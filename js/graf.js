// Gráficas de líneas: área con degradado, se dibujan al aparecer y enseñan los valores al pasar el ratón o el dedo.
// GRAF.lineas(caja, {filas:[[fecha,v1,v2,...]], series:[{k:1,clase:"g-bot",nombre:"Bot",area:true,escalon:false}],
//                    base:numero|null, fecha:fn, valor:fn, pie:html})
(function(){
  "use strict";
  var n=0,quieto=window.matchMedia&&window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var obs=("IntersectionObserver" in window)?new IntersectionObserver(function(es){
    es.forEach(function(e){if(e.isIntersecting){e.target.classList.add("gf-ver");obs.unobserve(e.target);}});
  },{threshold:0.25}):null;

  function lineas(g,o){
    var c=o.filas,S=o.series,W=640,H=230,PT=12,PB=8;
    if(!c||c.length<2)return false;
    var min=Infinity,max=-Infinity;
    c.forEach(function(p){S.forEach(function(s){var y=p[s.k];if(y!=null){min=Math.min(min,y);max=Math.max(max,y);}});});
    if(o.base!=null){min=Math.min(min,o.base);max=Math.max(max,o.base);}
    var pad=(max-min)*0.1||10;min-=pad;max+=pad;
    function X(i){return W*i/(c.length-1);}
    function Y(y){return PT+(H-PT-PB)*(1-(y-min)/(max-min));}
    function linea(s){return c.map(function(p,i){
      var y=p[s.k];if(y==null)return "";
      if(s.escalon&&i&&c[i-1][s.k]!=null)return "H"+X(i).toFixed(1)+"V"+Y(y).toFixed(1);
      return (i&&c[i-1][s.k]!=null?"L":"M")+X(i).toFixed(1)+","+Y(y).toFixed(1);}).join("");}
    var id="gf"+(++n),svg='<svg viewBox="0 0 '+W+' '+H+'" preserveAspectRatio="none" aria-hidden="true"><defs>';
    S.forEach(function(s,j){if(s.area)svg+='<linearGradient class="'+s.clase+'" id="'+id+"a"+j+'" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="currentColor" stop-opacity=".30"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient>';});
    svg+='</defs>';
    [0.25,0.5,0.75].forEach(function(f){var y=(PT+(H-PT-PB)*f).toFixed(1);svg+='<line x1="0" x2="'+W+'" y1="'+y+'" y2="'+y+'" class="gf-rejilla"/>';});
    if(o.base!=null)svg+='<line x1="0" x2="'+W+'" y1="'+Y(o.base).toFixed(1)+'" y2="'+Y(o.base).toFixed(1)+'" class="g-base"/>';
    S.slice().reverse().forEach(function(s){
      var j=S.indexOf(s),d=linea(s);
      if(s.area){var pts=c.map(function(p,i){return p[s.k]==null?null:i;}).filter(function(i){return i!==null;});
        if(pts.length>1)svg+='<path class="gf-area '+s.clase+'" style="fill:url(#'+id+"a"+j+')" d="'+d+"L"+X(pts[pts.length-1]).toFixed(1)+","+H+"L"+X(pts[0]).toFixed(1)+","+H+'Z"/>';}
      svg+='<path class="'+s.clase+'" d="'+d+'"/>';
    });
    svg+='</svg>';
    var puntos=S.map(function(s){return '<span class="gf-punto '+s.clase+'" hidden></span>';}).join("");
    var u=c[c.length-1],fin=S.map(function(s){return u[s.k]==null?"":'<span class="gf-fin '+s.clase+'" style="top:'+(Y(u[s.k])/H*100).toFixed(2)+'%"></span>';}).join("");
    var ya=g.classList.contains("gf-ver")||quieto;
    g.classList.add("gf");
    g.innerHTML='<div class="gf-lienzo">'+svg+fin+'<div class="gf-cruz" hidden></div>'+puntos+'<div class="gf-tip" hidden></div></div>'+(o.pie||"");
    if(!ya&&obs)obs.observe(g);else g.classList.add("gf-ver");

    var lz=g.querySelector(".gf-lienzo"),cruz=lz.querySelector(".gf-cruz"),tip=lz.querySelector(".gf-tip"),pts=lz.querySelectorAll(".gf-punto");
    function mover(ev){
      var r=lz.getBoundingClientRect(),x=(ev.touches?ev.touches[0].clientX:ev.clientX)-r.left;
      var i=Math.max(0,Math.min(c.length-1,Math.round(x/r.width*(c.length-1)))),p=c[i],left=(X(i)/W*100)+"%";
      cruz.hidden=false;cruz.style.left=left;
      S.forEach(function(s,j){var y=p[s.k];pts[j].hidden=y==null;if(y!=null){pts[j].style.left=left;pts[j].style.top=(Y(y)/H*100)+"%";}});
      tip.hidden=false;
      tip.innerHTML='<b>'+(o.fecha?o.fecha(p[0]):p[0])+'</b>'+S.map(function(s){var y=p[s.k];return y==null?"":'<span><i class="'+s.clase+'"></i>'+s.nombre+'<em>'+(o.valor?o.valor(y):y)+'</em></span>';}).join("");
      var derecha=X(i)/W>0.55;tip.style.left=derecha?"auto":"calc("+left+" + 12px)";tip.style.right=derecha?"calc("+(100-X(i)/W*100)+"% + 12px)":"auto";
    }
    function salir(){cruz.hidden=true;tip.hidden=true;[].forEach.call(pts,function(p){p.hidden=true;});}
    lz.addEventListener("pointermove",mover);lz.addEventListener("pointerdown",mover);
    lz.addEventListener("pointerleave",salir);
    return true;
  }
  window.GRAF={lineas:lineas};
})();
