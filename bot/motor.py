"""Motor de aprendizaje del bot: lo comparten el bot en vivo (bot.py) y la prueba con 10 años (prueba.py).

Ideas clave
- Reglas de compra: situaciones concretas de una acción (caída fuerte, cruce de media, RSI bajo, mucha fuerza
  a 6 o 12 meses, un salto con muchísimo volumen como el que deja unos resultados trimestrales...).
- Contexto: cada regla se aprende también según la tendencia larga de esa acción (por encima o por debajo de
  su media de 200 días). Así aprende combinaciones como «cae fuerte pero sigue en tendencia».
- Formas de vender: 12 combinaciones de objetivo de ganancia, límite de pérdida y días máximos. Pueden ser
  porcentajes fijos o medidos en «lo que suele moverse esa acción» (volatilidad).
- Tipo de mercado: alcista o bajista según el S&P 500 y su media de 200 días; opcionalmente, con calma o con
  nervios según el índice del miedo (VIX).
- Para cada regla, contexto, tipo de mercado y forma de vender se guarda lo que habría pasado (con comisiones)
  COMPARADO con haber tenido el S&P 500 esos mismos días. Solo vale si gana al índice.
- Dos memorias que olvidan poco a poco: la larga (años) y la corta (meses). Solo se fía si gana en las dos.

Los indicadores se calculan con numpy para toda la historia de golpe (prueba) o para el último día (bot).
Un dato que falta es NaN y cualquier comparación con NaN da False, así que la regla simplemente no se cumple.
"""
import math
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view as ventanas

NAN = float("nan")

# ---------------------------------------------------------------- formas de vender
# Fijas: objetivo y límite en %. Por volatilidad: en múltiplos de lo que suele moverse la acción en 10 días.
SALIDAS = {}
for _g in (0.05, 0.10, 0.20):
    for _p in (0.05, 0.10):
        for _d in (10, 30):
            SALIDAS["g%d_p%d_d%d" % (_g * 100, _p * 100, _d)] = ("fija", _g, _p, _d)
for _g in (1.0, 2.0, 3.0):
    for _p in (1.0, 2.0):
        for _d in (10, 30):
            SALIDAS["vg%g_vp%g_d%d" % (_g, _p, _d)] = ("vol", _g, _p, _d)
FIJAS = [s for s in SALIDAS if SALIDAS[s][0] == "fija"]
POR_VOL = [s for s in SALIDAS if SALIDAS[s][0] == "vol"]
MAX_DIAS = 30

OLVIDO = 0.999          # memoria larga: vida media ~2,7 años de bolsa
OLVIDO_CORTO = 0.997    # memoria corta: vida media ~11 meses
CASOS_MINIMOS = 30
CASOS_RECIENTES = 10
FRENO = 10              # casos imaginarios con resultado 0, para no fiarse de la suerte
SEPARACION = MAX_DIAS   # días mínimos entre dos casos de la misma regla y empresa
VIX_NERVIOS = 22        # a partir de aquí el mercado está «con nervios»


def params(sid, sigma=None):
    """(objetivo, límite, días) en tanto por uno. sigma: lo que suele moverse la acción en un día."""
    tipo, g, p, d = SALIDAS[sid]
    if tipo == "fija":
        return g, p, d
    s10 = (sigma if sigma and sigma == sigma and sigma > 0 else 0.02) * math.sqrt(10)
    s10 = min(max(s10, 0.02), 0.40)
    return g * s10, min(p * s10, 0.5), d


def nombre_salida(sid, sigma=None):
    g, p, d = params(sid, sigma)
    return "vender al +%s %%, al −%s %% o a los %d días" % (_n(g * 100), _n(p * 100), d)


def _n(x):
    return ("%.0f" % x) if abs(x - round(x)) < 0.05 or x >= 10 else ("%.1f" % x).replace(".", ",")


# ---------------------------------------------------------------- reglas de compra
REGLAS = []


def _regla(rid, nombre, f):
    REGLAS.append((rid, nombre, f))


for _v in (3, 5, 8):
    _regla("caida_dia_%d" % _v, "Cae más de un %d %% en el día" % _v, lambda i, v=_v: i["dp"] <= -v / 100)
for _v in (3, 5):
    _regla("subida_dia_%d" % _v, "Sube más de un %d %% en el día" % _v, lambda i, v=_v: i["dp"] >= v / 100)
for _v in (6, 10, 15):
    _regla("rebote_5d_%d" % _v, "Ha caído más de un %d %% en 5 días" % _v, lambda i, v=_v: i["r5"] <= -v / 100)
for _v in (5, 10):
    _regla("tendencia_20d_%d" % _v, "Sube más de un %d %% en 20 días y está sobre su media" % _v,
           lambda i, v=_v: (i["r20"] >= v / 100) & (i["p"] > i["sma20"]))
_regla("maximo_20d", "Marca su precio más alto de 20 días", lambda i: i["p"] >= i["max20"])
_regla("minimo_20d", "Marca su precio más bajo de 20 días", lambda i: i["p"] <= i["min20"])
_regla("maximo_52s", "Marca su precio más alto del último año", lambda i: i["p"] >= i["max252"])
for _v in (20, 40):
    _regla("lejos_maximo_%d" % _v, "Está más de un %d %% por debajo de su máximo del año" % _v,
           lambda i, v=_v: i["p"] <= i["max252"] * (1 - v / 100))
for _v in (30, 20):
    _regla("rsi_bajo_%d" % _v, "RSI por debajo de %d (muy castigada)" % _v, lambda i, v=_v: i["rsi"] < v)
for _v in (70, 80):
    _regla("rsi_alto_%d" % _v, "RSI por encima de %d (muy subida)" % _v, lambda i, v=_v: i["rsi"] > v)
_regla("cruce_media50_arriba", "Cruza hacia arriba su media de 50 días", lambda i: (i["prev"] < i["sma50"]) & (i["sma50"] < i["p"]))
_regla("cruce_media50_abajo", "Cruza hacia abajo su media de 50 días", lambda i: (i["prev"] > i["sma50"]) & (i["sma50"] > i["p"]))
_regla("cruce_media200_arriba", "Cruza hacia arriba su media de 200 días", lambda i: (i["prev"] < i["sma200"]) & (i["sma200"] < i["p"]))
# Fuerza a medio y largo plazo (el «momentum», de lo más estudiado en bolsa)
_regla("fuerza_3m_15", "Sube más de un 15 % en 3 meses y está sobre su media de 50 días", lambda i: (i["r63"] >= 0.15) & (i["p"] > i["sma50"]))
_regla("fuerza_6m_25", "Sube más de un 25 % en 6 meses y está sobre su media de 200 días", lambda i: (i["r126"] >= 0.25) & (i["p"] > i["sma200"]))
_regla("fuerza_12m_40", "Sube más de un 40 % en un año y está sobre su media de 200 días", lambda i: (i["r252"] >= 0.40) & (i["p"] > i["sma200"]))
_regla("top10_6m", "Está entre el 10 % de empresas que más han subido en 6 meses", lambda i: i["pc126"] >= 0.9)
_regla("top10_12m", "Está entre el 10 % de empresas que más han subido en un año", lambda i: i["pc252"] >= 0.9)
_regla("peores10_12m", "Está entre el 10 % de empresas que más han caído en un año", lambda i: i["pc252"] <= 0.1)
_regla("gana_indice_6m", "Lleva 6 meses ganando al S&P 500 por más de 15 puntos", lambda i: i["rs126"] >= 0.15)
# Volumen: cuántas acciones se movieron ayer comparado con lo normal (los saltos con muchísimo volumen
# suelen ser el día de los resultados trimestrales)
_regla("ayer_sube_con_volumen", "Ayer subió más de un 3 % con el doble de volumen de lo normal",
       lambda i: (i["dpa"] >= 0.03) & (i["vr"] >= 2))
_regla("ayer_cae_con_volumen", "Ayer cayó más de un 3 % con el doble de volumen de lo normal",
       lambda i: (i["dpa"] <= -0.03) & (i["vr"] >= 2))
_regla("salto_resultados_arriba", "Ayer saltó más de un 6 % con el triple de volumen (suele ser por unos buenos resultados)",
       lambda i: (i["dpa"] >= 0.06) & (i["vr"] >= 3))
_regla("salto_resultados_abajo", "Ayer se hundió más de un 6 % con el triple de volumen (suele ser por unos malos resultados)",
       lambda i: (i["dpa"] <= -0.06) & (i["vr"] >= 3))

NOMBRES = {rid: n for rid, n, _ in REGLAS}
IDS = [rid for rid, _, _ in REGLAS]
CONTEXTOS = ("sobre200", "bajo200")
NOMBRE_CONTEXTO = {"sobre200": "por encima de su media de 200 días", "bajo200": "por debajo de su media de 200 días"}
BASES = ("alcista", "bajista")


def regimenes(con_vix):
    return ("alcista_calma", "alcista_nervios", "bajista_calma", "bajista_nervios") if con_vix else BASES


def base(reg):
    return reg.split("_")[0]


def nombre_regimen(reg):
    return reg.replace("_", " y con ").replace("con calma", "en calma")


# ---------------------------------------------------------------- indicadores
def tabla(c, v=None):
    """Indicadores de cada día. c: cierres; v: volúmenes (o None). En el día t solo se usa lo conocido hasta t
    (el precio de t incluido; el volumen, solo hasta t-1, porque durante la sesión aún no está completo)."""
    c = np.asarray(c, dtype=float)
    N = len(c)
    T = {"p": c}

    def lag(x, k):
        o = np.full(N, NAN)
        if N > k:
            o[k:] = x[:-k]
        return o

    prev = lag(c, 1)
    T["prev"] = prev
    with np.errstate(divide="ignore", invalid="ignore"):
        T["dp"] = c / prev - 1
        for k in (5, 20, 63, 126, 252):
            T["r%d" % k] = c / lag(c, k) - 1
        T["dpa"] = prev / lag(c, 2) - 1

    def media(x, k):                      # media de x[t-k:t] (sin el día t)
        o = np.full(N, NAN)
        if N > k:
            o[k:] = ventanas(x[:-1], k).mean(axis=1)
        return o

    def extremo(x, k, f):
        o = np.full(N, NAN)
        if N > k:
            o[k:] = f(ventanas(x[:-1], k), axis=1)
        return o

    T["sma20"], T["sma50"], T["sma200"] = media(c, 20), media(c, 50), media(c, 200)
    T["max20"], T["min20"] = extremo(c, 20, np.max), extremo(c, 20, np.min)
    T["max252"] = extremo(c, 252, np.max)
    # RSI de 14 días (con el precio de hoy)
    rsi = np.full(N, NAN)
    if N > 14:
        d = np.diff(c)
        G = np.concatenate([[0.0], np.cumsum(np.where(d > 0, d, 0.0))])
        L = np.concatenate([[0.0], np.cumsum(np.where(d < 0, -d, 0.0))])
        t = np.arange(14, N)
        g, l = G[t] - G[t - 14], L[t] - L[t - 14]
        with np.errstate(divide="ignore", invalid="ignore"):
            rsi[14:] = np.where(l == 0, 100.0, 100 - 100 / (1 + g / l))
    T["rsi"] = rsi
    # Lo que suele moverse en un día (desviación de las 20 últimas sesiones, sin hoy)
    with np.errstate(divide="ignore", invalid="ignore"):
        R = c / prev - 1
    sig = np.full(N, NAN)
    if N > 21:
        sig[21:] = np.std(ventanas(R[1:-1], 20), axis=1)
    T["sigma"] = sig
    # Volumen de ayer comparado con la media de los 20 días anteriores
    vr = np.full(N, NAN)
    if v is not None and N > 22:
        v = np.asarray(v, dtype=float)
        v = np.where(v > 0, v, NAN)
        ayer = lag(v, 1)
        antes = np.full(N, NAN)
        antes[22:] = np.nanmean(ventanas(v[:-2], 20), axis=1)[1:] if N > 22 else NAN
        with np.errstate(divide="ignore", invalid="ignore"):
            vr = ayer / antes
    T["vr"] = vr
    for k in ("pc126", "pc252", "rs126"):
        T.setdefault(k, np.full(N, NAN))
    return T


def percentiles(M):
    """M: matriz empresas × días. Devuelve el percentil (0 a 1) de cada empresa dentro de su día."""
    P = np.full(M.shape, NAN)
    for t in range(M.shape[1]):
        col = M[:, t]
        ok = ~np.isnan(col)
        n = ok.sum()
        if n >= 20:
            orden = col[ok].argsort().argsort()
            P[ok, t] = orden / (n - 1)
    return P


def ultimo(T):
    """Indicadores del último día como números normales."""
    return {k: float(x[-1]) for k, x in T.items()}


def senales(fila):
    """Reglas que se cumplen (fila: indicadores de un día)."""
    return [rid for rid, _, f in REGLAS if bool(f(fila))]


def matriz_senales(T):
    """Para la prueba: matriz reglas × días de True/False."""
    with np.errstate(invalid="ignore"):
        return np.array([np.asarray(f(T), dtype=bool) for _, _, f in REGLAS])


def contexto(fila):
    p, m = fila.get("p"), fila.get("sma200")
    if p is None or m is None or p != p or m != m:
        return None
    return "sobre200" if p > m else "bajo200"


def regimen(hist_spy, p_spy, vix=None, con_vix=False):
    if len(hist_spy) < 200 or not p_spy:
        b = "alcista"
    else:
        b = "alcista" if p_spy > sum(hist_spy[-200:]) / 200 else "bajista"
    if not con_vix:
        return b
    return b + ("_nervios" if vix and vix >= VIX_NERVIOS else "_calma")


# ---------------------------------------------------------------- salidas
def salir(p0, camino, sid, sigma=None):
    """camino: cierres de los días siguientes. (rendimiento, días) o None si aún no se sabe."""
    g, pe, d = params(sid, sigma)
    for k, c in enumerate(camino[:d], 1):
        r = c / p0 - 1
        if r >= g or r <= -pe or k == d:
            return r, k
    return None


def ventaja(p0, camino, spy0, camino_spy, sid, coste, sigma=None):
    """Lo que habría ganado esta forma de vender MENOS lo que hizo el S&P 500 esos días. (ventaja, días) o None."""
    r = salir(p0, camino, sid, sigma)
    if r is None or len(camino_spy) < r[1]:
        return None
    return r[0] - coste - (camino_spy[r[1] - 1] / spy0 - 1), r[1]


# ---------------------------------------------------------------- lo aprendido
# Clave: «regla[@contexto]|régimen|salida». Valor: [casos, suma de ventajas, casos ganados] (con olvido).
def clave(regla, reg, sid):
    return "%s|%s|%s" % (regla, reg, sid)


def con_contexto(rid, ctx):
    return [rid, rid + "@" + ctx] if ctx else [rid]


def anotar(est, regla, reg, sid, rend, rec=None):
    for m in (est, rec):
        if m is None:
            continue
        e = m.setdefault(clave(regla, reg, sid), [0.0, 0.0, 0.0])
        e[0] += 1
        e[1] += rend
        e[2] += 1 if rend > 0 else 0


def olvidar(est, rec=None):
    for m, f in ((est, OLVIDO), (rec, OLVIDO_CORTO)):
        if m is None:
            continue
        for e in m.values():
            e[0] *= f
            e[1] *= f
            e[2] *= f


def puntuacion(e):
    return e[1] / (e[0] + FRENO)


def _stats(m, regla, reg, sid, regs):
    """reg puede ser un régimen, una base (alcista/bajista, que junta calma y nervios) o «todos»."""
    if reg in regs:
        return m.get(clave(regla, reg, sid), [0, 0, 0])
    tot = [0.0, 0.0, 0.0]
    for r in regs:
        if reg == "todos" or base(r) == reg:
            e = m.get(clave(regla, r, sid))
            if e:
                tot = [tot[0] + e[0], tot[1] + e[1], tot[2] + e[2]]
    return tot


def _pasa(est, rec, regla, reg, sid, regs):
    e = _stats(est, regla, reg, sid, regs)
    if e[0] < CASOS_MINIMOS or puntuacion(e) <= 0:
        return None
    if rec is not None:
        r = _stats(rec, regla, reg, sid, regs)
        if r[0] < CASOS_RECIENTES or puntuacion(r) <= 0:
            return None
    return (puntuacion(e), sid, e, reg)


def fiable(est, regla, reg, rec=None, salidas=None, regs=BASES):
    """La mejor forma de vender que gana al índice en las dos memorias: primero en este tipo de mercado;
    si ahí aún no hay casos, en su base (alcista/bajista) y si no, en todos. (puntuación, sid, stats, dónde) o None."""
    salidas = salidas or FIJAS
    escalones = [reg] + ([base(reg)] if base(reg) != reg else []) + ["todos"]
    for donde in escalones:
        if not any(_stats(est, regla, donde, sid, regs)[0] >= CASOS_MINIMOS for sid in salidas):
            continue
        mejores = [x for x in (_pasa(est, rec, regla, donde, sid, regs) for sid in salidas) if x]
        return max(mejores, key=lambda x: x[0]) if mejores else None
    return None


def mejor_de(est, rec, rid, ctx, reg, salidas=None, regs=BASES):
    """Con contexto primero (más concreto) y, si no se fía, la regla sola. (puntuación, sid, stats, dónde, clave) o None."""
    for k in reversed(con_contexto(rid, ctx)):
        f = fiable(est, k, reg, rec, salidas, regs)
        if f:
            return f + (k,)
    return None


def resumen_reglas(est, rec=None, salidas=None, regs=BASES):
    """Para la web: por regla y por mercado alcista/bajista, su mejor forma de vender, casos, media y si se fía."""
    salidas = salidas or FIJAS
    out = {}
    for rid, nombre, _ in REGLAS:
        fila = {"nombre": nombre}
        for b in BASES:
            f = fiable(est, rid, b, rec, salidas, regs)
            ctxs = [c for c in CONTEXTOS if fiable(est, rid + "@" + c, b, rec, salidas, regs)]
            if f:
                sid = f[1]
            else:
                cand = [(puntuacion(e), s) for s in salidas for e in [_stats(est, rid, b, s, regs)] if e[0] > 0]
                if not cand:
                    continue
                sid = max(cand)[1]
            e = _stats(est, rid, b, sid, regs)
            if e[0] <= 0:
                continue
            x = {"casos": round(e[0], 1), "media": round(e[1] / e[0], 5), "acierta": round(e[2] / e[0], 3),
                 "salida": sid, "fiable": bool(f) or bool(ctxs)}
            if ctxs:
                x["contextos"] = ctxs
            if rec is not None:
                r = _stats(rec, rid, b, sid, regs)
                x["rec_casos"] = round(r[0], 1)
                x["rec_media"] = round(r[1] / r[0], 5) if r[0] > 0 else None
            fila[b] = x
        out[rid] = fila
    return out
