// Pestañas: muestra una sección u otra según el # de la dirección.
// En el ordenador van arriba; en el móvil, abajo las principales y el resto en «Más».
(function(){
  "use strict";
  var VISTAS=["inicio","buscar","compras","bot","simulador","cartera","plan","glosario"];
  // Secciones que van dentro de otra pestaña del menú.
  var GRUPO={"cartera":"simulador","plan":"simulador","mercado":"buscar"};
  var ABAJO=["inicio","buscar","compras","bot"];
  var $=function(id){return document.getElementById(id);};
  var anterior=null;
  function mostrar(){
    var v=location.hash.replace("#",""),marca=v;
    if(v==="bot-ia")v="bot";                       // el Bot IA usa la misma vista que el bot de reglas
    if(v==="mercado"){                             // «Todas las empresas» está dentro de Buscar
      v=marca="buscar";$("bs-res").hidden=true;$("bs-ver-todas").hidden=true;
      setTimeout(function(){var m=$("bs-mercado");if(m)m.scrollIntoView({block:"start"});},0);
    }
    if(VISTAS.indexOf(v)===-1)v=marca="inicio";
    if(GRUPO[marca])marca=GRUPO[marca];
    VISTAS.forEach(function(n){
      $("v-"+n).hidden=(n!==v);
      [].forEach.call(document.querySelectorAll('.tabs a[href="#'+n+'"], .abajo a[href="#'+n+'"], .hoja-lista a[href="#'+n+'"]'),function(a){
        if(n===marca||(n==="bot"&&marca==="bot-ia"&&a.closest(".abajo")))a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");
      });
    });
    [].forEach.call(document.querySelectorAll('.tabs a[href="#bot-ia"], .hoja-lista a[href="#bot-ia"]'),function(a){
      if(marca==="bot-ia")a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");});
    var mas=$("mas-btn");if(ABAJO.indexOf(v)===-1)mas.setAttribute("aria-current","page");else mas.removeAttribute("aria-current");
    var dlg=$("mas-dlg");if(dlg.open)dlg.close();
    if(anterior!==null&&anterior!==marca&&location.hash!=="#mercado")window.scrollTo(0,0);
    anterior=marca;
    var tab=document.querySelector('.tabs a[aria-current="page"]');
    if(tab&&tab.scrollIntoView&&window.innerWidth>700)try{tab.scrollIntoView({block:"nearest",inline:"nearest"});}catch(e){}
    window.dispatchEvent(new Event("resize"));
  }
  window.addEventListener("hashchange",mostrar);

  // En Buscar: con una empresa abierta se oculta la lista de todas y sale el enlace para volver a ella.
  if(window.MutationObserver)new MutationObserver(function(){$("bs-ver-todas").hidden=$("bs-res").hidden;})
    .observe($("bs-res"),{attributes:true,attributeFilter:["hidden"]});

  // «Más» en el móvil
  $("mas-btn").addEventListener("click",function(){$("mas-dlg").showModal();});
  $("mas-cerrar").addEventListener("click",function(){$("mas-dlg").close();});
  $("mas-dlg").addEventListener("click",function(e){if(e.target===this)this.close();});

  // Tema
  var ICONOS={
    auto:'<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" class="lleno"/></svg>',
    claro:'<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
    oscuro:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/></svg>'
  };
  function iconoTema(){var b=$("tema-btn");b.innerHTML=ICONOS[window.TEMA.elegido()];b.title=window.TEMA.nombre()+". Pulsa para cambiar.";b.setAttribute("aria-label",b.title);}
  $("tema-btn").addEventListener("click",function(){window.TEMA.siguiente();iconoTema();});
  iconoTema();

  mostrar();
})();
