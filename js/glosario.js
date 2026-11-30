// Glosario: explica las palabras de inversión.
// 1) Pestaña Glosario con todas las palabras y un buscador.
// 2) En el resto de la web, la primera vez que sale cada palabra en una pestaña se subraya con puntos
//    y al pasar el ratón (o tocarla en el móvil) sale su explicación.
(function(){
  "use strict";
  var $=function(id){return document.getElementById(id);};
  // [clave, palabra, formas en que aparece en la web, explicación]
  var G=[
    ["accion","Acción",["acci(?:ón|ones)"],"Un trocito de una empresa. Si tienes acciones eres dueño de una parte muy pequeña: ganas si la empresa vale más y puedes cobrar dividendos."],
    ["adr","ADR",["ADRs?"],"Forma de comprar en la bolsa de EE. UU., en dólares, acciones de una empresa de otro país (como Sony o Alibaba)."],
    ["alcista","Mercado alcista",["mercado alcista","alcista"],"Época en que la bolsa va subiendo. El bot lo mira así: el S&P 500 está por encima de su media de los últimos 200 días."],
    ["bajista","Mercado bajista",["mercado bajista","bajista"],"Época en que la bolsa va bajando o está floja. Para el bot: el S&P 500 está por debajo de su media de 200 días."],
    ["analistas","Analistas",["analistas?"],"Expertos de bancos y agencias que estudian una empresa y dicen si comprar, mantener o vender, y a qué precio creen que llegará. Se equivocan a menudo."],
    ["beta","Beta",["beta"],"Cuánto se mueve una acción comparada con la bolsa. 1 = igual que la bolsa; 2 = el doble (más riesgo); 0,5 = la mitad."],
    ["bpa","Beneficio por acción",["beneficio por acción","BPA","EPS"],"Lo que gana la empresa en un año dividido entre todas sus acciones. Si sube con los años, buena señal."],
    ["broker","Bróker",["brókers?","broker"],"La app o empresa a través de la que compras y vendes acciones: Revolut, Trade Republic, MyInvestor…"],
    ["capitalizacion","Capitalización",["capitalización","tamaño de la empresa"],"Lo que vale una empresa en bolsa: el precio de una acción por el número de acciones que tiene."],
    ["comision","Comisión",["comisión","comisiones"],"Lo que te cobra el bróker por cada compra o venta. Con poco dinero pesa mucho: 1 € sobre 50 € ya es un 2 %."],
    ["consenso","Consenso",["consenso"],"La opinión media de todos los analistas que siguen una empresa (compra fuerte, compra, mantener, venta…)."],
    ["cotizar","Cotizar",["cotiza","cotizan","cotización"],"Estar en bolsa y tener un precio que cambia cada momento según lo que la gente compra y vende."],
    ["diversificar","Diversificar",["diversificar","diversificación","reparte el riesgo","repartir el riesgo"],"No poner todo el dinero en una sola cosa. Si una empresa se hunde, las demás amortiguan el golpe."],
    ["dividendo","Dividendo",["dividendos?"],"Parte de los beneficios que una empresa reparte en dinero a sus accionistas, normalmente cada 3 o 6 meses."],
    ["dosmeses","Regla de los dos meses",["regla de los dos meses"],"Si vendes con pérdidas y has comprado la misma acción en los dos meses de antes o de después, Hacienda no te deja restar esa pérdida todavía."],
    ["etf","ETF / fondo indexado",["ETFs?","fondos? indexados?","fondo"],"Un fondo que compra de golpe muchas empresas (por ejemplo, las 500 del S&P 500) y cotiza como una acción. Es la forma más sencilla de diversificar."],
    ["fifo","FIFO",["FIFO"],"«Lo primero que entra es lo primero que sale». Al vender, Hacienda cuenta que vendes primero las acciones que compraste antes."],
    ["ganancia","Ganancia patrimonial",["ganancia patrimonial","ganancias patrimoniales","plusvalía","plusvalías"],"Lo que ganas al vender por encima de lo que te costó. Se declara en la renta y paga entre un 19 % y un 30 %."],
    ["indice","Índice",["índices?"],"Una lista de empresas que sirve para medir cómo va la bolsa. El S&P 500 es el índice de las 500 mayores empresas de EE. UU."],
    ["interescompuesto","Interés compuesto",["interés compuesto"],"Ganar sobre lo que ya has ganado. Un 7 % al año duplica el dinero en unos 10 años; por eso cuanto antes empieces, mejor."],
    ["maximo52","Máximo y mínimo del año",["52 semanas","máximo de 52","mínimo de 52"],"El precio más alto y el más bajo de la acción en el último año. Sirve para ver si ahora está cerca de su techo o de su suelo."],
    ["margen","Margen de beneficio",["margen de beneficio","margen"],"De cada 100 que vende la empresa, cuánto le queda de beneficio después de pagar todo."],
    ["media200","Media de 200 días",["media de 200 días","media de 200","media de 50 días","media de 50","medias móviles","media móvil"],"El precio medio de los últimos 200 (o 50) días. Si el precio de hoy está por encima, la tendencia es buena; si está por debajo, floja."],
    ["opv","Salida a bolsa",["salida a bolsa","salió a bolsa","OPV","IPO"],"El día en que una empresa empieza a cotizar y cualquiera puede comprar sus acciones. Los primeros meses suelen moverse muchísimo."],
    ["peorcaida","Peor caída",["peor caída"],"Lo máximo que ha llegado a bajar desde un máximo hasta el fondo. Te dice cuánto podrías ver caer tu dinero en un mal momento."],
    ["per","PER",["PER"],"Precio de la acción dividido entre lo que gana por acción en un año. Un PER de 25 = pagas 25 años de beneficios. Alto suele significar que se espera mucho crecimiento (o que está cara)."],
    ["potencial","Potencial",["potencial"],"Cuánto tendría que subir la acción para llegar al precio objetivo de los analistas. No es una promesa."],
    ["preciobjetivo","Precio objetivo",["precio objetivo","precios objetivo","objetivo medio"],"El precio al que un analista cree que llegará la acción en unos 12 meses."],
    ["rentabilidad","Rentabilidad",["rentabilidad","rentabilidades","rinde"],"Lo que gana (o pierde) una inversión en %. Un +10 % al año significa que 100 € pasan a 110 €."],
    ["resultados","Resultados trimestrales",["resultados trimestrales","presenta resultados","presentan resultados","próximos resultados","resultados"],"Las cuentas que publica cada empresa cada 3 meses: cuánto ha vendido y ganado. Ese día el precio puede saltar mucho."],
    ["roe","ROE",["ROE"],"Lo que gana la empresa al año comparado con el dinero de sus accionistas. Por encima de un 15 % se considera bueno."],
    ["rsi","RSI",["RSI"],"Indicador de 0 a 100 que mide si una acción ha subido o bajado muy deprisa. Por debajo de 30 se dice «sobrevendida»; por encima de 70, «sobrecomprada»."],
    ["sp500","S&P 500",["S&P 500","SPY"],"Índice con las 500 mayores empresas de EE. UU. Se compra con un fondo (como el SPY). A largo plazo ha dado de media un 7-10 % al año, y es con lo que se comparan la web y el bot."],
    ["sector","Sector",["sector(?:es)?"],"El tipo de negocio de la empresa: tecnología, bancos, salud, energía… Tener empresas de sectores distintos reparte el riesgo."],
    ["tipocambio","Tipo de cambio",["tipo de cambio","cambio del BCE","cambio oficial"],"Cuántos euros vale un dólar ese día. Si compras en dólares, ganas o pierdes también según suba o baje el dólar."],
    ["volatilidad","Volatilidad",["volatilidad","sube y baja"],"Cuánto sube y baja un precio. Más volatilidad = más riesgo, aunque también más posibilidad de ganar."]
  ];
  var POR={};G.forEach(function(g){POR[g[0]]=g;});
  var esc=function(s){return String(s).replace(/[&<>"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});};
  function re(f){return f;}   // las formas ya están escritas como expresiones (acciones? = acción o acciones)

  // Todas las formas, las más largas primero, y a qué palabra corresponde cada una.
  var formas=[];G.forEach(function(g){g[2].forEach(function(f){formas.push({f:f,k:g[0]});});});
  formas.sort(function(a,b){return b.f.length-a.f.length;});
  var sensible={PER:1,ROE:1,RSI:1,FIFO:1,ETF:1,"ETFs?":1,ADR:1,"ADRs?":1,EPS:1,BPA:1,OPV:1,IPO:1,SPY:1};
  // Una expresión por forma; las siglas solo en mayúsculas.
  var REGS=formas.map(function(x){
    var p=re(x.f);
    try{return {k:x.k,r:new RegExp("(?<![\\p{L}\\p{N}])("+p+")(?![\\p{L}\\p{N}])",sensible[x.f]?"u":"iu")};}
    catch(e){return {k:x.k,r:new RegExp("\\b("+p+")\\b",sensible[x.f]?"":"i")};}
  });

  var SALTAR={A:1,BUTTON:1,INPUT:1,SELECT:1,TEXTAREA:1,OPTION:1,H1:1,H2:1,H3:1,LABEL:1,SCRIPT:1,STYLE:1,SVG:1,DATALIST:1,DIALOG:0,SUMMARY:1,B:0};
  function saltar(n){
    for(var e=n.parentNode;e&&e!==document.body;e=e.parentNode){
      if(e.nodeType!==1)continue;
      if(SALTAR[e.tagName]||e.classList.contains("g")||e.classList.contains("no-g")||e.tagName.toLowerCase()==="svg")return true;
      if(e.classList.contains("view"))return false;
    }
    return false;
  }
  function marcar(vista){
    if(!vista||vista.hidden||vista.id==="v-glosario")return;
    var hechas={};
    [].forEach.call(vista.querySelectorAll(".g"),function(g){hechas[g.dataset.g]=1;});
    var w=document.createTreeWalker(vista,NodeFilter.SHOW_TEXT,null),nodos=[],n;
    while((n=w.nextNode()))if(n.nodeValue.trim().length>2&&!saltar(n))nodos.push(n);
    nodos.forEach(function(nodo){
      var texto=nodo.nodeValue,mejor=null;
      REGS.forEach(function(x){
        if(hechas[x.k])return;
        var m=x.r.exec(texto);
        if(m&&(!mejor||m.index<mejor.i||(m.index===mejor.i&&m[0].length>mejor.t.length)))mejor={i:m.index,t:m[0],k:x.k};
      });
      if(!mejor)return;
      hechas[mejor.k]=1;
      var antes=texto.slice(0,mejor.i),despues=texto.slice(mejor.i+mejor.t.length);
      var s=document.createElement("span");s.className="g";s.tabIndex=0;s.dataset.g=mejor.k;s.textContent=mejor.t;
      s.setAttribute("aria-describedby","g-pop");
      var p=nodo.parentNode;
      if(antes)p.insertBefore(document.createTextNode(antes),nodo);
      p.insertBefore(s,nodo);
      nodo.nodeValue=despues;
    });
  }

  // Repasa la pestaña visible cuando cambia su contenido (sin hacerlo en cada letra).
  var t=null,obs;
  function repasar(){
    clearTimeout(t);
    t=setTimeout(function(){
      var v=document.querySelector(".view:not([hidden])");
      obs.disconnect();
      try{marcar(v);}catch(e){}
      obs.observe(document.querySelector(".wrap"),{childList:true,subtree:true,characterData:true});
    },400);
  }
  obs=new MutationObserver(repasar);
  obs.observe(document.querySelector(".wrap"),{childList:true,subtree:true,characterData:true});
  window.addEventListener("hashchange",repasar);

  // ---------- Explicación flotante ----------
  var pop=$("g-pop"),activo=null;
  function mostrar(el){
    var g=POR[el.dataset.g];if(!g)return;
    activo=el;
    pop.innerHTML='<b>'+esc(g[1])+'</b><span>'+esc(g[3])+'</span><a href="#glosario" class="small">Ver el glosario</a>';
    pop.hidden=false;
    var r=el.getBoundingClientRect(),w=Math.min(300,window.innerWidth-20);
    pop.style.width=w+"px";
    var x=Math.max(10,Math.min(window.innerWidth-w-10,r.left+r.width/2-w/2));
    var arriba=r.top>pop.offsetHeight+16;
    pop.style.left=x+"px";
    pop.style.top=(arriba?r.top-pop.offsetHeight-8:r.bottom+8)+"px";
  }
  function ocultar(){pop.hidden=true;activo=null;}
  document.addEventListener("mouseover",function(e){var g=e.target.closest&&e.target.closest(".g");if(g)mostrar(g);else if(activo&&!pop.contains(e.target))ocultar();});
  document.addEventListener("focusin",function(e){var g=e.target.closest&&e.target.closest(".g");if(g)mostrar(g);});
  document.addEventListener("focusout",function(e){if(e.target.classList&&e.target.classList.contains("g"))setTimeout(function(){if(!pop.contains(document.activeElement))ocultar();},100);});
  document.addEventListener("click",function(e){
    var g=e.target.closest(".g");
    if(g){e.preventDefault();if(activo===g)ocultar();else mostrar(g);return;}
    if(!pop.contains(e.target))ocultar();
    else if(e.target.closest("a")){var k=activo&&activo.dataset.g;ocultar();if(k)setTimeout(function(){abrirTermino(k);},50);}
  });
  document.addEventListener("keydown",function(e){if(e.key==="Escape")ocultar();});
  window.addEventListener("scroll",function(){if(activo)ocultar();},{passive:true});

  // ---------- Pestaña Glosario ----------
  function quitarTildes(s){return s.normalize("NFD").replace(/[̀-ͯ]/g,"").toLowerCase();}
  function lista(){
    var q=quitarTildes($("gl-q").value.trim());
    var l=G.slice().sort(function(a,b){return a[1].localeCompare(b[1],"es");}).filter(function(g){
      return !q||quitarTildes(g[1]+" "+g[3]+" "+g[2].join(" ")).indexOf(q)>-1;});
    $("gl-lista").innerHTML=l.length?l.map(function(g){return '<div class="gl-item" id="gl-'+g[0]+'"><dt>'+esc(g[1])+'</dt><dd>'+esc(g[3])+'</dd></div>';}).join(""):'<p class="muted">No encuentro esa palabra. Pregúntamela y la añado.</p>';
  }
  function abrirTermino(k){
    $("gl-q").value="";lista();
    var el=$("gl-"+k);if(el){el.classList.add("resalta");el.scrollIntoView({block:"center"});setTimeout(function(){el.classList.remove("resalta");},2000);}
  }
  $("gl-q").addEventListener("input",lista);
  lista();
  window.GLOSARIO={terminos:G};
})();
