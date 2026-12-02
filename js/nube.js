// Cuenta y sincronización entre móvil y ordenador con Supabase.
// Tus datos se guardan como siempre en este navegador y, si entras con tu cuenta, también en tu
// base de datos de Supabase: al abrir la web en otro sitio se bajan solos.
// La tabla solo deja leer y escribir a su dueño (reglas RLS), así que nadie más ve tus datos.
// Va al principio de la página para enterarse de todo lo que se guarda.
(function(){
  "use strict";
  // Datos públicos del proyecto de Supabase (se pueden ver sin problema; la clave secreta NO va aquí).
  var CONFIG={url:"https://fgqnqzrrfyvrmtpwhclj.supabase.co",clave:"sb_publishable_HztMQLMz9LWbuGJcyxLN1A_gmE6cQ13",tabla:"inversion_datos"};
  var CLAVES=["simulador-compras","simulador-precios","simulador-ajustes","simulador-objetivos","simulador-cartera",
    "simulador-inv","simulador-seguimiento","buscar-recientes"];
  var META="nube-meta";
  var listo=!!(CONFIG.url&&CONFIG.clave);
  var sb=null,usuario=null,estado="",temp=null,aplicando=false,subiendo=false,ultimaBajada=0;
  var oyentes=[],ultimaCopia=null;

  var raw={get:Storage.prototype.getItem,set:Storage.prototype.setItem,del:Storage.prototype.removeItem};
  function leerMeta(){try{return JSON.parse(raw.get.call(localStorage,META)||"{}")||{};}catch(e){return {};}}
  function guardarMeta(m){try{raw.set.call(localStorage,META,JSON.stringify(m));}catch(e){}}

  // Cada vez que la web guarda algo que se sincroniza, se apunta como pendiente de subir.
  Storage.prototype.setItem=function(k,v){
    raw.set.call(this,k,v);
    if(this===localStorage&&!aplicando&&CLAVES.indexOf(k)>-1)cambioLocal();
  };
  Storage.prototype.removeItem=function(k){
    raw.del.call(this,k);
    if(this===localStorage&&!aplicando&&CLAVES.indexOf(k)>-1)cambioLocal();
  };
  function cambioLocal(){
    var m=leerMeta();m.sucio=true;guardarMeta(m);
    if(usuario){clearTimeout(temp);temp=setTimeout(subir,1500);ponerEstado("sube");}
  }

  function cuenta(d){try{var o=JSON.parse((d||{})["simulador-compras"]||"[]");return Array.isArray(o)?o.length:0;}catch(e){return 0;}}
  function local(){var d={};CLAVES.forEach(function(k){var v=raw.get.call(localStorage,k);if(v!==null)d[k]=v;});return d;}
  // ¿Hay algo apuntado a mano (operaciones, seguimiento, repartos)?
  function hayDatos(d){
    return ["simulador-compras","simulador-seguimiento","simulador-cartera","simulador-objetivos"].some(function(k){
      try{var o=JSON.parse(d[k]||"[]");return Array.isArray(o)&&o.length>0;}catch(e){return false;}});
  }
  function iguales(a,b){return CLAVES.every(function(k){return (a[k]||null)===(b[k]||null);});}
  function aplicar(d){
    // Copia de lo que había en este dispositivo antes de cambiarlo, por si hiciera falta recuperarlo.
    try{raw.set.call(localStorage,"nube-copia-anterior",JSON.stringify({fecha:new Date().toISOString(),datos:local()}));}catch(e){}
    aplicando=true;
    try{CLAVES.forEach(function(k){if(d[k]!=null)raw.set.call(localStorage,k,d[k]);else raw.del.call(localStorage,k);});}
    finally{aplicando=false;}
  }

  // Junta dos copias: todas las operaciones de las dos (sin repetir), el precio más reciente
  // de cada empresa y todas las acciones seguidas. Lo demás, de la nube.
  function juntar(nube,aqui){
    var r={};CLAVES.forEach(function(k){r[k]=nube[k]!=null?nube[k]:aqui[k];});
    var j=function(s,def){try{var x=JSON.parse(s);return x==null?def:x;}catch(e){return def;}};
    var opsN=j(nube["simulador-compras"],[]),opsA=j(aqui["simulador-compras"],[]),ids={};
    opsN.forEach(function(o){ids[o.id]=1;});
    r["simulador-compras"]=JSON.stringify(opsN.concat(opsA.filter(function(o){return !ids[o.id];})));
    var pN=j(nube["simulador-precios"],{}),pA=j(aqui["simulador-precios"],{});
    Object.keys(pA).forEach(function(k){if(!pN[k]||(pA[k].fecha||"")>(pN[k].fecha||""))pN[k]=pA[k];});
    r["simulador-precios"]=JSON.stringify(pN);
    var sN=j(nube["simulador-seguimiento"],[]),sA=j(aqui["simulador-seguimiento"],[]),ss={};
    sN.forEach(function(x){ss[x.sym]=1;});
    r["simulador-seguimiento"]=JSON.stringify(sN.concat(sA.filter(function(x){return !ss[x.sym];})));
    ["simulador-cartera","simulador-objetivos"].forEach(function(k){if(!j(nube[k],[]).length&&aqui[k])r[k]=aqui[k];});
    var rN=j(nube["buscar-recientes"],[]);j(aqui["buscar-recientes"],[]).forEach(function(x){if(rN.indexOf(x)<0)rN.push(x);});
    r["buscar-recientes"]=JSON.stringify(rN.slice(0,8));
    var aN=j(nube["simulador-ajustes"],{}),aA=j(aqui["simulador-ajustes"],{});
    if(!aN.clave&&aA.clave)aN.clave=aA.clave;
    r["simulador-ajustes"]=JSON.stringify(aN);
    return r;
  }

  // Junta cambios hechos en los dos sitios desde la última sincronización (base):
  // lo que solo ha cambiado en un lado se queda; si cambió en los dos, se mezcla elemento a elemento
  // (una operación borrada en un lado se queda borrada).
  function fusion(base,nube,aqui){
    var r={};
    CLAVES.forEach(function(k){
      var b=base[k]==null?null:base[k],n=nube[k]==null?null:nube[k],a=aqui[k]==null?null:aqui[k];
      if(a===b||a===n)r[k]=n;else if(n===b)r[k]=a;else r[k]=mezclar(k,b,n,a);
      if(r[k]===null)delete r[k];
    });
    return r;
  }
  function mezclar(k,b,n,a){
    var j=function(s,def){try{var x=JSON.parse(s);return x==null?def:x;}catch(e){return def;}};
    var lista={"simulador-compras":"id","simulador-seguimiento":"sym"}[k];
    if(lista){
      var B=j(b,[]),N=j(n,[]),A=j(a,[]),mapa=function(l){var m={};l.forEach(function(x){if(x&&x[lista]!=null)m[x[lista]]=x;});return m;};
      var mb=mapa(B),mn=mapa(N),ma=mapa(A),orden=[],visto={};
      N.concat(A).forEach(function(x){var id=x&&x[lista];if(id!=null&&!visto[id]){visto[id]=1;orden.push(id);}});
      return JSON.stringify(orden.map(function(id){
        var enB=id in mb,enN=id in mn,enA=id in ma,sb_=JSON.stringify(mb[id]);
        if(enB&&(!enN||!enA))return null;                        // borrada en un lado
        if(enN&&enA)return JSON.stringify(ma[id])!==sb_&&JSON.stringify(mn[id])===sb_?ma[id]:mn[id];
        return enN?mn[id]:ma[id];
      }).filter(Boolean));
    }
    if(k==="simulador-precios"||k==="simulador-ajustes"){
      var on=j(n,{}),oa=j(a,{}),ob=j(b,{});
      Object.keys(oa).forEach(function(c){
        if(JSON.stringify(oa[c])===JSON.stringify(ob[c]))return;
        if(k==="simulador-precios"&&on[c]&&(on[c].fecha||"")>(oa[c].fecha||""))return;
        on[c]=oa[c];
      });
      return JSON.stringify(on);
    }
    return n;
  }

  // ---------- Subir y bajar ----------
  // Antes de subir mira si otro dispositivo ha subido algo mientras tanto: si es así, primero junta.
  function sinCopia(d){var x={};CLAVES.forEach(function(k){if(d&&d[k]!=null)x[k]=d[k];});return x;}
  function subir(){
    if(!usuario||subiendo)return Promise.resolve();
    subiendo=true;
    var t=CONFIG.tabla,m0=leerMeta();
    return sb.from(t).select("datos,actualizado").eq("user_id",usuario.id).maybeSingle().then(function(r){
      if(r.error)throw r.error;
      if(r.data&&m0.version&&r.data.actualizado!==m0.version){subiendo=false;return bajar(true);}
      var enviado=local(),remoto=r.data&&r.data.datos||{};
      // Seguridad: si en la cuenta hay operaciones y aquí no, y este dispositivo nunca las tuvo, no se pisa la cuenta.
      if(cuenta(remoto)>0&&cuenta(enviado)===0&&!(m0.base&&cuenta(m0.base)>0)){
        subiendo=false;ponerEstado("ok");return usarNube(sinCopia(remoto),r.data.actualizado);
      }
      // Copia de la última versión con operaciones, por si hiciera falta volver atrás.
      var copia=cuenta(remoto)>0?{fecha:r.data.actualizado,datos:sinCopia(remoto)}:remoto.__copia||null;
      var fila=Object.assign({},enviado);if(copia)fila.__copia=copia;
      var ahora=new Date().toISOString();
      return sb.from(t).upsert({user_id:usuario.id,datos:fila,actualizado:ahora}).select("actualizado").single().then(function(r2){
        if(r2.error)throw r2.error;
        var m=leerMeta();m.version=r2.data.actualizado;m.sucio=!iguales(enviado,local());m.subido=Date.now();m.base=enviado;guardarMeta(m);
        ponerEstado(m.sucio?"sube":"ok");subiendo=false;
        if(m.sucio){clearTimeout(temp);temp=setTimeout(subir,1500);}
      });
    }).catch(function(e){subiendo=false;ponerEstado("error",e&&e.message);});
  }
  function bajar(forzar){
    if(!usuario)return Promise.resolve();
    if(!forzar&&Date.now()-ultimaBajada<20000)return Promise.resolve();
    ultimaBajada=Date.now();
    return sb.from(CONFIG.tabla).select("datos,actualizado").eq("user_id",usuario.id).maybeSingle().then(function(r){
      if(r.error)throw r.error;
      var m=leerMeta(),aqui=local();
      if(!r.data){return hayDatos(aqui)?subir():ponerEstado("ok");}   // primera vez: sube lo de este dispositivo (si hay algo)
      var nube=sinCopia(r.data.datos||{});
      ultimaCopia=(r.data.datos||{}).__copia||null;
      if(r.data.actualizado===m.version){return m.sucio?subir():ponerEstado("ok");}
      if(iguales(nube,aqui)){m.version=r.data.actualizado;m.sucio=false;m.base=nube;guardarMeta(m);return ponerEstado("ok");}
      if(!m.base&&hayDatos(aqui)){                                    // primera vez en este dispositivo y ya tenía datos suyos
        if(!hayDatos(nube))return subir();
        preguntar(nube,aqui,r.data.actualizado);return;
      }
      if(!m.sucio||!hayDatos(aqui)){return usarNube(nube,r.data.actualizado);}
      if(!m.base){                                                     // primera vez en este dispositivo
        if(!hayDatos(nube))return subir();
        preguntar(nube,aqui,r.data.actualizado);return;                // y datos distintos en los dos sitios
      }
      var junto=fusion(m.base,nube,aqui);                              // cambios en los dos sitios desde la última vez
      aplicar(junto);m.sucio=true;m.version=r.data.actualizado;guardarMeta(m);
      return subir().then(function(){if(!iguales(junto,aqui))location.reload();});
    }).catch(function(e){ponerEstado("error",e&&e.message);});
  }
  function usarNube(nube,version){
    var cambia=!iguales(nube,local());
    aplicar(nube);var m=leerMeta();m.version=version;m.sucio=false;m.base=nube;guardarMeta(m);
    ponerEstado("ok");
    if(cambia)location.reload();
  }
  function preguntar(nube,aqui,version){
    var n=function(d){try{return JSON.parse(d["simulador-compras"]||"[]").length+" operaciones, "+JSON.parse(d["simulador-seguimiento"]||"[]").length+" en seguimiento";}catch(e){return "?";}};
    abrir();
    pintar('<p>Hay datos distintos en este dispositivo ('+n(aqui)+') y en tu cuenta ('+n(nube)+'). ¿Qué hago?</p>'+
      '<div class="elegir">'+
      '<button type="button" class="btn" data-elegir="juntar">Juntar los dos (recomendado)<br><span class="small">Se quedan todas las operaciones, sin repetir.</span></button>'+
      '<button type="button" class="btn sec" data-elegir="nube">Quedarme con los de mi cuenta</button>'+
      '<button type="button" class="btn sec" data-elegir="aqui">Quedarme con los de este dispositivo</button></div>');
    cuerpo().onclick=function(e){
      var b=e.target.closest("[data-elegir]");if(!b)return;
      var x=b.dataset.elegir;
      if(x==="aqui"){var m1=leerMeta();m1.version=version;guardarMeta(m1);subir().then(function(){cerrar();});return;}
      if(x==="nube"){usarNube(nube,version);return;}
      aplicar(juntar(nube,aqui));var m=leerMeta();m.sucio=true;m.version=version;guardarMeta(m);
      subir().then(function(){location.reload();});
    };
  }

  // ---------- Botón y ventana de la cuenta ----------
  var $=function(id){return document.getElementById(id);};
  function cuerpo(){return $("cu-cuerpo");}
  function pintar(h){cuerpo().innerHTML=h;cuerpo().onclick=null;}
  function abrir(){var d=$("cuenta-dlg");if(!d.open)d.showModal();}
  function cerrar(){var d=$("cuenta-dlg");if(d.open)d.close();}
  function esc(s){return String(s==null?"":s).replace(/[&<>"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});}
  function nombre(){return usuario&&(usuario.user_metadata&&usuario.user_metadata.nombre)||"";}

  function ponerEstado(e,detalle){
    estado=e;
    var b=$("cuenta-btn");if(!b)return;
    var ico=b.querySelector(".cuenta-ico"),txt=$("cuenta-txt");
    if(!usuario){ico.textContent="";txt.textContent="Entrar";b.title="Entra para tener tus datos en el móvil y en el ordenador";var s0=b.querySelector(".sync");if(s0)s0.remove();return;}
    ico.textContent=(nombre()||usuario.email||"?").charAt(0).toUpperCase();
    txt.textContent=nombre()||"Mi cuenta";
    var s=b.querySelector(".sync");if(!s){s=document.createElement("span");s.className="sync";b.appendChild(s);}
    s.className="sync"+(e==="sube"?" sube":e==="error"?" error":"");
    b.title=e==="error"?"No se ha podido sincronizar"+(detalle?": "+detalle:""):e==="sube"?"Guardando en tu cuenta…":"Sincronizado con tu cuenta";
    oyentes.forEach(function(f){try{f();}catch(x){}});
  }

  function formulario(modo,aviso){
    var crear=modo==="crear";
    pintar('<form id="cu-form">'+
      '<p class="small muted">'+(crear?"Crea tu cuenta una vez y entra con ella en el móvil y en el ordenador: tus inversiones, tu lista de seguimiento y tu clave de Finnhub estarán en los dos.":"Entra con tu cuenta para tener los mismos datos en el móvil y en el ordenador.")+'</p>'+
      (crear?'<label>Tu nombre<input type="text" name="nombre" autocomplete="given-name" required></label>':'')+
      '<label>Correo<input type="email" name="email" autocomplete="email" required></label>'+
      '<label>Contraseña<input type="password" name="pass" autocomplete="'+(crear?"new-password":"current-password")+'" minlength="8" required></label>'+
      '<button type="submit" class="btn">'+(crear?"Crear cuenta":"Entrar")+'</button>'+
      '<p class="small" id="cu-msg" aria-live="polite">'+(aviso||"")+'</p>'+
      '<button type="button" class="cambiar" data-modo="'+(crear?"entrar":"crear")+'">'+(crear?"Ya tengo cuenta: entrar":"No tengo cuenta: crearla")+'</button>'+
      (crear?'':'<button type="button" class="cambiar" data-modo="olvido">He olvidado la contraseña</button>')+
      '</form>');
    cuerpo().onclick=function(e){var b=e.target.closest("[data-modo]");if(b){if(b.dataset.modo==="olvido")olvido();else formulario(b.dataset.modo);}};
    $("cu-form").addEventListener("submit",function(e){
      e.preventDefault();var f=e.target,msg=$("cu-msg"),email=f.email.value.trim(),pass=f.pass.value;
      msg.textContent=crear?"Creando la cuenta…":"Entrando…";
      var p=crear?sb.auth.signUp({email:email,password:pass,options:{data:{nombre:f.nombre.value.trim()},emailRedirectTo:location.origin+location.pathname}})
                 :sb.auth.signInWithPassword({email:email,password:pass});
      p.then(function(r){
        f.pass.value="";
        if(r.error){msg.textContent=traducir(r.error.message);return;}
        if(crear&&!r.data.session){formulario("entrar","Te he enviado un correo a "+esc(email)+". Pulsa el enlace para confirmar la cuenta y luego entra aquí.");return;}
        cerrar();
      });
    });
  }
  function olvido(){
    pintar('<form id="cu-form"><p class="small muted">Te mando un correo con un enlace para poner una contraseña nueva.</p><label>Correo<input type="email" name="email" autocomplete="email" required></label><button type="submit" class="btn">Enviar enlace</button><p class="small" id="cu-msg" aria-live="polite"></p><button type="button" class="cambiar" data-modo="entrar">Volver</button></form>');
    cuerpo().onclick=function(e){if(e.target.closest("[data-modo]"))formulario("entrar");};
    $("cu-form").addEventListener("submit",function(e){
      e.preventDefault();var email=e.target.email.value.trim();
      sb.auth.resetPasswordForEmail(email,{redirectTo:location.origin+location.pathname}).then(function(r){
        $("cu-msg").textContent=r.error?traducir(r.error.message):"Listo. Mira tu correo.";});
    });
  }
  function nuevaPass(){
    abrir();
    pintar('<form id="cu-form"><p class="small muted">Escribe tu contraseña nueva.</p><label>Contraseña nueva<input type="password" name="pass" autocomplete="new-password" minlength="8" required></label><button type="submit" class="btn">Guardar</button><p class="small" id="cu-msg" aria-live="polite"></p></form>');
    $("cu-form").addEventListener("submit",function(e){
      e.preventDefault();var p=e.target.pass.value;e.target.pass.value="";
      sb.auth.updateUser({password:p}).then(function(r){$("cu-msg").textContent=r.error?traducir(r.error.message):"Contraseña cambiada.";});
    });
  }
  function panel(){
    var m=leerMeta();
    pintar('<p><b>'+esc(nombre()||"Tu cuenta")+'</b><br><span class="small muted">'+esc(usuario.email)+'</span></p>'+
      '<p class="small">'+(estado==="error"?'<span class="down">No se ha podido sincronizar la última vez.</span>':estado==="sube"?"Guardando en tu cuenta…":"Todo sincronizado"+(m.subido?" (última subida: "+new Date(m.subido).toLocaleString("es-ES",{day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit"})+")":"")+".")+'</p>'+
      '<p class="small" id="cu-cmp">Comprobando lo que hay en tu cuenta…</p>'+
      '<p class="small muted">Lo que apuntas aquí se guarda solo en tu cuenta y aparece en tus otros dispositivos al abrir la web. Se sincronizan tus operaciones, precios, repartos, la lista de seguimiento y la clave de Finnhub. El tema claro u oscuro es de cada dispositivo.</p>'+
      '<div class="acciones"><button type="button" class="btn sec" data-x="sync">Sincronizar ahora</button><button type="button" class="btn sec" data-x="traer" hidden>Traer lo de mi cuenta</button><button type="button" class="btn sec" data-x="copia" hidden></button>'+
      (raw.get.call(localStorage,"nube-copia-anterior")?'<button type="button" class="btn sec" data-x="deshacer">Volver a lo que había antes aquí</button>':'')+
      '<button type="button" class="btn sec" data-x="salir">Cerrar sesión</button></div>'+
      '<p class="small muted">Al cerrar sesión tus datos se quedan en este navegador, pero dejan de sincronizarse.</p>');
    var nubeDatos=null;
    sb.from(CONFIG.tabla).select("datos,actualizado").eq("user_id",usuario.id).maybeSingle().then(function(r){
      var e=$("cu-cmp");if(!e)return;
      if(r.error){e.textContent="No he podido leer tu cuenta: "+r.error.message;return;}
      if(!r.data){e.textContent="En tu cuenta todavía no hay nada guardado. En este dispositivo: "+cuenta(local())+" operaciones.";return;}
      nubeDatos={datos:sinCopia(r.data.datos||{}),actualizado:r.data.actualizado,copia:(r.data.datos||{}).__copia};
      var cp=nubeDatos.copia;
      if(cp&&cuenta(cp.datos)>0){var bc=cuerpo().querySelector('[data-x="copia"]');if(bc){bc.hidden=false;bc.textContent="Recuperar la copia del "+new Date(cp.fecha).toLocaleString("es-ES",{day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit"})+" ("+cuenta(cp.datos)+" operaciones)";}}
      e.innerHTML="En tu cuenta: <b>"+cuenta(nubeDatos.datos)+" operaciones</b> (guardado el "+new Date(r.data.actualizado).toLocaleString("es-ES",{day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit"})+"). En este dispositivo: <b>"+cuenta(local())+"</b>.";
      var b=cuerpo().querySelector('[data-x="traer"]');if(b&&!iguales(nubeDatos.datos,local()))b.hidden=false;
    });
    cuerpo().onclick=function(e){
      var b=e.target.closest("[data-x]");if(!b)return;
      var x=b.dataset.x;
      if(x==="sync"){b.disabled=true;var mm=leerMeta();(mm.sucio?subir():bajar(true)).then(function(){panel();});}
      else if(x==="traer"&&nubeDatos){usarNube(nubeDatos.datos,nubeDatos.actualizado);}
      else if(x==="copia"&&nubeDatos&&nubeDatos.copia){
        if(!confirm("¿Recuperar la copia del "+new Date(nubeDatos.copia.fecha).toLocaleString("es-ES")+" con "+cuenta(nubeDatos.copia.datos)+" operaciones? Se pondrá en este dispositivo y en tu cuenta."))return;
        aplicar(nubeDatos.copia.datos);var m3=leerMeta();m3.sucio=true;m3.version=nubeDatos.actualizado;m3.base=nubeDatos.copia.datos;guardarMeta(m3);
        subir().then(function(){location.reload();});
      }
      else if(x==="deshacer"){
        try{var c=JSON.parse(raw.get.call(localStorage,"nube-copia-anterior"));
          if(!confirm("¿Volver en este dispositivo a lo que había el "+new Date(c.fecha).toLocaleString("es-ES")+" ("+cuenta(c.datos)+" operaciones)? Después se subirá a tu cuenta."))return;
          aplicar(c.datos);var m2=leerMeta();m2.sucio=true;m2.version=nubeDatos&&nubeDatos.actualizado;guardarMeta(m2);
          subir().then(function(){location.reload();});}catch(err){}
      }
      else if(x==="salir")sb.auth.signOut().then(function(){cerrar();});
    };
  }
  function traducir(t){
    t=String(t||"");
    if(/Invalid login/i.test(t))return "El correo o la contraseña no son correctos.";
    if(/Email not confirmed/i.test(t))return "Todavía no has confirmado el correo. Mira tu bandeja de entrada (y el spam).";
    if(/already registered/i.test(t))return "Ese correo ya tiene cuenta. Entra con él.";
    if(/at least|weak/i.test(t))return "La contraseña es demasiado corta o fácil (mínimo 8 caracteres).";
    if(/rate limit/i.test(t))return "Demasiados intentos seguidos. Espera un poco.";
    if(/signups not allowed|Signups/i.test(t))return "No se pueden crear cuentas nuevas en esta web.";
    return "No ha funcionado: "+t;
  }

  // ---------- Arranque ----------
  function cargarLibreria(){
    return new Promise(function(ok,mal){
      if(window.supabase)return ok();
      var s=document.createElement("script");s.src="https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2";
      s.onload=function(){ok();};s.onerror=mal;document.head.appendChild(s);
    });
  }
  function iniciar(){
    var b=$("cuenta-btn");
    if(!listo){if(b)b.hidden=true;return;}
    b.addEventListener("click",function(){abrir();if(!sb)pintar('<p class="small muted">Cargando…</p>');else if(usuario)panel();else formulario("entrar");});
    $("cu-cerrar").addEventListener("click",cerrar);
    $("cuenta-dlg").addEventListener("click",function(e){if(e.target===this)cerrar();});
    cargarLibreria().then(function(){
      sb=window.supabase.createClient(CONFIG.url,CONFIG.clave,{auth:{persistSession:true,autoRefreshToken:true,detectSessionInUrl:true}});
      sb.auth.onAuthStateChange(function(ev,ses){
        var antes=usuario&&usuario.id;usuario=ses&&ses.user||null;
        if(ev==="PASSWORD_RECOVERY"){nuevaPass();return;}
        ponerEstado(usuario?"ok":"");
        if(usuario&&usuario.id!==antes)setTimeout(function(){bajar(true);},0);
        if($("cuenta-dlg").open&&!/cu-form|elegir/.test(cuerpo().innerHTML)){if(usuario)panel();else formulario("entrar");}
      });
      document.addEventListener("visibilitychange",function(){if(!document.hidden)bajar(false);});
      window.addEventListener("pagehide",function(){if(leerMeta().sucio&&usuario)subir();});
    }).catch(function(){ponerEstado("error","no carga Supabase");});
    ponerEstado("");
  }

  window.NUBE={nombre:nombre,activo:function(){return !!usuario;},alCambiar:function(f){oyentes.push(f);}};
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",iniciar);else iniciar();
})();
