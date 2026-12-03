#!/usr/bin/env python3
"""Bot de paper trading que aprende de sus resultados. Opera con dinero ficticio: no es una recomendación.

Modos (primer argumento):
  preparar  antes de la apertura: deja anotado qué tiene y qué buscará. No opera.
  operar    con la bolsa abierta: vende lo que toca y busca compras entre todas sus empresas (~510).
  vigilar   con la bolsa abierta, entre dos «operar»: solo mira lo que tiene y vende si toca (cada 15 min).
  repasar   tras el cierre: baja la historia del día, apunta las señales del día, mira cómo acabaron las
            anteriores y aprende. No opera.
  semanal   fin de semana: resumen de la semana.
  auto      decide qué toca según la hora de Nueva York (es lo que lanza cron-job.org cada 15 minutos).

Lo que aprende está en motor.py; la prueba con 10 años, en prueba.py.
Archivos: datos.json (lo que tiene y hace, para la web), memoria.json (lo aprendido, cambia una vez al día),
historial.json (precios de lo que ha operado, para las gráficas de la web) y cache/historia.json (la historia
de todas las empresas; no se guarda en el repositorio, va en la caché de GitHub Actions).
Precios: Yahoo Finance (de 20 en 20); si falla, Finnhub (FINNHUB_KEY). Finnhub también da las fechas de resultados.
Pruebas sin internet: BOT_MOCK=1 (precios inventados) y BOT_AHORA=2026-11-23T10:45 (hora de Nueva York).
"""
import gzip, json, math, os, random, sys, time, urllib.request, urllib.error
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import motor, yahoo  # noqa: E402

AQUI = os.path.dirname(os.path.abspath(__file__))
F_DATOS = os.path.join(AQUI, "datos.json")
F_MEMORIA = os.path.join(AQUI, "memoria.json.gz")
F_WEBHIST = os.path.join(AQUI, "historial.json")
F_CACHE = os.path.join(AQUI, "cache", "historia.json")
F_CONFIG = os.path.join(AQUI, "config.json")
NY = ZoneInfo("America/New_York")
MAX_HIST = 300
MAX_OPS = 2000
MAX_RESUMENES = 120
MODELO_INICIAL = {"nuevas": True, "ctx": False, "vix": False, "salidas": "fija", "tam": "igual"}
REGS = motor.regimenes(True)
TODAS_SALIDAS = list(motor.SALIDAS)       # en la memoria, las salidas pendientes van por su número en esta lista          # se aprende siempre con 4 tipos de mercado; sin VIX se juntan


# ---------------------------------------------------------------- tiempo
def ahora():
    f = os.environ.get("BOT_AHORA")
    return datetime.fromisoformat(f).replace(tzinfo=NY) if f else datetime.now(NY)


def hoy():
    return ahora().strftime("%Y-%m-%d")


def bolsa_abierta_por_hora(t):
    m = t.hour * 60 + t.minute
    return t.weekday() < 5 and 9 * 60 + 30 <= m < 16 * 60


def mock():
    return os.environ.get("BOT_MOCK") == "1"


# ---------------------------------------------------------------- precios
class Finnhub:
    def __init__(self, clave):
        self.clave, self.ultima = clave, 0.0

    def _get(self, ruta):
        url = "https://finnhub.io/api/v1/%s%stoken=%s" % (ruta, "&" if "?" in ruta else "?", self.clave)
        for _ in range(3):
            espera = 1.05 - (time.time() - self.ultima)   # plan gratis: 60 por minuto
            if espera > 0:
                time.sleep(espera)
            self.ultima = time.time()
            try:
                with urllib.request.urlopen(url, timeout=20) as r:
                    return json.loads(r.read().decode())
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    time.sleep(5)
                    continue
                return None
            except Exception:
                time.sleep(2)
        return None

    def cotizacion(self, sym):
        d = self._get("quote?symbol=%s" % sym)
        if not d or not d.get("c"):
            return None
        return {"c": float(d["c"]), "dp": float(d.get("dp") or 0), "pc": float(d.get("pc") or 0), "t": int(d.get("t") or 0), "v": 0}

    def resultados_pronto(self, sym, desde, hasta):
        d = self._get("calendar/earnings?from=%s&to=%s&symbol=%s" % (desde, hasta, sym))
        l = (d or {}).get("earningsCalendar") or []
        return min((x["date"] for x in l if x.get("date")), default=None)


def precios(syms, H):
    """Precio de ahora de muchas empresas: Yahoo de 20 en 20 y, lo que falte, Finnhub (si no son demasiadas)."""
    syms = list(syms)
    if mock():
        return {s: q for s in syms for q in [simulado(s, H)] if q}
    qs = yahoo.precios(syms)
    faltan = [s for s in syms if s not in qs and not s.startswith("^")]
    clave = os.environ.get("FINNHUB_KEY")
    if faltan and clave and (len(faltan) <= 60 or len(qs) < len(syms) / 2):
        fh = Finnhub(clave)
        for s in faltan[:520]:
            q = fh.cotizacion(s)
            if q:
                qs[s] = q
    return qs


def simulado(sym, H):
    """Precios inventados que siguen desde el último cierre guardado, para probar sin internet."""
    h = H.get(sym)
    if not h:
        return None
    t = ahora()
    rnd = random.Random(sym + t.strftime("%Y%m%d"))
    pc = h[-1][1]
    avance = max(0.0, min(1.0, ((t.hour * 60 + t.minute) - 570) / 390))
    c = pc * math.exp(rnd.gauss(0.0004, 0.022) * max(avance, 0.05))
    ts = int(t.timestamp()) if bolsa_abierta_por_hora(t) else int(t.replace(hour=16, minute=0).timestamp())
    return {"c": c, "dp": (c / pc - 1) * 100, "pc": pc, "t": ts, "v": 0}


# ---------------------------------------------------------------- historia de todas las empresas
def leer_cache():
    if os.path.exists(F_CACHE):
        try:
            with open(F_CACHE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def guardar_cache(H):
    os.makedirs(os.path.dirname(F_CACHE), exist_ok=True)
    _escribir(F_CACHE, H)
    with open(os.path.join(os.path.dirname(F_CACHE), ".nuevo"), "w") as f:
        f.write(ahora().isoformat())


def bajar_historia(syms, H):
    """Vuelve a bajar 2 años de cada empresa (cierre normal y volumen). Si alguna falla, se queda la que había."""
    if mock():
        return 0
    bien, seguidos = 0, 0
    for s in syms:
        try:
            h = yahoo.historia(s, "2y")
            if len(h) > 30:
                H[s] = h[-MAX_HIST:]
                bien += 1
            seguidos = 0
        except Exception as e:
            print("  historia de %s: %s" % (s, e))
            seguidos += 1
            if seguidos >= 10:            # Yahoo no responde: no insiste, sigue con lo que tenga
                print("  Yahoo no responde; dejo la historia como estaba.")
                break
        time.sleep(0.2)
    return bien


def ultimo_dia_de_bolsa_cerrado():
    """Fecha del último día laborable cuya sesión ya ha terminado (no tiene en cuenta festivos)."""
    t = ahora()
    d = t if t.hour >= 16 else t - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.strftime("%Y-%m-%d")


def dia_laborable_anterior(t):
    d = t - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.strftime("%Y-%m-%d")


def historia_al_dia(H, syms, hasta=None):
    """Se asegura de tener la historia hasta el último cierre; si la caché no está o es vieja, la vuelve a bajar.
    (Un festivo hace que una vez la baje de más: no pasa nada.)"""
    spy = H.get("SPY") or [[""]]
    if spy[-1][0] >= (hasta or ultimo_dia_de_bolsa_cerrado()) and sum(1 for s in syms if s in H) > len(syms) * 0.8:
        return False
    print("La historia no está al día (%s): la bajo de nuevo…" % spy[-1][0], flush=True)
    bajar_historia(syms, H)
    return True


def antes_de_hoy(h, fecha):
    """Quita el día de hoy (durante la sesión su barra está a medias)."""
    return [x for x in h if x[0] < fecha]


# ---------------------------------------------------------------- memoria
def cargar():
    with open(F_CONFIG, encoding="utf-8") as f:
        cfg = json.load(f)
    with open(F_DATOS, encoding="utf-8") as f:
        d = json.load(f)
    mem = None
    if os.path.exists(F_MEMORIA):
        with gzip.open(F_MEMORIA, "rt", encoding="utf-8") as f:
            mem = json.load(f)
    if mem is None:                       # paso desde la versión anterior: lo aprendido estaba en datos.json
        def cuatro(k):
            r, reg, s = k.split("|")
            return "%s|%s_calma|%s" % (r, reg, s) if reg in motor.BASES else k
        mem = {"version": 3, "modelo": dict(MODELO_INICIAL), "aprendido_desde": d.get("aprendido_desde"),
               "est": {cuatro(k): v for k, v in d.get("est", {}).items()},
               "rec": {cuatro(k): v for k, v in d.get("rec", {}).items()},
               "sombra": [dict(x, regimen=x["regimen"] + "_calma" if x.get("regimen") in motor.BASES else x["regimen"])
                          for x in d.get("sombra", [])]}
        for k in ("est", "rec", "sombra", "historial"):
            d.pop(k, None)
        d["version"] = 3
    mem.setdefault("modelo", dict(MODELO_INICIAL))
    for k in ("est", "rec", "sombra", "historial"):     # lo aprendido vive en memoria.json
        d.pop(k, None)
    d["version"] = 3
    # La versión elegida por la prueba decide cuántas empresas mira, cuántas tiene a la vez y cómo vende
    modelo = mem["modelo"]
    n = int(modelo.get("npos") or cfg["max_posiciones"])
    cfg["max_posiciones"] = n
    cfg["max_por_regla"] = cfg["max_por_sector"] = 3 if n <= 10 else (4 if n <= 15 else 5)
    cfg["_univ"], cfg["_trail"], cfg["_reg"] = modelo.get("univ", "510"), bool(modelo.get("trail")), modelo.get("reg", "spy")
    return cfg, d, mem, leer_cache()


def _escribir(ruta, obj):
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, ruta)


def guardar(d, mem=None):
    d["operaciones"] = d["operaciones"][-MAX_OPS:]
    d["resumenes"] = d["resumenes"][-MAX_RESUMENES:]
    _escribir(F_DATOS, d)
    if mem is not None:
        for m in ("est", "rec"):
            mem[m] = {k: [round(x, 3) for x in v] for k, v in mem.get(m, {}).items() if v[0] > 0.3}
        tmp = F_MEMORIA + ".tmp"
        with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=9) as f:
            json.dump(mem, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, F_MEMORIA)


F_AHORA = os.path.join(AQUI, "web", "ahora.json")


def guardar_precios_web(qs):
    """Precios de ahora de todas las empresas, para que la web los use si Finnhub no responde."""
    if not qs or "SPY" not in qs:
        return
    t = max(q.get("t") or 0 for q in qs.values())
    _escribir(F_AHORA, {"t": t, "generado": ahora().isoformat(timespec="minutes"),
                        "p": {s: [round(q["c"], 4), round(q.get("dp") or 0, 2), round(q.get("pc") or 0, 4)]
                              for s, q in sorted(qs.items()) if q.get("c")}})


def guardar_historial_web(d, H):
    """Precios de las empresas que tiene o ha operado hace poco, para las gráficas de la web."""
    syms = set(d["posiciones"]) | {o["sym"] for o in d["operaciones"][-300:]} | {"SPY"}
    try:                                    # y las del Bot IA
        with open(os.path.join(AQUI, "datos_ia.json"), encoding="utf-8") as f:
            di = json.load(f)
        syms |= set(di["posiciones"]) | {o["sym"] for o in di["operaciones"][-300:]}
    except Exception:
        pass
    _escribir(F_WEBHIST, {s: [[f, c] for f, c, _ in H[s][-200:]] for s in sorted(syms) if s in H})


def universo(cfg):
    extra = cfg.get("sp400", []) + cfg.get("sp600", []) if cfg.get("_univ") == "1510" else []
    return list(dict.fromkeys(cfg["tuyas"] + cfg["grandes"] + cfg.get("sp500", []) + extra))


LIQ_PRECIO, LIQ_DINERO = 5.0, 10e6      # no compra (ni aprende de) acciones de menos de 5 $ o que muevan poco dinero


def precio_de(d, s, por_defecto=None):
    p = d["precios"].get(s, {}).get("c")
    return p if p else por_defecto


def valor_total(d):
    return d["efectivo"] + sum(p["acciones"] * precio_de(d, s, p["precio"]) for s, p in d["posiciones"].items())


def valor_indice(d):
    i, p = d.get("indice"), precio_de(d, "SPY")
    return i["unidades"] * p if i and p else None


def valor_iguales(d):
    g = d.get("iguales")
    return sum(u * precio_de(d, s, 0) for s, u in g["unidades"].items()) if g else None


def dias_de_bolsa_desde(H, fecha, contar_hoy):
    spy = H.get("SPY", [])
    n = sum(1 for x in spy if x[0] > fecha)
    if contar_hoy and (not spy or spy[-1][0] < hoy()):
        n += 1
    return n


def coste_pct(cfg, d):
    tam = max(cfg["minimo_compra"], valor_total(d) / 10)     # igual que en la prueba con la que aprendió
    return 2 * cfg["comision"] / tam


def salidas_de(mem):
    return motor.POR_VOL if mem["modelo"].get("salidas") == "vol" else motor.FIJAS


def reg_para_decidir(mem, reg4):
    return reg4 if mem["modelo"].get("vix") else motor.base(reg4)


# ---------------------------------------------------------------- formato
def plural(n, uno, varios):
    return "%d %s" % (n, uno if n == 1 else varios)


def pct(x):
    return ("%+.1f" % (x * 100)).replace(".", ",") + " %"


def fmt(x):
    if x is None:
        return "—"
    return ("{:,.2f}".format(x)).replace(",", "X").replace(".", ",").replace("X", ".")


def r2(x):
    return round(x, 2) if x is not None else None


# ---------------------------------------------------------------- indicadores de todas las empresas
def filas_de_hoy(H, qs, fecha, con_hoy_en_historia=False):
    """Indicadores de cada empresa con el precio de ahora (o con el cierre de hoy si ya está en la historia)."""
    filas = {}
    for s, h in H.items():
        if s.startswith("^"):
            continue
        h = h if con_hoy_en_historia else antes_de_hoy(h, fecha)
        q = qs.get(s)
        if con_hoy_en_historia:
            if not h or h[-1][0] != fecha:
                continue
            c, v = [x[1] for x in h], [x[2] for x in h]
        else:
            if not q or len(h) < 2:
                continue
            c, v = [x[1] for x in h] + [q["c"]], [x[2] for x in h] + [0]
        f = motor.ultimo(motor.tabla(c[-MAX_HIST:], v[-MAX_HIST:]))
        dv = [a * b for a, b in zip(c[-21:-1], v[-21:-1]) if b]          # dinero movido al día (sin hoy)
        f["dv20"] = sum(dv) / len(dv) if dv else motor.NAN
        f["liq"] = c[-1] >= LIQ_PRECIO and len(dv) >= 10 and f["dv20"] >= LIQ_DINERO
        filas[s] = f
    # Comparación entre empresas (solo las que se pueden comprar): percentil de lo que han subido en 6 y 12 meses, y frente al S&P 500
    for k, dest in (("r126", "pc126"), ("r252", "pc252")):
        vals = sorted((f[k], s) for s, f in filas.items() if f[k] == f[k] and f["liq"])
        n = len(vals)
        for i, (_, s) in enumerate(vals):
            filas[s][dest] = i / (n - 1) if n >= 20 else motor.NAN
    spy = filas.get("SPY", {}).get("r126", motor.NAN)
    for f in filas.values():
        f["rs126"] = f["r126"] - spy
        f.setdefault("pc126", motor.NAN)
        f.setdefault("pc252", motor.NAN)
    return filas


def amplitud(filas):
    """Salud del mercado por dentro: % de empresas (que se pueden comprar) por encima de su media de 200 días."""
    l = [f["p"] > f["sma200"] for s, f in filas.items() if f.get("liq") and s != "SPY" and f["sma200"] == f["sma200"]]
    return sum(l) / len(l) if l else None


def regimen_amplitud(filas, vix):
    a = amplitud(filas)
    b = "alcista" if a is None or a >= 0.5 else "bajista"
    return b + ("_nervios" if vix and vix >= motor.VIX_NERVIOS else "_calma"), a


def regimen_de_hoy(H, qs, fecha, mem):
    spy_h = [x[1] for x in antes_de_hoy(H.get("SPY", []), fecha)]
    vix = (qs.get("^VIX") or {}).get("c") or ((H.get("^VIX") or [[0, None]])[-1][1])
    return motor.regimen(spy_h, qs["SPY"]["c"], vix, con_vix=True)


# ---------------------------------------------------------------- modos
def vender(cfg, d, H, qs, fecha, hora):
    notas = []
    com = cfg["comision"]
    for s in list(d["posiciones"]):
        p = d["posiciones"][s]
        q = qs.get(s)
        if not q or p["fecha"] >= fecha:   # nunca vende el mismo día que compra
            continue
        if "obj" in p:
            g, pe, dias_max = p["obj"], p["lim"], p["dias_max"]
        else:
            g, pe, dias_max = motor.params(p["salida"], p.get("sigma"))
        rend = q["c"] / p["precio"] - 1
        dias = dias_de_bolsa_desde(H, p["fecha"], True)
        p["pico"] = max(p.get("pico") or p["precio"], q["c"])
        motivo = None
        if cfg.get("_trail"):                 # deja correr las ganancias: al llegar al objetivo no vende, le sigue
            if rend >= g and not p.get("sigue"):
                p["sigue"] = True
            if p.get("sigue"):
                caida = q["c"] / p["pico"] - 1
                if caida <= -pe:
                    motivo = "ha bajado un %s desde su máximo (%s desde la compra)" % (pct(-caida).lstrip("+"), pct(rend))
                elif dias >= 3 * dias_max:
                    motivo = "han pasado %d días de bolsa (%s)" % (dias, pct(rend))
            elif rend <= -pe:
                motivo = "ha tocado su límite de pérdida (%s)" % pct(rend)
            elif dias >= dias_max:
                motivo = "han pasado sus %d días de bolsa sin llegar al objetivo (%s)" % (dias_max, pct(rend))
        elif rend >= g:
            motivo = "ha llegado a su objetivo de ganancia (%s)" % pct(rend)
        elif rend <= -pe:
            motivo = "ha tocado su límite de pérdida (%s)" % pct(rend)
        elif dias >= dias_max:
            motivo = "han pasado sus %d días de bolsa (%s)" % (dias_max, pct(rend))
        if not motivo:
            continue
        importe = p["acciones"] * q["c"]
        neto = importe - com
        resultado = neto - p["coste"]
        d["efectivo"] += neto
        x = d["reales"].setdefault(p["regla"], {"n": 0, "suma": 0.0, "ganadas": 0, "resultado": 0.0})
        x["n"] += 1
        x["suma"] += resultado / p["coste"]
        x["ganadas"] += 1 if resultado > 0 else 0
        x["resultado"] = r2(x["resultado"] + resultado)
        d["operaciones"].append({"fecha": fecha, "hora": hora, "tipo": "venta", "sym": s, "acciones": round(p["acciones"], 6),
                                 "precio": r2(q["c"]), "importe": r2(importe), "comision": com, "regla": p["regla"],
                                 "motivo": "Vende porque " + motivo + ".", "resultado": r2(resultado),
                                 "resultado_pct": round(resultado / p["coste"] * 100, 2), "dias": dias})
        del d["posiciones"][s]
        notas.append("vende %s (%s $)" % (s, ("+" if resultado >= 0 else "") + fmt(resultado)))
    return notas


def operar(cfg, d, mem, H, forzar=False):
    t = ahora()
    if not forzar and not bolsa_abierta_por_hora(t):
        return "La bolsa de EE. UU. está cerrada a esta hora; no hago nada.", False
    fecha, hora = t.strftime("%Y-%m-%d"), t.strftime("%H:%M")
    syms = universo(cfg)
    historia_al_dia(H, syms + ["^VIX"])
    qs = precios(syms + ["^VIX"], H)
    spy = qs.get("SPY")
    if not spy:
        return "No he podido obtener precios; no hago nada.", False
    if not forzar and not mock() and t.timestamp() - spy["t"] > 30 * 60:
        return "Los precios no se mueven (festivo en EE. UU.); no hago nada.", False
    for s in set(d["posiciones"]) | {"SPY"} | set((d.get("iguales") or {}).get("unidades", {})):
        if s in qs:
            d["precios"][s] = qs[s]
    guardar_precios_web(qs)
    com = cfg["comision"]
    notas = vender(cfg, d, H, qs, fecha, hora)

    # Señales de ahora y las reglas en las que se fía
    filas = filas_de_hoy(H, qs, fecha)
    vix = (qs.get("^VIX") or {}).get("c")
    if cfg.get("_reg") == "amplitud":
        reg4, amp = regimen_amplitud(filas, vix)
        d["amplitud"] = round(amp, 3) if amp is not None else None
    else:
        reg4 = regimen_de_hoy(H, qs, fecha, mem)
    reg = reg_para_decidir(mem, reg4)
    d["regimen"], d["regimen4"] = motor.base(reg4), reg4
    modelo = mem["modelo"]
    salidas = salidas_de(mem)
    nuevas = modelo.get("nuevas", True)
    viejas = set(motor.IDS[:22])
    cands = []
    for s, fila in filas.items():
        if s == "SPY" or not fila.get("liq"):
            continue
        ctx = motor.contexto(fila) if modelo.get("ctx") else None
        for rid in motor.senales(fila):
            if not nuevas and rid not in viejas:
                continue
            f = motor.mejor_de(mem["est"], mem.get("rec"), rid, ctx, reg, salidas, REGS)
            if f:
                cands.append((f[0], s, rid, f, fila))
    cands.sort(key=lambda x: -x[0])

    # Compras: primero las de las reglas que mejor le han ido
    total = valor_total(d)
    tam = total / cfg["max_posiciones"]
    vendidas_hoy = {o["sym"] for o in d["operaciones"] if o["fecha"] == fecha and o["tipo"] == "venta"}
    sec = cfg.get("sectores", {})
    fh = Finnhub(os.environ["FINNHUB_KEY"]) if os.environ.get("FINNHUB_KEY") and not mock() else None
    hasta = (t + timedelta(days=3)).strftime("%Y-%m-%d")
    evita = []
    for punt, s, rid, f, fila in cands:
        if s in d["posiciones"] or s in vendidas_hoy or len(d["posiciones"]) >= cfg["max_posiciones"]:
            continue
        if sum(1 for q in d["posiciones"].values() if q["regla"] == rid) >= cfg.get("max_por_regla", 99):
            continue
        if sec.get(s) != "Índice" and sum(1 for x in d["posiciones"] if sec.get(x) == sec.get(s)) >= cfg.get("max_por_sector", 99):
            continue
        if fh:                                  # no compra justo antes de que presente resultados
            r = fh.resultados_pronto(s, fecha, hasta)
            if r:
                evita.append(s)
                continue
        gasto = tam
        if modelo.get("tam") == "confianza":
            gasto *= min(1.5, max(0.5, 0.5 + punt / 0.01))
        gasto = min(gasto, d["efectivo"])
        if gasto < cfg["minimo_compra"]:
            break
        precio = qs[s]["c"]
        acciones = (gasto - com) / precio
        _, sid, e, de, k = f
        sigma = fila.get("sigma")
        sigma = sigma if sigma == sigma else None
        g, pe, dmax = motor.params(sid, sigma)
        d["efectivo"] -= gasto
        ctx = k.split("@")[1] if "@" in k else None
        d["posiciones"][s] = {"acciones": acciones, "precio": precio, "coste": gasto, "fecha": fecha, "regla": rid,
                              "salida": sid, "obj": round(g, 4), "lim": round(pe, 4), "dias_max": dmax, "sigma": sigma,
                              "ctx": ctx, "regimen": motor.base(reg4), "sector": sec.get(s, ""), "pico": precio}
        donde = "Con el mercado %s" % motor.nombre_regimen(de) if de not in ("todos",) else "Contando todos los tipos de mercado"
        cuando = (" y con la empresa %s" % motor.NOMBRE_CONTEXTO[ctx]) if ctx else ""
        d["operaciones"].append({"fecha": fecha, "hora": hora, "tipo": "compra", "sym": s, "acciones": round(acciones, 6),
                                 "precio": r2(precio), "importe": r2(gasto - com), "comision": com, "regla": rid, "ctx": ctx,
                                 "salida": sid, "obj": round(g, 4), "lim": round(pe, 4), "dias_max": dmax,
                                 "motivo": "Compra porque %s. %s%s, esta regla ha ganado de media %s más que el S&P 500 "
                                           "en %d casos si se vende así: %s." % (motor.NOMBRES[rid].lower(), donde, cuando,
                                                                                  pct(e[1] / e[0]), round(e[0]), motor.nombre_salida(sid, sigma))})
        notas.append("compra %s" % s)

    d["ultimo_operar"] = t.isoformat(timespec="minutes")
    msg = "Ha mirado %d empresas (%d se pueden comprar) con el mercado %s%s. " % (
        len(filas), sum(1 for f in filas.values() if f.get("liq")), motor.nombre_regimen(reg4),
        (" (%d %% de empresas en buena tendencia)" % round(d["amplitud"] * 100)) if d.get("amplitud") is not None and cfg.get("_reg") == "amplitud" else "")
    msg += ("Operaciones: " + ", ".join(notas) + ".") if notas else "No ha hecho ninguna operación."
    if evita:
        msg += " No compra %s porque presenta%s resultados estos días." % (", ".join(evita[:5]), "n" if len(evita) > 1 else "")
    return msg, True


def vigilar(cfg, d, H, forzar=False):
    """Mira lo que tiene y vende si ha llegado a su objetivo, a su límite o a sus días. De paso deja los precios
    de todas las empresas para la web. Devuelve (nota o None si no ha vendido nada, si hay precios nuevos)."""
    t = ahora()
    if not forzar and not bolsa_abierta_por_hora(t):
        return None, False
    qs = precios(universo(cfg) + ["^VIX"], H)
    if not qs.get("SPY") or (not forzar and not mock() and t.timestamp() - qs["SPY"]["t"] > 30 * 60):
        return None, False
    guardar_precios_web(qs)
    for s in set(d["posiciones"]) | {"SPY"}:
        if s in qs:
            d["precios"][s] = qs[s]
    notas = vender(cfg, d, H, qs, t.strftime("%Y-%m-%d"), t.strftime("%H:%M")) if d["posiciones"] else []
    return (("Vigilando lo que tiene: " + ", ".join(notas) + ".") if notas else None), True


def repasar(cfg, d, mem, H, forzar=False):
    t = ahora()
    if not forzar and (t.weekday() >= 5 or t.hour < 16):
        return "La sesión de hoy no ha terminado; no repaso."
    syms = universo(cfg)
    historia_al_dia(H, syms + ["^VIX"], hasta=dia_laborable_anterior(t))
    qs = precios(syms + ["^VIX"], H)
    spy = qs.get("SPY")
    if not spy:
        return "No he podido obtener precios; no repaso."
    # Si el cierre anterior de una empresa no cuadra con su historia (por ejemplo, tras un «split»), se vuelve a bajar
    raras = [s for s, q in qs.items() if H.get(s) and q.get("pc") and H[s][-1][0] < t.strftime("%Y-%m-%d")
             and abs(H[s][-1][1] / q["pc"] - 1) > 0.15]
    if raras:
        bajar_historia(raras[:40], H)
    fecha = datetime.fromtimestamp(spy["t"], NY).strftime("%Y-%m-%d") if spy["t"] else t.strftime("%Y-%m-%d")
    if not forzar and fecha != t.strftime("%Y-%m-%d"):
        return "Hoy no ha habido bolsa (festivo); no repaso."
    for s, q in qs.items():                 # el cierre y el volumen de hoy se añaden a la historia
        h = H.setdefault(s, [])
        if h and h[-1][0] == fecha:
            h[-1] = [fecha, round(q["c"], 4), q.get("v") or h[-1][2]]
        elif not h or h[-1][0] < fecha:
            h.append([fecha, round(q["c"], 4), q.get("v") or 0])
        del h[:-MAX_HIST]
    dia_nuevo = mem.get("ultimo_dia", "") < fecha
    if dia_nuevo:
        motor.olvidar(mem["est"], mem.setdefault("rec", {}))   # cada día de bolsa, lo aprendido pesa un poco menos
    guardar_precios_web(qs)
    for s in d["precios"]:
        if s in qs:
            d["precios"][s] = qs[s]
    for s in set(d["posiciones"]) | {"SPY"} | set((d.get("iguales") or {}).get("unidades", {})):
        if s in qs:
            d["precios"][s] = qs[s]

    # 1) Cómo acabaron las señales apuntadas, con cada forma de vender, frente al S&P 500
    coste = coste_pct(cfg, d)
    spy_dia = {x[0]: x[1] for x in H.get("SPY", [])}
    limite = (t - timedelta(days=70)).strftime("%Y-%m-%d")
    quedan, aprendidas = [], 0
    for x in mem["sombra"]:
        if x["fecha"] < limite:
            continue
        camino, camino_spy = [], []
        for f, c, _ in H.get(x["sym"], []):
            if f > x["fecha"] and f in spy_dia:
                camino.append(c)
                camino_spy.append(spy_dia[f])
        siguen = []
        for f_ in x["faltan"]:
            sid = TODAS_SALIDAS[f_] if isinstance(f_, int) else f_
            r = motor.ventaja(x["precio"], camino, x["spy"], camino_spy, sid, coste, x.get("sigma"))
            if r is None:
                siguen.append(f_)
                continue
            for k in motor.con_contexto(x["regla"], x.get("ctx")):
                motor.anotar(mem["est"], k, x["regimen"], sid, r[0], mem.setdefault("rec", {}))
            aprendidas += 1
        if siguen:
            x["faltan"] = siguen
            quedan.append(x)
    mem["sombra"] = quedan

    # 2) Señales de hoy con el cierre: se apuntan todas para aprender de ellas
    filas_c = filas_de_hoy(H, qs, fecha, con_hoy_en_historia=True)
    if cfg.get("_reg") == "amplitud":
        reg4, amp = regimen_amplitud(filas_c, (qs.get("^VIX") or {}).get("c"))
        d["amplitud"] = round(amp, 3) if amp is not None else None
    else:
        reg4 = motor.regimen([x[1] for x in H.get("SPY", [])][:-1], spy["c"], (qs.get("^VIX") or {}).get("c"), con_vix=True)
    abiertas = {(x["sym"], x["regla"]) for x in quedan}
    nuevas = 0
    if dia_nuevo:
        for s, fila in filas_c.items():
            if s == "SPY" or not fila.get("liq"):
                continue
            ctx = motor.contexto(fila)
            sig = fila.get("sigma")
            for rid in motor.senales(fila):
                if (s, rid) in abiertas:
                    continue
                mem["sombra"].append({"sym": s, "regla": rid, "ctx": ctx, "regimen": reg4, "fecha": fecha,
                                      "precio": round(fila["p"], 4), "spy": round(spy["c"], 4),
                                      "sigma": round(sig, 5) if sig == sig else None, "faltan": list(range(len(TODAS_SALIDAS)))})
                nuevas += 1
    mem["ultimo_dia"] = fecha
    d["regimen"], d["regimen4"] = motor.base(reg4), reg4
    d["resumen_reglas"] = motor.resumen_reglas(mem["est"], mem.get("rec"), salidas_de(mem), REGS)
    d["modelo"] = mem["modelo"]
    d["modelo_nombre"] = mem.get("version_nombre")
    d["aprendido_desde"] = mem.get("aprendido_desde")
    d["empresas"] = len([s for s in syms if s in H])

    vb, vi, vg = valor_total(d), valor_indice(d), valor_iguales(d)
    fila = [fecha, r2(vb), r2(vi), r2(vg)]
    if d["curva"] and d["curva"][-1][0] == fecha:
        d["curva"][-1] = fila
    else:
        d["curva"].append(fila)
    cap = (d.get("comparar_desde") or {}).get("valor", d["capital"])
    hoy_ops = [o for o in d["operaciones"] if o["fecha"] == fecha]
    fiables = [k for k, v in d["resumen_reglas"].items() if v.get(d["regimen"], {}).get("fiable")]
    txt = "Bot: %s $ (%s). S&P 500: %s $ (%s). Tus empresas a partes iguales: %s $ (%s). " % (
        fmt(vb), pct(vb / cap - 1), fmt(vi), pct(vi / cap - 1), fmt(vg), pct(vg / cap - 1))
    txt += "Hoy: %s. Ha visto %s en %d empresas y ha aprendido %s (%d pendientes). Mercado %s: se fía de %s." % (
        plural(len(hoy_ops), "operación", "operaciones"), plural(nuevas, "señal nueva", "señales nuevas"), d["empresas"],
        plural(aprendidas, "resultado", "resultados"), len(mem["sombra"]), motor.nombre_regimen(reg4),
        plural(len(fiables), "regla", "reglas"))
    d["resumenes"] = [x for x in d["resumenes"] if not (x["fecha"] == fecha and x["tipo"] == "dia")]
    d["resumenes"].append({"fecha": fecha, "tipo": "dia", "texto": txt})
    d["repasado"] = fecha
    return txt


def preparar(cfg, d, mem):
    vigila = []
    for s, p in d["posiciones"].items():
        g = p.get("obj") or motor.params(p["salida"], p.get("sigma"))[0]
        pe = p.get("lim") or motor.params(p["salida"], p.get("sigma"))[1]
        rend = precio_de(d, s, p["precio"]) / p["precio"] - 1
        if rend >= g * 0.7 or rend <= -pe * 0.7:
            vigila.append("%s (%s)" % (s, pct(rend)))
    reg = d.get("regimen", "alcista")
    fiables = [v["nombre"] for v in d.get("resumen_reglas", {}).values() if v.get(reg, {}).get("fiable")]
    txt = "Tiene %s y %s $ en efectivo. Mercado %s. " % (plural(len(d["posiciones"]), "posición", "posiciones"), fmt(d["efectivo"]),
                                                         motor.nombre_regimen(d.get("regimen4", reg)))
    txt += ("Cerca de vender: " + ", ".join(vigila) + ". ") if vigila else ""
    txt += ("Hoy comprará si ve alguna de sus %s fiables en sus %d empresas." % (plural(len(fiables), "regla", "reglas"), len(universo(cfg)))) \
        if fiables else "Hoy no se fía de ninguna regla: solo observará."
    d["plan"] = {"fecha": hoy(), "texto": txt}
    return txt


def semanal(cfg, d, H=None):
    t = ahora()
    if H is not None:                       # una vez por semana, la historia entera de nuevo (corrige ajustes)
        bajar_historia(universo(cfg) + ["^VIX"], H)
    desde = (t - timedelta(days=7)).strftime("%Y-%m-%d")
    ops = [o for o in d["operaciones"] if o["fecha"] > desde]
    ventas = [o for o in ops if o["tipo"] == "venta"]
    ganado = sum(o["resultado"] for o in ventas)
    txt = "Semana: %d compras y %d ventas (resultado de las ventas: %s $). " % (len(ops) - len(ventas), len(ventas), ("+" if ganado >= 0 else "") + fmt(ganado))
    curva = [c for c in d["curva"] if c[0] > desde]
    if curva:
        ant = [c for c in d["curva"] if c[0] <= desde]
        base = ant[-1] if ant else d["curva"][0]
        fin = curva[-1]
        txt += "En la semana: bot %s, S&P 500 %s, tus empresas %s. " % (
            pct(fin[1] / base[1] - 1), pct(fin[2] / base[2] - 1) if fin[2] and base[2] else "—",
            pct(fin[3] / base[3] - 1) if len(fin) > 3 and fin[3] and len(base) > 3 and base[3] else "—")
    reales = sorted(d["reales"].items(), key=lambda x: -x[1]["resultado"])
    if reales:
        txt += "Regla que más le ha dado de verdad: «%s» (%s $)." % (motor.NOMBRES.get(reales[0][0], reales[0][0]), fmt(reales[0][1]["resultado"]))
    d["resumenes"].append({"fecha": t.strftime("%Y-%m-%d"), "tipo": "semana", "texto": txt})
    return txt


def que_toca(d):
    """Modo automático según la hora de Nueva York. None si no toca nada."""
    t = ahora()
    hoy_ny = t.strftime("%Y-%m-%d")
    m = t.hour * 60 + t.minute
    if t.weekday() == 6:
        return None
    if t.weekday() == 5:
        ya = any(x["tipo"] == "semana" and x["fecha"] == hoy_ny for x in d["resumenes"])
        return None if ya else "semanal"
    if m < 9 * 60 + 30:
        return None if (d.get("plan") or {}).get("fecha") == hoy_ny else "preparar"
    if m < 16 * 60:
        u = d.get("ultimo_operar")
        if u and u[:10] == hoy_ny and (t - datetime.fromisoformat(u).replace(tzinfo=NY)).total_seconds() < 50 * 60:
            return "vigilar"
        return "operar"
    return None if d.get("repasado", "") >= hoy_ny else "repasar"


def main():
    modo = sys.argv[1] if len(sys.argv) > 1 else "operar"
    forzar = "--forzar" in sys.argv
    cfg, d, mem, H = cargar()
    migrado = not os.path.exists(F_MEMORIA)
    if modo == "auto":
        modo = que_toca(d)
        if modo is None:
            print("[auto] A esta hora no toca nada; no cambio nada.")
            if migrado:
                guardar(d, mem)
            return
        if modo == "operar" and (d.get("plan") or {}).get("fecha") != hoy():
            preparar(cfg, d, mem)
    cache_antes = json.dumps((H.get("SPY") or [[""]])[-1]) + str(len(H))
    guardar_mem = migrado
    if modo == "operar":
        nota, _ = operar(cfg, d, mem, H, forzar)
    elif modo == "vigilar":
        nota, _ = vigilar(cfg, d, H, forzar)
        if nota is None:                   # nada vendido: solo se guardan los precios para la web
            print("[vigilar] Nada que vender.")
            if migrado:
                guardar(d, mem)
            return
    elif modo == "repasar":
        nota = repasar(cfg, d, mem, H, forzar)
        guardar_mem = True
        if d.get("repasado") and not mock():
            try:                         # cada día de bolsa, también se actualizan los datos de la web
                import actualizar_web
                print(actualizar_web.main())
            except Exception as e:
                print("No se han podido actualizar los datos de la web:", e)
        guardar_historial_web(d, H)
    elif modo == "preparar":
        nota = preparar(cfg, d, mem)
    elif modo == "semanal":
        nota = semanal(cfg, d, H)
    else:
        raise SystemExit("Modo desconocido: " + modo)
    if json.dumps((H.get("SPY") or [[""]])[-1]) + str(len(H)) != cache_antes:
        guardar_cache(H)
    d["ultima"] = {"cuando": ahora().isoformat(timespec="minutes"), "modo": modo, "nota": nota}
    guardar(d, mem if guardar_mem else None)
    print("[%s] %s" % (modo, nota))


if __name__ == "__main__":
    main()
