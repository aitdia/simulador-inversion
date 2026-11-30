// Mis inversiones: tu cartera contra el S&P 500.
// Cada compra o venta tuya se copia en el S&P 500 (SPY): el mismo dinero, el mismo día y la misma comisión.
// Así se ve si elegir empresas te está saliendo mejor o peor que lo más sencillo.
// Usa los cierres diarios de bot/web/precios.js (Yahoo Finance, con dividendos), que el bot actualiza cada día.
(function(){
  "use strict";
  var $=function(id){return document.getElementById(id);};
  var I=window.INV,P=window.PRECIOS;

  function esc(s){return I.esc(s);}
  function e0(x){return I.eur0.format(x);}
  function e2(x){return I.eur.format(x);}
  function cls(x){return x>0.005?"up":x<-0.005?"down":"";}
  function signo(x){return (x>0?"+":"")+e2(x);}

  // Índice del último día de bolsa en o antes de esa fecha.
  function dia(fecha){
    var f=P.fechas,lo=0,hi=f.length-1,r=0;
    if(fecha<f[0])return 0;
    while(lo<=hi){var m=(lo+hi)>>1;if(f[m]<=fecha){r=m;lo=m+1;}else hi=m-1;}
    return r;
  }
  function eurusd(i){for(var j=i;j>=0;j--)if(P.eurusd[j])return P.eurusd[j];return null;}
  function precioEur(id,i){
    var s=P.series[id];if(!s)return null;
    for(var j=i;j>=0;j--)if(s[j]!=null){var fx=eurusd(i);return fx?s[j]/fx:null;}
    return null;
  }

  // Recorre tus operaciones y las copia en el S&P 500. Devuelve la curva diaria y el detalle por empresa.
  function calcular(){
    if(!P||!P.series||!P.series.SPY)return {error:"sin datos"};
    var ops=I.ops.filter(function(o){return I.factor(o)!==null&&o.acciones>0;}).slice().sort(function(a,b){
      if(a.fecha!==b.fecha)return a.fecha<b.fecha?-1:1;return a.tipo==="compra"?-1:1;});
    if(!ops.length)return {error:"sin operaciones"};
    var i0=dia(ops[0].fecha),fin=P.fechas.length-1;
    var acc={},fijo={},emp={},spy=0,neto=0,curva=[],k=0,por={};
    function grupo(o){
      var c=I.clave(o);
      if(!por[c])por[c]={nombre:I.nombre(o),entra:0,sale:0,spy:0,acc:0,emp:o.emp};
      return por[c];
    }
    function valorHoldings(i){
      var v=0,sinSerie=false;
      Object.keys(acc).forEach(function(c){
        if(acc[c]<1e-9)return;
        var p=precioEur(emp[c],i);
        if(p===null){p=fijo[c];sinSerie=true;}
        v+=acc[c]*p;
      });
      return {v:v,sinSerie:sinSerie};
    }
    var sinSerie=false;
    for(var i=i0;i<=fin;i++){
      while(k<ops.length&&dia(ops[k].fecha)<=i){
        var o=ops[k],f=I.factor(o),c=I.clave(o),g=grupo(o);
        var spyEur=precioEur("SPY",i);
        emp[c]=o.emp;fijo[c]=(o.importe/o.acciones)*f;
        var dinero=o.importe*f,com=o.comision*f;
        if(o.tipo==="compra"){
          acc[c]=(acc[c]||0)+o.acciones;neto+=dinero+com;
          spy+=dinero/spyEur;g.spy+=dinero/spyEur;g.entra+=dinero+com;g.acc+=o.acciones;
        }else{
          acc[c]=(acc[c]||0)-o.acciones;neto-=dinero-com;
          spy-=dinero/spyEur;g.spy-=dinero/spyEur;g.sale+=dinero-com;g.acc-=o.acciones;
        }
        k++;
      }
      var h=valorHoldings(i);if(h.sinSerie)sinSerie=true;
      curva.push([P.fechas[i],h.v,spy*precioEur("SPY",i),neto]);
    }
    var ultimo=curva[curva.length-1];
    var detalle=Object.keys(por).map(function(c){
      var g=por[c],p=precioEur(g.emp,fin);if(p===null)p=fijo[c];
      var vale=Math.max(0,g.acc)*p,valeSpy=g.spy*precioEur("SPY",fin);
      return {nombre:g.nombre,entra:g.entra,sale:g.sale,vale:vale,valeSpy:valeSpy,
        tuyo:vale+g.sale-g.entra,conSpy:valeSpy+g.sale-g.entra,serie:!!P.series[g.emp]};
    }).sort(function(a,b){return (b.tuyo-b.conSpy)-(a.tuyo-a.conSpy);});
    return {curva:curva,cartera:ultimo[1],spy:ultimo[2],neto:ultimo[3],fecha:ultimo[0],detalle:detalle,sinSerie:sinSerie};
  }

  function grafico(g,c){
    if(c.length<2){g.innerHTML='<p class="small muted">La gráfica sale cuando haya al menos dos días de bolsa desde tu primera compra.</p>';return;}
    var W=640,H=230,PT=10,PB=6,min=Infinity,max=-Infinity;
    c.forEach(function(p){[p[1],p[2],p[3]].forEach(function(y){min=Math.min(min,y);max=Math.max(max,y);});});
    var pad=(max-min)*0.08||10;min-=pad;max+=pad;
    function X(i){return W*i/(c.length-1);}function Y(y){return PT+(H-PT-PB)*(1-(y-min)/(max-min));}
    function linea(k,esc){return c.map(function(p,i){
      if(esc&&i)return "H"+X(i).toFixed(1)+"V"+Y(p[k]).toFixed(1);
      return (i?"L":"M")+X(i).toFixed(1)+","+Y(p[k]).toFixed(1);}).join("");}
    g.innerHTML='<svg viewBox="0 0 '+W+' '+H+'" preserveAspectRatio="none" aria-hidden="true">'+
      '<path d="'+linea(3,true)+'" class="g-base" fill="none"/><path d="'+linea(2)+'" class="g-spy"/><path d="'+linea(1)+'" class="g-bot"/></svg>'+
      '<div class="bt-ejes small muted"><span>'+I.fechaEs(c[0][0])+'</span><span>'+I.fechaEs(c[c.length-1][0])+'</span></div>';
    var u=c[c.length-1];
    g.setAttribute("aria-label","Tu cartera "+e0(u[1])+"; lo mismo en el S&P 500 "+e0(u[2])+"; has puesto "+e0(u[3]));
  }

  function pintar(){
    var r=calcular(),facts=$("pi-facts");
    $("pi-leyenda").hidden=!!r.error;$("pi-tabla").innerHTML="";
    if(r.error){
      facts.innerHTML="";$("pi-grafico").innerHTML="";
      $("pi-nota").textContent=r.error==="sin datos"?"Faltan los precios diarios del S&P 500 (los genera el bot cada noche).":"Cuando apuntes tu primera compra, aquí verás si te va mejor o peor que el S&P 500.";
      return;
    }
    var dif=r.cartera-r.spy,difPc=r.spy?dif/r.spy:0;
    facts.innerHTML=
      '<div class="fact"><span>Tu cartera vale</span><b>'+e2(r.cartera)+'</b><span class="'+cls(r.cartera-r.neto)+'">'+signo(r.cartera-r.neto)+' sobre lo que has puesto</span></div>'+
      '<div class="fact"><span>Con el S&amp;P 500 valdría</span><b>'+e2(r.spy)+'</b><span class="'+cls(r.spy-r.neto)+'">'+signo(r.spy-r.neto)+' sobre lo que has puesto</span></div>'+
      '<div class="fact destaca"><span>Diferencia</span><b class="'+cls(dif)+'">'+signo(dif)+'</b><span>'+(Math.abs(dif)<0.5?"vais igual":dif>0?"vas <b class=\"up\">por delante</b> del índice ("+I.pct(difPc*100)+")":"vas <b class=\"down\">por detrás</b> del índice ("+I.pct(difPc*100)+")")+'</span></div>'+
      '<div class="fact"><span>Has puesto (neto)</span><b>'+e2(r.neto)+'</b><span>compras menos lo que has sacado vendiendo</span></div>';
    grafico($("pi-grafico"),r.curva);
    if(r.detalle.length>1||r.detalle.some(function(d){return d.sale>0;})){
      $("pi-tabla").innerHTML='<h3 class="sub">Empresa por empresa</h3><div class="scroll"><table class="tabla-x"><thead><tr><th>Empresa</th><th>Tu resultado</th><th>Con el S&amp;P 500</th><th>¿Le gana?</th></tr></thead><tbody>'+
        r.detalle.map(function(d){var x=d.tuyo-d.conSpy;
          return '<tr><td>'+esc(d.nombre)+(d.serie?'':' <span class="small muted">(sin precios diarios)</span>')+'</td><td class="num '+cls(d.tuyo)+'">'+signo(d.tuyo)+'</td><td class="num '+cls(d.conSpy)+'">'+signo(d.conSpy)+'</td><td class="num '+cls(x)+'">'+(Math.abs(x)<0.5?"igual":(x>0?"sí, ":"no, ")+signo(x))+'</td></tr>';}).join("")+
        '</tbody></table></div>';
    }
    $("pi-nota").textContent="Precios al cierre del "+I.fechaEs(r.fecha)+" (Yahoo Finance, con dividendos), pasados a euros con el cambio de cada día. Por eso puede no coincidir al céntimo con «Lo que tienes», que usa el precio que pones tú o el de ahora."+
      (r.sinSerie?" Las empresas que no están en la lista de la web se valoran al precio de tu última operación.":"")+
      " Unas semanas o meses dicen poco: lo que cuenta es cómo va a varios años.";
  }

  window.INDICE={calcular:calcular};
  I.alCambiar(pintar);
  pintar();
})();
