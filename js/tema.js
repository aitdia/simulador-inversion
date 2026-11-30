// Tema claro / oscuro / automático (sigue al sistema). Va en <head> para que no parpadee al cargar.
(function(){
  "use strict";
  var K="simulador-tema";
  function elegido(){try{return localStorage.getItem(K)||"auto";}catch(e){return "auto";}}
  function aplicar(t){
    var r=document.documentElement;
    if(t==="claro")r.setAttribute("data-theme","light");
    else if(t==="oscuro")r.setAttribute("data-theme","dark");
    else r.removeAttribute("data-theme");
    var m=document.querySelector('meta[name="theme-color"]');
    if(m)m.setAttribute("content",oscuro()?"#0d1513":"#f4f6f5");
  }
  function oscuro(){
    var t=elegido();
    if(t==="oscuro")return true;if(t==="claro")return false;
    return !!(window.matchMedia&&window.matchMedia("(prefers-color-scheme: dark)").matches);
  }
  var NOMBRE={auto:"Tema automático (como tu sistema)",claro:"Tema claro",oscuro:"Tema oscuro"};
  window.TEMA={
    oscuro:oscuro,elegido:elegido,
    siguiente:function(){
      var orden=["auto","claro","oscuro"],t=orden[(orden.indexOf(elegido())+1)%3];
      try{localStorage.setItem(K,t);}catch(e){}
      aplicar(t);window.dispatchEvent(new CustomEvent("tema",{detail:t}));return t;
    },
    nombre:function(){return NOMBRE[elegido()];}
  };
  aplicar(elegido());
  if(window.matchMedia)try{window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change",function(){aplicar(elegido());window.dispatchEvent(new CustomEvent("tema"));});}catch(e){}
})();
