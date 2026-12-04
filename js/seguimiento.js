// Lista de seguimiento: acciones que te interesan aunque no las tengas.
// Guarda el precio del día en que empezaste a seguirla y, si quieres, un aviso
// cuando baje de un precio o suba de otro. Se ve en Inicio y se añade desde Inicio o Buscar.
(function(){
  "use strict";
  var K="simulador-seguimiento",$=function(id){return document.getElementById(id);};
  var oyentes=[],precios={},abierta=null;

  function leer(){try{var l=JSON.parse(localStorage.getItem(K)||"[]");return Array.isArray(l)?l:[];}catch(e){return [];}}
  var lista=leer();
  function guardar(){try{localStorage.setItem(K,JSON.stringify(lista));}catch(e){}oyentes.forEach(function(f){try{f();}catch(e){}});}
  function esc(s){return String(s==null?"":s).replace(/[&<>"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});}
  function usd(x){return x==null||isNaN(x)?"—":Number(x).toLocaleString("es-ES",{minimumFractionDigits:2,maximumFractionDigits:2,useGrouping:"always"})+" $";}
  function pc(x){return x==null||isNaN(x)?"—":(x>0?"+":"")+Number(x).toLocaleString("es-ES",{minimumFractionDigits:1,maximumFractionDigits:1})+" %";}
  function cls(x){return x>0?"up":x<0?"down":"";}
  function hoy(){var d=new Date();return d.getFullYear()+"-"+("0"+(d.getMonth()+1)).slice(-2)+"-"+("0"+d.getDate()).slice(-2);}
  function fechaEs(f){var p=String(f).split("-");return p[2]+"/"+p[1];}
  function num(s){var v=parseFloat(String(s||"").replace(",","."));return v>0?v:null;}

  var SEG={
    lista:function(){return lista.slice();},
    tiene:function(sym){return lista.some(function(x){return x.sym===sym;});},
    anadir:function(sym,nombre,precio){
      sym=String(sym).trim().toUpperCase();if(!sym||SEG.tiene(sym))return;
      lista.push({sym:sym,nombre:nombre||sym,desde:hoy(),precioDesde:precio||null,bajo:null,alto:null});guardar();
      if(!precio&&window.COT)window.COT.precio(sym).then(function(q){var x=buscar(sym);if(q&&x&&!x.precioDesde){x.precioDesde=q.c;guardar();}});
      if((!nombre||nombre===sym)&&window.COT)window.COT.perfil(sym).then(function(p){var x=buscar(sym);if(p&&p.name&&x){x.nombre=p.name;guardar();}});
    },
    quitar:function(sym){lista=lista.filter(function(x){return x.sym!==sym;});guardar();},
    alCambiar:function(f){oyentes.push(f);},
    // Avisos que se han cumplido con los últimos precios.
    avisos:function(){
      return lista.filter(function(x){var q=precios[x.sym];return q&&((x.bajo&&q.c<=x.bajo)||(x.alto&&q.c>=x.alto));});
    },
    recargarDe:function(){lista=leer();pintar();}
  };
  function buscar(sym){return lista.filter(function(x){return x.sym===sym;})[0];}

  // ---------- En Inicio ----------
  function pintar(){
    var box=$("in-seg");if(!box)return;
    if(!lista.length){box.innerHTML='<p class="small muted">Todavía no sigues ninguna. Añade empresas que te interesen aunque no las tengas: verás su precio cada día, cuánto se han movido desde que empezaste a seguirlas y te puedo avisar si llegan al precio que quieras.</p>';return;}
    box.innerHTML='<ul class="seg-lista">'+lista.map(function(x){
      var q=precios[x.sym],c=q?q.c:null;
      var desde=c&&x.precioDesde?(c/x.precioDesde-1)*100:null;
      var salta=c&&((x.bajo&&c<=x.bajo)||(x.alto&&c>=x.alto));
      var aviso=[x.bajo?"baja de "+usd(x.bajo):"",x.alto?"sube de "+usd(x.alto):""].filter(Boolean).join(" o ");
      return '<li class="seg-item'+(salta?" salta":"")+'">'+
        '<button type="button" class="seg-nom" data-abrir="'+esc(x.sym)+'">'+LOGO(x.sym)+'<b>'+esc(x.nombre)+'</b><span class="small muted">'+esc(x.sym)+'</span></button>'+
        '<span class="seg-p num">'+usd(c)+(q?'<span class="small '+cls(q.dp)+'">'+pc(q.dp)+' hoy</span>':'')+'</span>'+
        '<span class="seg-desde small">'+(desde!=null?'<span class="'+cls(desde)+'">'+pc(desde)+'</span> desde el '+fechaEs(x.desde):'<span class="muted">desde el '+fechaEs(x.desde)+'</span>')+'</span>'+
        '<span class="seg-bot"><button type="button" class="mini" data-aviso="'+esc(x.sym)+'" aria-expanded="'+(abierta===x.sym)+'">'+(aviso?"🔔 Aviso":"Poner aviso")+'</button>'+
        '<button type="button" class="mini quitar" data-quitar="'+esc(x.sym)+'" aria-label="Dejar de seguir '+esc(x.nombre)+'">✕</button></span>'+
        (salta?'<span class="seg-alerta small">¡Aviso! '+esc(x.nombre)+' '+(x.bajo&&c<=x.bajo?"ha bajado de "+usd(x.bajo):"ha subido de "+usd(x.alto))+'.</span>':(aviso&&abierta!==x.sym?'<span class="seg-alerta tenue small">Te aviso si '+aviso+'.</span>':''))+
        (abierta===x.sym?'<form class="seg-aviso" data-sym="'+esc(x.sym)+'"><label>Avísame si baja de <input type="text" inputmode="decimal" name="bajo" value="'+(x.bajo||"")+'" placeholder="$"></label><label>o si sube de <input type="text" inputmode="decimal" name="alto" value="'+(x.alto||"")+'" placeholder="$"></label><button type="submit" class="mini">Guardar</button></form>':'')+
        '</li>';
    }).join("")+'</ul><p class="small muted">Los avisos salen aquí (en rojo) cuando abres la web. Los precios van en la moneda de su bolsa (normalmente dólares).</p>';
  }
  function cargarPrecios(){
    if(!window.COT||!window.COT.clave())return Promise.resolve();
    return Promise.all(lista.map(function(x){return window.COT.precio(x.sym).then(function(q){if(q)precios[x.sym]=q;});})).then(pintar);
  }
  SEG.cargarPrecios=cargarPrecios;
  SEG.precios=precios;

  document.addEventListener("click",function(e){
    var b=e.target.closest("[data-quitar]");
    if(b&&$("in-seg").contains(b)){SEG.quitar(b.dataset.quitar);return;}
    b=e.target.closest("[data-aviso]");
    if(b){abierta=abierta===b.dataset.aviso?null:b.dataset.aviso;pintar();var f=document.querySelector('.seg-aviso input');if(f)f.focus();return;}
    b=e.target.closest("[data-abrir]");
    if(b&&window.BUSCAR){window.BUSCAR.abrir(b.dataset.abrir);}
  });
  document.addEventListener("submit",function(e){
    var f=e.target.closest(".seg-aviso");if(!f)return;
    e.preventDefault();var x=buscar(f.dataset.sym);if(!x)return;
    x.bajo=num(f.elements.bajo.value);x.alto=num(f.elements.alto.value);abierta=null;guardar();
  });
  var form=$("seg-form");
  if(form){
    if(window.COT)window.COT.sugerir($("seg-q"),$("seg-lista"));
    form.addEventListener("submit",function(e){
      e.preventDefault();var q=$("seg-q").value.trim();if(!q)return;
      var e2=(window.EMPRESAS||[]).filter(function(x){return x.name.toLowerCase()===q.toLowerCase()||x.id===q.toUpperCase();})[0];
      var sym=e2?window.COT.simbolo(e2.id):q.toUpperCase();
      var nombre=e2?e2.name:null;
      var hecho=function(s){SEG.anadir(s,nombre);$("seg-q").value="";cargarPrecios();};
      if(e2||/^[A-Z0-9.\-]{1,10}$/.test(q)||!window.COT||!window.COT.clave())hecho(sym);
      else window.COT.buscar(q).then(function(r){hecho(r&&r.result&&r.result[0]?r.result[0].symbol:sym);});
    });
  }
  SEG.alCambiar(pintar);
  window.addEventListener("storage",function(e){if(e.key===K)SEG.recargarDe();});
  window.SEG=SEG;
  pintar();
})();
