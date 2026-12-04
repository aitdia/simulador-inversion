// Detalles visuales: logos de empresas, números que cuentan, paneles que aparecen y esqueletos de carga.
(function(){
  "use strict";
  var quieto=window.matchMedia&&window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ---------- Logos de empresas ----------
  // Prueba dos sitios públicos con logos por símbolo; si no hay, un círculo de color con las iniciales.
  var FUENTES=[function(s){return "https://static2.finnhub.io/file/publicdatany/finnhubimage/stock_logo/"+s+".png";},
               function(s){return "https://financialmodelingprep.com/image-stock/"+s+".png";}];
  var malos={};
  function tono(s){var h=0;for(var i=0;i<s.length;i++)h=(h*31+s.charCodeAt(i))%360;return h;}
  function logo(sym,grande){
    sym=String(sym||"").toUpperCase();if(!sym)return "";
    var base=sym.replace(/[^A-Z0-9.\-]/g,""),ini=base.replace(/\..*$/,"").slice(0,sym==="SPY"?3:2);
    var cls="logo"+(grande?" grande":"");
    if(sym==="SPY"||sym==="^GSPC")return '<span class="'+cls+' indice" aria-hidden="true">500</span>';
    var k=malos[base]||0;
    if(k>=FUENTES.length)return '<span class="'+cls+'" style="--h:'+tono(base)+'" aria-hidden="true">'+ini+'</span>';
    return '<span class="'+cls+'" style="--h:'+tono(base)+'" data-ini="'+ini+'" aria-hidden="true"><img src="'+FUENTES[k](base)+'" alt="" loading="lazy" decoding="async" data-s="'+base+'" data-k="'+k+'" onerror="LOGO.fallo(this)" onload="LOGO.bien(this)"></span>';
  }
  function fallo(img){
    var s=img.dataset.s,k=+img.dataset.k+1;malos[s]=Math.max(malos[s]||0,k);
    if(k<FUENTES.length){img.dataset.k=k;img.src=FUENTES[k](s);return;}
    var sp=img.parentNode;if(sp){sp.textContent=sp.dataset.ini||"";}
  }
  function bien(img){
    // Algunos sitios devuelven una imagen vacía de 1 px en vez de un error.
    if(img.naturalWidth<8)return fallo(img);
    img.parentNode&&img.parentNode.classList.add("con-img");
  }
  window.LOGO=logo;window.LOGO.fallo=fallo;window.LOGO.bien=bien;

  // ---------- Esqueleto de carga ----------
  window.ESQ=function(lineas,alto){
    if(alto)return '<div class="esq" aria-hidden="true"><i class="bloque" style="height:'+alto+'px"></i></div>';
    var h="";for(var i=0;i<(lineas||3);i++)h+='<i style="width:'+(i===(lineas||3)-1?55:85+((i*37)%15))+'%"></i>';
    return '<div class="esq"'+(alto?' style="--alto:'+alto+'px"':'')+' aria-hidden="true">'+h+'</div>';
  };

  if(quieto)return;

  // ---------- Números que cuentan ----------
  // Cuando aparece o cambia una cifra destacada, cuenta desde la anterior (o desde 0) y parpadea en verde o rojo.
  var antes={},SEL=".fact b, .grande, .hero-valor, .vs-num";
  var RE=/[-−]?\d{1,3}(?:\.\d{3})+(?:,\d+)?|[-−]?\d+(?:,\d+)?/;
  function clave(el){
    var p=el.closest("[id]");if(!p)return null;
    var todos=p.querySelectorAll(SEL);return p.id+":"+[].indexOf.call(todos,el);
  }
  function contar(el){
    if(el.dataset.contado)return;el.dataset.contado="1";
    if(el.children.length&&el.querySelector("b,span,i"))return;
    var t=el.textContent,m=t.match(RE);if(!m)return;
    var txt=m[0].replace("−","-"),dec=(txt.split(",")[1]||"").length,fin=parseFloat(txt.replace(/\./g,"").replace(",","."));
    if(!isFinite(fin))return;
    var k=clave(el),ini=k&&antes[k]!=null?antes[k]:0;if(k)antes[k]=fin;
    if(ini===fin)return;
    if(k&&ini!==0){el.classList.remove("sube","baja");void el.offsetWidth;el.classList.add(fin>ini?"sube":"baja");return;}
    var agrupa=/\.\d{3}/.test(txt),f=new Intl.NumberFormat("es-ES",{minimumFractionDigits:dec,maximumFractionDigits:dec,useGrouping:agrupa?"always":false});
    var pre=t.slice(0,m.index),post=t.slice(m.index+m[0].length),neg=m[0].charAt(0)==="−",t0=null,dur=700;
    function paso(ts){
      if(t0===null)t0=ts;var x=Math.min(1,(ts-t0)/dur),e=1-Math.pow(1-x,3),v=ini+(fin-ini)*e;
      var s=f.format(v);if(neg)s=s.replace("-","−");
      el.textContent=pre+s+post;
      if(x<1)requestAnimationFrame(paso);else el.textContent=t;
    }
    requestAnimationFrame(paso);
  }
  function visible(el){return el.offsetParent!==null;}
  function revisar(raiz){
    (raiz.querySelectorAll?raiz:document).querySelectorAll(SEL).forEach(function(el){if(visible(el))contar(el);});
  }

  // ---------- Paneles que aparecen ----------
  var obs=("IntersectionObserver" in window)?new IntersectionObserver(function(es){
    es.forEach(function(e){if(e.isIntersecting){e.target.classList.add("entra");obs.unobserve(e.target);}});
  },{rootMargin:"0px 0px -6% 0px"}):null;
  function preparar(){
    if(!obs)return;
    document.querySelectorAll(".view:not([hidden]) .panel:not(.entra):not(.va)").forEach(function(p,i){
      p.classList.add("va");p.style.setProperty("--retraso",Math.min(i,6)*55+"ms");obs.observe(p);
    });
  }

  document.addEventListener("DOMContentLoaded",function(){
    document.documentElement.classList.add("animar");
    preparar();revisar(document);
    var pend=null;
    new MutationObserver(function(ms){
      if(pend)return;
      pend=requestAnimationFrame(function(){pend=null;revisar(document);});
    }).observe(document.querySelector(".wrap"),{childList:true,subtree:true,characterData:true});
    window.addEventListener("hashchange",function(){
      setTimeout(function(){
        document.querySelectorAll(".view:not([hidden])").forEach(function(v){v.classList.remove("aparece");void v.offsetWidth;v.classList.add("aparece");});
        preparar();
        antes={};document.querySelectorAll(".view:not([hidden]) [data-contado]").forEach(function(el){delete el.dataset.contado;});
        revisar(document);
      },0);
    });
  });
})();
