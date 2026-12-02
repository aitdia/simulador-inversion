// Pestaña Inicio: lo más importante de un vistazo.
// Tu cartera y cuánto ha cambiado hoy, tú contra el S&P 500, el bot, tus empresas hoy,
// tu lista de seguimiento y los próximos resultados.
(function(){
  "use strict";
  var $=function(id){return document.getElementById(id);};
  var I=window.INV,C=window.COT;
  var cotiz={},BOT=null,ultimaCarga=0,cargando=false;

  function esc(s){return I.esc(s);}
  function e2(x){return I.eur.format(x);}
  function usd(x){return x==null||isNaN(x)?"—":Number(x).toLocaleString("es-ES",{minimumFractionDigits:2,maximumFractionDigits:2,useGrouping:"always"})+" $";}
  function pc(x){return x==null||isNaN(x)?"—":I.pct(x);}
  function cls(x){return x>0.0001?"up":x<-0.0001?"down":"";}
  function signo(x){return (x>0?"+":"")+e2(x);}

  // ---------- Bolsa de Nueva York abierta o cerrada ----------
  var FESTIVOS=["2026-01-01","2026-01-19","2026-02-16","2026-04-03","2026-05-25","2026-06-19","2026-07-03","2026-09-07","2026-11-26","2026-12-25",
    "2027-01-01","2027-01-18","2027-02-15","2027-03-26","2027-05-31","2027-06-18","2027-07-05","2027-09-06","2027-11-25","2027-12-24"];
  var MEDIO_DIA=["2026-11-27","2026-12-24","2027-11-26"];
  function horaNY(d){
    var p={};new Intl.DateTimeFormat("en-CA",{timeZone:"America/New_York",year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23",weekday:"short"})
      .formatToParts(d).forEach(function(x){p[x.type]=x.value;});
    return {fecha:p.year+"-"+p.month+"-"+p.day,min:(+p.hour)*60+(+p.minute),dia:p.weekday};
  }
  function bolsa(){
    var ahora=new Date(),ny=horaNY(ahora);
    var finde=ny.dia==="Sat"||ny.dia==="Sun",fest=FESTIVOS.indexOf(ny.fecha)>-1;
    var cierra=MEDIO_DIA.indexOf(ny.fecha)>-1?13*60:16*60;
    var local=function(minNY){return new Date(ahora.getTime()+(minNY-ny.min)*60000).toLocaleTimeString("es-ES",{hour:"2-digit",minute:"2-digit"});};
    if(finde)return {abierta:false,txt:"Bolsa de EE. UU. cerrada (fin de semana)"};
    if(fest)return {abierta:false,txt:"Bolsa de EE. UU. cerrada hoy (festivo)"};
    if(ny.min<570)return {abierta:false,txt:"La bolsa de EE. UU. abre a las "+local(570)};
    if(ny.min<cierra)return {abierta:true,txt:"Bolsa de EE. UU. abierta, cierra a las "+local(cierra)+(cierra<960?" (hoy cierra antes)":"")};
    return {abierta:false,txt:"Bolsa de EE. UU. cerrada hasta mañana"};
  }
  function pintarBolsa(){
    var b=bolsa(),e=$("estado-bolsa");
    e.innerHTML='<i class="punto '+(b.abierta?"si":"no")+'"></i>'+(b.abierta?"Abierta":"Cerrada");e.title=b.txt;
    var f=new Date().toLocaleDateString("es-ES",{weekday:"long",day:"numeric",month:"long"});
    $("in-fecha").textContent=f.charAt(0).toUpperCase()+f.slice(1)+" · "+b.txt;
  }

  // ---------- Precios ----------
  function posiciones(){return I.calcular().posiciones;}
  function simDe(p){var d=window.SIM&&window.SIM.porId(p.emp);return d?String(d.sym).split(":")[1]:null;}
  // Pide los precios del día y, de paso, actualiza los de Mis inversiones (como el botón Actualizar precios).
  function cargarPrecios(forzar){
    if(cargando)return;
    if(!forzar&&Date.now()-ultimaCarga<120000)return;
    cargando=true;ultimaCarga=Date.now();$("in-msg").textContent="Actualizando precios…";
    var syms={};
    posiciones().forEach(function(p){var s=simDe(p);if(s)syms[s]=1;});
    if(!Object.keys(syms).length)(window.EMPRESAS||[]).forEach(function(e){syms[C.simbolo(e.id)]=1;});
    syms.SPY=1;
    I.refrescarCambio().then(function(){
      return Promise.all(Object.keys(syms).map(function(s){return C.precio(s).then(function(q){if(q)cotiz[s]=q;});}));
    }).then(function(){
      var cambio=I.cambioHoy(),n=0;
      posiciones().forEach(function(p){
        var s=simDe(p),q=s&&cotiz[s];if(!q)return;
        if(p.moneda==="USD")I.precios[p.clave]={precio:Math.round(q.c*100)/100,moneda:"USD",fecha:I.hoy(),auto:true};
        else if(cambio)I.precios[p.clave]={precio:Math.round(q.c*cambio*100)/100,moneda:"EUR",fecha:I.hoy(),auto:true};
        else return;n++;
      });
      if(n)I.guardar();
      var r0=Object.keys(cotiz).map(function(k){return cotiz[k];}).filter(function(q){return q.respaldo;})[0];
      $("in-msg").textContent=r0?"Precios de hace "+(r0.minutos<1?"menos de un minuto":r0.minutos+" min")+" (copia que guarda el bot"+(C.clave()?", porque Finnhub no responde ahora":"")+")."
        :"Precios de las "+new Date().toLocaleTimeString("es-ES",{hour:"2-digit",minute:"2-digit"})+" (Finnhub, pueden llevar unos minutos de retraso).";
    }).catch(function(){$("in-msg").textContent="No he podido cargar los precios ahora.";})
    .then(function(){cargando=false;pintar();window.SEG&&window.SEG.cargarPrecios();});
  }

  // ---------- Tarjetas ----------
  // Si no hay precio de hoy, vale con el último cierre que guarda el bot (precios.js).
  function cierre(p){
    var P=window.PRECIOS,s=P&&P.series&&P.series[p.emp];if(!s)return null;
    var n=s.length-1,c=s[n],fx=P.eurusd[n]||P.eurusd[n-1];
    return c&&fx?p.acciones*c/fx:null;
  }
  function tarjetaCartera(){
    var box=$("in-cartera"),ps=posiciones();
    if(!ps.length){box.innerHTML='<p class="small muted">Todavía no has apuntado ninguna compra.</p><a class="btn sec" href="#compras">Apuntar mi primera compra</a>';return;}
    var vale=0,coste=0,hoy=0,conHoy=false;
    ps.forEach(function(p){
      var v=p.valor!==null?p.valor:cierre(p);if(v===null)v=p.coste;vale+=v;coste+=p.coste;
      var q=cotiz[simDe(p)];
      if(q&&p.valor!==null&&q.dp!=null){hoy+=v-v/(1+q.dp/100);conHoy=true;}
    });
    var g=vale-coste;
    box.innerHTML='<div class="grande num">'+e2(vale)+'</div>'+
      '<div class="lineas"><span>Ganas o pierdes <b class="'+cls(g)+'">'+signo(g)+' ('+pc(coste?g/coste*100:0)+')</b></span>'+
      (conHoy?'<span>Hoy <b class="'+cls(hoy)+'">'+signo(hoy)+'</b></span>':'')+
      '<span class="muted">'+ps.length+(ps.length===1?" empresa":" empresas")+' · te costó '+e2(coste)+'</span></div>';
  }
  function tarjetaIndice(){
    var box=$("in-indice"),r=window.INDICE?window.INDICE.calcular():{error:"x"};
    if(r.error){box.innerHTML='<p class="small muted">Cuando tengas compras apuntadas, aquí verás si te va mejor o peor que haber puesto lo mismo en el S&amp;P 500.</p>';return;}
    var d=r.cartera-r.spy;
    box.innerHTML='<div class="grande num '+cls(d)+'">'+signo(d)+'</div>'+
      '<div class="lineas"><span>'+(Math.abs(d)<0.5?"Vas igual que el índice":d>0?"Vas <b class=\"up\">por delante</b> del S&amp;P 500":"Vas <b class=\"down\">por detrás</b> del S&amp;P 500")+'</span>'+
      '<span class="muted">Tú '+e2(r.cartera)+' · índice '+e2(r.spy)+' (cierre del '+I.fechaEs(r.fecha)+')</span></div>';
  }
  function tarjetaBot(){
    var box=$("in-bot");
    if(!BOT){box.innerHTML='<p class="small muted">Cargando…</p>';return;}
    var D=BOT,pr=function(s){var q=cotiz[s];if(q)return q.c;var p=D.precios&&D.precios[s];return p?p.c:null;};
    var v=D.efectivo;Object.keys(D.posiciones).forEach(function(s){var p=D.posiciones[s],c=pr(s);v+=p.acciones*(c===null?p.precio:c);});
    var spy=pr("SPY"),vs=D.indice&&spy?D.indice.unidades*spy:null;
    var cd=D.comparar_desde,b0=cd?cd.valor:D.capital;
    var ult=(D.resumenes||[]).slice(-1)[0];
    box.innerHTML='<div class="grande num">'+usd(v)+'</div>'+
      '<div class="lineas"><span>Desde el '+I.fechaEs(cd?cd.fecha:D.inicio)+': bot <b class="'+cls(v/b0-1)+'">'+pc((v/b0-1)*100)+'</b>'+(vs?' · S&amp;P 500 <b class="'+cls(vs/b0-1)+'">'+pc((vs/b0-1)*100)+'</b>':'')+'</span>'+
      '<span class="muted">'+Object.keys(D.posiciones).length+' empresas · mercado '+esc(D.regimen||"")+'</span></div>'+
      (ult?'<p class="small in-diario">'+esc(ult.texto)+'</p>':'');
  }
  function listaHoy(){
    var box=$("in-hoy"),ps=posiciones(),filas=[];
    if(ps.length){
      ps.forEach(function(p){var s=simDe(p);var v=p.valor!==null?p.valor:cierre(p);filas.push({sym:s,nombre:p.nombre,q:s&&cotiz[s],vale:v===null?p.coste:v,tiene:true});});
    }else{
      (window.EMPRESAS||[]).forEach(function(e){var s=C.simbolo(e.id);filas.push({sym:s,nombre:e.name,q:cotiz[s]});});
    }
    filas.sort(function(a,b){return (b.q?b.q.dp:-999)-(a.q?a.q.dp:-999);});
    box.innerHTML=(ps.length?'':'<p class="small muted">Aún no tienes acciones apuntadas: te enseño las empresas de tu lista del simulador.</p>')+
      '<ul class="hoy-lista">'+filas.map(function(f){
        var dp=f.q?f.q.dp:null,ancho=dp==null?0:Math.min(100,Math.abs(dp)*12);
        return '<li>'+(f.sym?'<button type="button" class="seg-nom" data-abrir="'+esc(f.sym)+'">':'<span class="seg-nom">')+'<b>'+esc(f.nombre)+'</b><span class="small muted">'+esc(f.sym||"")+(f.tiene?' · tienes '+e2(f.vale):'')+'</span>'+(f.sym?'</button>':'</span>')+
          '<span class="num">'+(f.q?usd(f.q.c):"—")+'</span>'+
          '<span class="barra-dp"><i class="'+cls(dp)+'" style="width:'+ancho+'%"></i></span>'+
          '<b class="num '+cls(dp)+'">'+pc(dp)+'</b></li>';
      }).join("")+'</ul>';
  }
  function proximos(){
    var box=$("in-res");
    if(!C.clave()){box.innerHTML='<p class="small muted">Necesita tu clave de Finnhub.</p>';return;}
    var syms={};
    posiciones().forEach(function(p){var s=simDe(p);if(s)syms[s]=p.nombre;});
    (window.SEG?window.SEG.lista():[]).forEach(function(x){syms[x.sym]=syms[x.sym]||x.nombre;});
    if(!Object.keys(syms).length)(window.EMPRESAS||[]).forEach(function(e){if(e.id!=="SPY")syms[C.simbolo(e.id)]=e.name;});
    delete syms.SPY;
    box.innerHTML='<p class="small muted">Buscando…</p>';
    Promise.all(Object.keys(syms).map(function(s){return C.resultados(s,45).then(function(r){return r?{sym:s,nombre:syms[s],r:r}:null;});})).then(function(l){
      l=l.filter(Boolean).sort(function(a,b){return a.r.date<b.r.date?-1:1;});
      if(!l.length){box.innerHTML='<p class="small muted">Ninguna presenta resultados en los próximos 45 días.</p>';return;}
      box.innerHTML='<ul class="res-lista">'+l.map(function(x){
        var d=new Date(x.r.date+"T12:00:00"),dias=Math.round((d-new Date(new Date().toDateString()))/864e5);
        return '<li><span class="res-fecha"><b>'+d.getDate()+'</b>'+d.toLocaleDateString("es-ES",{month:"short"})+'</span>'+
          '<button type="button" class="seg-nom" data-abrir="'+esc(x.sym)+'"><b>'+esc(x.nombre)+'</b><span class="small muted">'+esc(x.sym)+' · '+(dias<=0?"hoy":dias===1?"mañana":"en "+dias+" días")+(x.r.hour==="amc"?", después del cierre":x.r.hour==="bmo"?", antes de abrir":"")+'</span></button></li>';
      }).join("")+'</ul>';
    });
  }

  function pintar(){
    if(location.hash&&location.hash!=="#inicio"&&location.hash!=="#")return;
    $("in-sin-clave").hidden=!!C.clave();
    var n=window.NUBE&&window.NUBE.nombre&&window.NUBE.nombre();
    $("in-hola").textContent=n?"Hola, "+n:"Hola";
    pintarBolsa();tarjetaCartera();tarjetaIndice();tarjetaBot();listaHoy();
  }
  function entrar(){
    pintar();proximos();
    if(window.SEG)window.SEG.cargarPrecios();
    cargarPrecios(false);
    if(!BOT)fetch("bot/datos.json?v="+Date.now(),{cache:"no-store"}).then(function(r){return r.ok?r.json():null;}).then(function(d){BOT=d;tarjetaBot();}).catch(function(){});
  }

  $("in-recargar").addEventListener("click",function(){cargarPrecios(true);});
  $("in-clave-ok").addEventListener("click",function(){
    var v=$("in-clave").value.trim();if(!v)return;
    I.ajustes.clave=v;I.guardar();$("in-clave").value="";entrar();
  });
  document.addEventListener("click",function(e){
    var a=e.target.closest("[data-ir]");
    if(a)setTimeout(function(){var t=$(a.dataset.ir);if(t)t.scrollIntoView({behavior:"smooth",block:"start"});},60);
  });
  I.alCambiar(function(){if(!location.hash||location.hash==="#inicio")pintar();});
  window.addEventListener("hashchange",function(){if(!location.hash||location.hash==="#inicio")entrar();});
  document.addEventListener("visibilitychange",function(){if(!document.hidden&&(!location.hash||location.hash==="#inicio"))cargarPrecios(false);});
  setInterval(pintarBolsa,60000);
  pintarBolsa();
  window.INICIO={entrar:entrar};
  if(!location.hash||location.hash==="#inicio")entrar();
})();
