// Datos de Finnhub compartidos por Inicio, Buscar y la lista de seguimiento.
// Usa la clave gratuita guardada en este navegador, guarda en memoria lo ya pedido
// y no lanza más de 4 peticiones a la vez (el plan gratis permite 60 por minuto).
(function(){
  "use strict";
  var API="https://finnhub.io/api/v1/";
  var cache={},cola=[],activas=0,MAX=4;

  function clave(){return window.INV&&window.INV.ajustes&&window.INV.ajustes.clave||"";}
  function siguiente(){
    while(activas<MAX&&cola.length){
      var t=cola.shift();activas++;
      var ctl=window.AbortController?new AbortController():null;
      if(ctl)setTimeout(function(c){return function(){c.abort();};}(ctl),8000);   // si Finnhub no contesta en 8 s, se deja
      fetch(API+t.ruta+(t.ruta.indexOf("?")>-1?"&":"?")+"token="+encodeURIComponent(clave()),ctl?{signal:ctl.signal}:{})
        .then(function(r){
          if(r.status===429)throw new Error("límite");
          if(r.status===401||r.status===403)throw new Error("sin acceso");
          if(!r.ok)throw new Error("http "+r.status);return r.json();})
        .then(t.ok,t.mal)
        .then(function(){activas--;siguiente();});
    }
  }
  // Pide una ruta de Finnhub. vida: segundos que vale lo guardado (por defecto 60).
  function fh(ruta,vida){
    if(!clave())return Promise.reject(new Error("sin clave"));
    var c=cache[ruta],ahora=Date.now();
    if(c&&ahora-c.t<(vida||60)*1000)return c.p;
    var p=new Promise(function(ok,mal){cola.push({ruta:ruta,ok:ok,mal:mal});siguiente();});
    cache[ruta]={t:ahora,p:p};
    p.catch(function(){if(cache[ruta]&&cache[ruta].p===p)delete cache[ruta];});
    return p;
  }
  function suave(p){return p.then(function(x){return x;},function(){return null;});}
  function iso(d){return d.toISOString().slice(0,10);}

  // Precios de respaldo: los guarda el bot (desde GitHub, cada 15 min con la bolsa abierta) en bot/web/ahora.json.
  // Se usan si no hay clave de Finnhub o si Finnhub no responde (por ejemplo, con los bloqueos del fútbol).
  var resp=null,respT=0,finnhubMal=0;
  function respaldo(){
    if(resp&&Date.now()-respT<120000)return resp;
    respT=Date.now();
    resp=fetch("bot/web/ahora.json?v="+Math.floor(Date.now()/60000),{cache:"no-store"}).then(function(r){return r.ok?r.json():null;}).catch(function(){return null;});
    return resp;
  }
  function deRespaldo(sym){
    return respaldo().then(function(j){
      var x=j&&j.p&&j.p[sym];if(!x)return null;
      return {c:x[0],dp:x[1],pc:x[2],d:x[0]-x[2],t:j.t,respaldo:true,minutos:Math.max(0,Math.round((Date.now()/1000-j.t)/60))};
    });
  }

  // Símbolo de bolsa de una empresa de la web (por su id) o el propio texto.
  function simbolo(id){
    var e=(window.EMPRESAS||[]).filter(function(x){return x.id===id;})[0];
    return e?String(e.sym).split(":")[1]||e.id:id;
  }

  window.COT={
    clave:clave,fh:fh,suave:suave,simbolo:simbolo,
    // Precio de ahora: de Finnhub y, si no hay clave o no responde, del respaldo del bot.
    precio:function(sym){
      if(!clave()||finnhubMal>=3)return deRespaldo(sym);
      return fh("quote?symbol="+encodeURIComponent(sym),60).then(function(q){finnhubMal=0;return q&&q.c>0?q:deRespaldo(sym);},
        function(e){if(String(e&&e.message)!=="límite")finnhubMal++;return deRespaldo(sym);});
    },
    deRespaldo:deRespaldo,
    finnhubFalla:function(){return finnhubMal>=3;},
    perfil:function(sym){return suave(fh("stock/profile2?symbol="+encodeURIComponent(sym),86400));},
    numeros:function(sym){return suave(fh("stock/metric?metric=all&symbol="+encodeURIComponent(sym),3600));},
    analistas:function(sym){return suave(fh("stock/recommendation?symbol="+encodeURIComponent(sym),3600));},
    buscar:function(q){return suave(fh("search?q="+encodeURIComponent(q),3600));},
    // Próxima fecha de resultados de una empresa en los próximos días.
    resultados:function(sym,dias){
      var hoy=new Date(),hasta=new Date(Date.now()+(dias||45)*864e5);
      return suave(fh("calendar/earnings?from="+iso(hoy)+"&to="+iso(hasta)+"&symbol="+encodeURIComponent(sym),21600)).then(function(r){
        var l=r&&r.earningsCalendar||[];
        return l.filter(function(e){return e.epsActual==null;}).sort(function(a,b){return a.date<b.date?-1:1;})[0]||null;
      });
    },
    // Sugerencias de búsqueda para un <datalist>, sin repetir peticiones mientras se escribe.
    sugerir:function(input,lista){
      var t=null;
      input.addEventListener("input",function(){
        clearTimeout(t);var q=input.value.trim();
        if(!q||!clave())return;
        t=setTimeout(function(){
          window.COT.buscar(q).then(function(r){
            if(!r||!r.result)return;
            var ok=["Common Stock","ADR","ETP","ETF","REIT"];
            lista.innerHTML=r.result.filter(function(x){return ok.indexOf(x.type)>-1||!x.type;})
              .sort(function(a,b){return (a.symbol.indexOf(".")>-1)-(b.symbol.indexOf(".")>-1);}).slice(0,10)
              .map(function(x){return '<option value="'+String(x.symbol).replace(/"/g,"")+'">'+String(x.description).replace(/</g,"")+'</option>';}).join("");
          });
        },300);
      });
    }
  };
})();
