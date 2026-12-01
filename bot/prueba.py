#!/usr/bin/env python3
"""Prueba del bot con 10 años de historia, día a día y sin mirar el futuro.

1. Descarga de Yahoo Finance 10 años de cierres (con dividendos) y volumen de todas las empresas del bot
   (las del S&P 500, las grandes y las tuyas) y del índice del miedo (VIX).
2. Calcula cada día las señales de todas las reglas y lo que habría pasado con cada forma de vender.
3. Recorre la historia día a día. Cada día el bot solo sabe lo que ya ha pasado: aprende de las señales cuyo
   resultado ya se conoce y compra y vende con lo aprendido. El primer año solo aprende.
4. Lo hace a la vez con varias versiones del bot (más o menos empresas, reglas, contexto, VIX, salidas,
   tamaño) para ver qué mejora de verdad, y elige la mejor.
5. Guarda el resultado en bot/prueba.json para la web.
6. Con --reaprender, cambia la memoria del bot en vivo por lo aprendido aquí (sin tocar lo que tiene ni
   sus operaciones) y le dice qué versión usar.

Es una simulación con dinero ficticio: no es una recomendación de inversión.
"""
import gzip, json, os, sys, time, warnings
from datetime import datetime
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import motor, yahoo  # noqa: E402

warnings.simplefilter("ignore")
AQUI = os.path.dirname(os.path.abspath(__file__))
CACHE = os.environ.get("BOT_CACHE", "/tmp/bot-historia-10a.json")
INICIO = 252                       # el primer año solo aprende


# ---------------------------------------------------------------- datos
def descargar(syms):
    datos = {}
    if os.path.exists(CACHE) and time.time() - os.path.getmtime(CACHE) < 20 * 3600:
        with open(CACHE) as f:
            datos = json.load(f)
    faltan = [s for s in syms if s not in datos]
    if faltan:
        print("Descargando %d de %d…" % (len(faltan), len(syms)), flush=True)
    for i, s in enumerate(faltan):
        try:
            datos[s] = yahoo.historia(s, "10y", ajustado=True)
        except Exception as e:
            print("  %s: no se ha podido (%s)" % (s, e), flush=True)
        time.sleep(0.25)
        if i % 100 == 99:
            print("  %d/%d" % (i + 1, len(faltan)), flush=True)
            with open(CACHE, "w") as f:
                json.dump(datos, f)
    with open(CACHE, "w") as f:
        json.dump(datos, f)
    return datos


def matrices(datos, syms, cal):
    pos = {f: i for i, f in enumerate(cal)}
    N = len(cal)
    C = np.full((len(syms), N), np.nan)
    V = np.full((len(syms), N), np.nan)
    B = np.full((len(syms), N), np.nan)          # cierre normal (sin ajustar por dividendos), si lo hay
    for k, s in enumerate(syms):
        for x in datos[s]:
            i = pos.get(x[0])
            if i is not None:
                C[k, i], V[k, i] = x[1], x[2]
                B[k, i] = x[3] if len(x) > 3 else x[1]
        ok = np.where(~np.isnan(C[k]))[0]
        if len(ok):                   # rellena huecos sueltos con el cierre anterior
            a, b = ok[0], ok[-1]
            for i in range(a + 1, b + 1):
                if np.isnan(C[k, i]):
                    C[k, i] = C[k, i - 1]
    return C, V, B


def caminos(c):
    """Matriz días × 30: rendimiento k días después (NaN si no hay datos)."""
    N = len(c)
    P = np.full((N, motor.MAX_DIAS), np.nan)
    for k in range(1, motor.MAX_DIAS + 1):
        P[:N - k, k - 1] = c[k:] / c[:N - k] - 1
    return P


def resultados(P, PS, sig, coste):
    """Para cada forma de vender: ventaja frente al S&P 500 y días hasta vender, para cada día de entrada."""
    N = P.shape[0]
    out = []
    filas = np.arange(N)
    for sid in motor.SALIDAS:
        tipo, g, p, d = motor.SALIDAS[sid]
        if tipo == "fija":
            G, L = np.full(N, g), np.full(N, p)
        else:
            s10 = np.clip(np.where(np.isnan(sig), 0.02, sig) * np.sqrt(10), 0.02, 0.40)
            G, L = g * s10, np.minimum(p * s10, 0.5)
        Pd = P[:, :d]
        with np.errstate(invalid="ignore"):
            hit = (Pd >= G[:, None]) | (Pd <= -L[:, None])
        hit[:, d - 1] |= ~np.isnan(Pd[:, d - 1])
        alguno = hit.any(axis=1)
        k = hit.argmax(axis=1)
        r = Pd[filas, k]
        rs = PS[filas, k]
        ok = alguno & ~np.isnan(r) & ~np.isnan(rs)
        dias = np.where(ok, k + 1, 0)
        out.append((np.where(ok, r - coste - rs, 0.0), dias))
    return out


def max_caida(vals):
    pico, peor = vals[0], 0.0
    for v in vals:
        pico = max(pico, v)
        peor = min(peor, v / pico - 1)
    return peor


# ---------------------------------------------------------------- aprendizaje rápido (para la prueba)
class Memoria:
    """Lo aprendido como matrices [regla, contexto(0 sola, 1 sobre, 2 bajo), régimen(4), salida(24)].
    El olvido se aplica de golpe con potencias (es lo mismo que olvidar un poco cada día)."""
    def __init__(self):
        forma = (len(motor.REGLAS), 3, 4, len(motor.SALIDAS))
        self.L = [np.zeros(forma) for _ in range(3)]      # casos, suma, ganados (memoria larga)
        self.R = [np.zeros(forma) for _ in range(3)]      # memoria corta

    def anotar(self, t, idx, vals):
        fl, fr = motor.OLVIDO ** (-t), motor.OLVIDO_CORTO ** (-t)
        uno = np.ones(len(vals))
        for M, f in ((self.L, fl), (self.R, fr)):
            np.add.at(M[0], idx, uno * f)
            np.add.at(M[1], idx, vals * f)
            np.add.at(M[2], idx, (vals > 0) * f)

    def stats(self, t, ri, cx):
        fl, fr = motor.OLVIDO ** t, motor.OLVIDO_CORTO ** t
        return [m[ri, cx] * fl for m in self.L], [m[ri, cx] * fr for m in self.R]


SALIDA_IDX = {s: i for i, s in enumerate(motor.SALIDAS)}
FIJ = np.array([SALIDA_IDX[s] for s in motor.FIJAS])
VOL = np.array([SALIDA_IDX[s] for s in motor.POR_VOL])


def evaluar(mem, t, ri, cx, reg4, cfg_var):
    """Igual que motor.fiable pero con matrices. Devuelve (puntuación, índice de salida, casos, media) o None."""
    L, R = mem.stats(t, ri, cx)
    cols = VOL if cfg_var["salidas"] == "vol" else FIJ
    if cfg_var["vix"]:
        niveles = [[reg4], [reg4 - reg4 % 2, reg4 - reg4 % 2 + 1], [0, 1, 2, 3]]
    else:
        b = reg4 - reg4 % 2
        niveles = [[b, b + 1], [0, 1, 2, 3]]
    for regs in niveles:
        n = L[0][regs][:, cols].sum(axis=0)
        if not (n >= motor.CASOS_MINIMOS).any():
            continue
        s = L[1][regs][:, cols].sum(axis=0)
        nr = R[0][regs][:, cols].sum(axis=0)
        sr = R[1][regs][:, cols].sum(axis=0)
        p = s / (n + motor.FRENO)
        pr = sr / (nr + motor.FRENO)
        ok = (n >= motor.CASOS_MINIMOS) & (p > 0) & (nr >= motor.CASOS_RECIENTES) & (pr > 0)
        if not ok.any():
            return None
        j = int(np.argmax(np.where(ok, p, -np.inf)))
        return float(p[j]), int(cols[j]), float(n[j]), float(s[j] / n[j])
    return None


# ---------------------------------------------------------------- versiones del bot que se comparan
VERSIONES = [
    # nombre, empresas, reglas nuevas, contexto, vix, salidas, tamaño
    ("Como antes: ~110 empresas y 22 reglas", "110", False, False, False, "fija", "igual"),
    ("Con las ~510 empresas", "todas", False, False, False, "fija", "igual"),
    ("+ reglas nuevas (fuerza, volumen, resultados)", "todas", True, False, False, "fija", "igual"),
    ("+ salidas por volatilidad (sin contexto)", "todas", True, False, False, "vol", "igual"),
    ("+ salidas por volatilidad + más dinero si confía más (sin contexto)", "todas", True, False, False, "vol", "confianza"),
    ("+ contexto (tendencia larga de cada empresa)", "todas", True, True, False, "fija", "igual"),
]
for _vix in (False, True):
    for _sal in ("fija", "vol"):
        for _tam in ("igual", "confianza"):
            if not _vix and _sal == "fija" and _tam == "igual":
                continue
            nombre = "+ contexto" + (" + VIX" if _vix else "") + (" + salidas por volatilidad" if _sal == "vol" else "") + \
                     (" + más dinero si confía más" if _tam == "confianza" else "")
            VERSIONES.append((nombre, "todas", True, True, _vix, _sal, _tam))


class Cartera:
    def __init__(self, cap, v):
        self.nombre, self.univ = v[0], v[1]
        self.cfg = {"nuevas": v[2], "ctx": v[3], "vix": v[4], "salidas": v[5], "tam": v[6]}
        self.efectivo, self.pos, self.ops, self.curva = float(cap), {}, [], []
        self.invertido = 0.0


def main():
    reaprender = "--reaprender" in sys.argv
    with open(os.path.join(AQUI, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    base110 = list(dict.fromkeys(cfg["tuyas"] + cfg["grandes"]))
    todas = list(dict.fromkeys(base110 + ([] if os.environ.get("BOT_SOLO110") else cfg.get("sp500", []))))
    datos = descargar(todas + ["^VIX"])
    ahora_ny = datetime.now(yahoo.NY)
    if ahora_ny.weekday() < 5 and ahora_ny.hour < 16:      # con la bolsa abierta, el día de hoy aún no ha cerrado
        hoy_ny = ahora_ny.strftime("%Y-%m-%d")
        datos = {s: [x for x in v if x[0] < hoy_ny] for s, v in datos.items()}
    if "SPY" not in datos:
        raise SystemExit("Sin datos del S&P 500 no se puede hacer la prueba.")
    cal = [x[0] for x in datos["SPY"]]
    N = len(cal)
    syms = [s for s in todas if s in datos and len(datos[s]) > 60]
    sin_datos = [s for s in todas if s not in syms]
    print("Calendario %s → %s (%d días). %d empresas con datos; sin datos: %s" % (cal[0], cal[-1], N, len(syms), sin_datos or "ninguna"), flush=True)
    C, V, B = matrices(datos, syms, cal)
    S = len(syms)
    idx = {s: i for i, s in enumerate(syms)}
    en110 = np.array([s in set(base110) for s in syms])
    vix = np.full(N, np.nan)
    if "^VIX" in datos:
        pv = {x[0]: x[1] for x in datos["^VIX"]}
        ult = np.nan
        for t, f in enumerate(cal):
            ult = pv.get(f, ult)
            vix[t] = ult
    spy = C[idx["SPY"]]

    # Tipo de mercado de cada día (4 tipos; sin VIX se juntan de dos en dos)
    reg4 = np.zeros(N, dtype=int)
    for t in range(N):
        b = 0 if t < 200 or spy[t] > np.nanmean(spy[t - 200:t]) else 1
        reg4[t] = b * 2 + (1 if vix[t] == vix[t] and vix[t] >= motor.VIX_NERVIOS else 0)

    # 1) Indicadores de todas las empresas
    t0 = time.time()
    TT = []
    for k in range(S):
        c = C[k]
        ok = np.where(~np.isnan(c))[0]
        T = {}
        if len(ok) > 30:
            a = ok[0]
            Tk = motor.tabla(c[a:], V[k, a:])
            for nom, arr in Tk.items():
                full = np.full(N, np.nan)
                full[a:] = arr
                T[nom] = full
        TT.append(T)
    vacio = np.full(N, np.nan)
    R126 = np.array([T.get("r126", vacio) for T in TT])
    R252 = np.array([T.get("r252", vacio) for T in TT])
    P126, P252 = motor.percentiles(R126), motor.percentiles(R252)
    for k, T in enumerate(TT):
        if T:
            T["pc126"], T["pc252"] = P126[k], P252[k]
            T["rs126"] = T["r126"] - TT[idx["SPY"]]["r126"]
    print("Indicadores en %.0f s." % (time.time() - t0), flush=True)

    # 2) Señales y su resultado con cada forma de vender
    cap, com = cfg["capital"], cfg["comision"]
    coste = 2 * com / (cap / cfg["max_posiciones"])
    PS = caminos(spy)
    NR, NE = len(motor.REGLAS), len(motor.SALIDAS)
    ev_dia, ev_idx, ev_val, ev_110 = [], [], [], []
    senales_dia = [[] for _ in range(N)]          # (empresa, regla, contexto) que se cumplen ese día
    pendientes = []
    for k in range(S):
        T = TT[k]
        if not T or syms[k] == "SPY":
            continue
        M = motor.matriz_senales(T)
        ctx = np.where(T["p"] > T["sma200"], 1, np.where(T["p"] <= T["sma200"], 2, 0))
        P = caminos(C[k])
        res = resultados(P, PS, T["sigma"], coste)
        for ri in range(NR):
            ultima = -10 ** 9
            for t in np.where(M[ri])[0]:
                if t - ultima < motor.SEPARACION:
                    continue
                ultima = t
                cx = int(ctx[t])
                senales_dia[t].append((k, ri, cx))
                for e, (vals, dias) in enumerate(res):
                    if dias[t] == 0:
                        continue
                    for slot in ((0, cx) if cx else (0,)):
                        ev_dia.append(t + dias[t])
                        ev_idx.append(((ri * 3 + slot) * 4 + reg4[t]) * NE + e)
                        ev_val.append(vals[t])
                        ev_110.append(en110[k])
                if t > N - 45:
                    faltan = [e for e in range(len(motor.SALIDAS)) if res[e][1][t] == 0]
                    if faltan:
                        pendientes.append({"sym": syms[k], "regla": motor.IDS[ri], "ctx": motor.CONTEXTOS[cx - 1] if cx else None,
                                           "regimen4": int(reg4[t]), "fecha": cal[t], "precio": round(float(B[k, t]), 4),
                                           "spy": round(float(B[idx["SPY"], t]), 4), "sigma": round(float(T["sigma"][t]), 5) if T["sigma"][t] == T["sigma"][t] else None,
                                           "faltan": faltan})
    ev_dia, ev_idx, ev_val, ev_110 = (np.array(ev_dia), np.array(ev_idx), np.array(ev_val), np.array(ev_110, dtype=bool))
    orden = np.argsort(ev_dia, kind="stable")
    ev_dia, ev_idx, ev_val, ev_110 = ev_dia[orden], ev_idx[orden], ev_val[orden], ev_110[orden]
    print("Señales y resultados en %.0f s: %d resultados por aprender." % (time.time() - t0, len(ev_dia)), flush=True)

    # 3) Recorrido día a día con todas las versiones a la vez
    mem = {"todas": Memoria(), "110": Memoria()}
    forma = mem["todas"].L[0].shape
    carteras = [Cartera(cap, v) for v in VERSIONES]
    sec = cfg.get("sectores", {})
    viejas = set(range(22))
    p0 = spy[INICIO]
    u_spy = (cap - com) / p0
    tuyas = [s for s in cfg["tuyas"] if s != "SPY" and s in idx and C[idx[s], INICIO] == C[idx[s], INICIO]]
    u_ig = {s: (cap / len(tuyas) - com) / C[idx[s], INICIO] for s in tuyas}
    todas_ini = [k for k in range(S) if syms[k] != "SPY" and C[k, INICIO] == C[k, INICIO]]
    u_univ = {k: (cap / len(todas_ini)) / C[k, INICIO] for k in todas_ini}
    ult = C[:, 0].copy()
    j = 0
    base_curva = []
    for t in range(N):
        while j < len(ev_dia) and ev_dia[j] <= t - 1:
            j2 = j
            while j2 < len(ev_dia) and ev_dia[j2] == ev_dia[j]:
                j2 += 1
            ii = np.unravel_index(ev_idx[j:j2], forma)
            mem["todas"].anotar(t, ii, ev_val[j:j2])
            m110 = ev_110[j:j2]
            if m110.any():
                mem["110"].anotar(t, tuple(x[m110] for x in ii), ev_val[j:j2][m110])
            j = j2
        hoy = C[:, t]
        ult = np.where(np.isnan(hoy), ult, hoy)
        if t < INICIO:
            continue
        evaluados = {}
        for cart in carteras:
            vendidas = set()
            for k in list(cart.pos):
                q = cart.pos[k]
                if hoy[k] != hoy[k]:
                    continue
                q["dias"] += 1
                r = hoy[k] / q["precio"] - 1
                if r >= q["g"] or r <= -q["p"] or q["dias"] >= q["d"]:
                    neto = q["acciones"] * hoy[k] - com
                    cart.efectivo += neto
                    cart.ops.append({"fecha": cal[t], "sym": syms[k], "regla": motor.IDS[q["ri"]], "dias": q["dias"],
                                     "resultado": neto - q["coste"], "pct": (neto - q["coste"]) / q["coste"]})
                    del cart.pos[k]
                    vendidas.add(k)
            total = cart.efectivo + sum(q["acciones"] * ult[k] for k, q in cart.pos.items())
            if len(cart.pos) < cfg["max_posiciones"]:
                cands = []
                for k, ri, cx in senales_dia[t]:
                    if cart.univ == "110" and not en110[k]:
                        continue
                    if not cart.cfg["nuevas"] and ri not in viejas:
                        continue
                    mejor = None
                    for slot in ((cx, 0) if cart.cfg["ctx"] and cx else (0,)):
                        clave_ev = (cart.univ, ri, slot, cart.cfg["vix"], cart.cfg["salidas"])
                        if clave_ev not in evaluados:
                            evaluados[clave_ev] = evaluar(mem[cart.univ], t, ri, slot, int(reg4[t]), cart.cfg)
                        if evaluados[clave_ev]:
                            mejor = evaluados[clave_ev]
                            break
                    if mejor:
                        cands.append((mejor[0], k, ri, mejor))
                cands.sort(key=lambda x: -x[0])
                for punt, k, ri, mejor in cands:
                    if k in cart.pos or k in vendidas or len(cart.pos) >= cfg["max_posiciones"]:
                        continue
                    if sum(1 for q in cart.pos.values() if q["ri"] == ri) >= cfg.get("max_por_regla", 99):
                        continue
                    s = syms[k]
                    if sec.get(s) != "Índice" and sum(1 for x in cart.pos if sec.get(syms[x]) == sec.get(s)) >= cfg.get("max_por_sector", 99):
                        continue
                    gasto = total / cfg["max_posiciones"]
                    if cart.cfg["tam"] == "confianza":
                        gasto *= min(1.5, max(0.5, 0.5 + punt / 0.01))
                    gasto = min(gasto, cart.efectivo)
                    if gasto < cfg["minimo_compra"]:
                        break
                    sid = list(motor.SALIDAS)[mejor[1]]
                    g, p, d = motor.params(sid, TT[k]["sigma"][t])
                    cart.efectivo -= gasto
                    cart.pos[k] = {"acciones": (gasto - com) / hoy[k], "precio": hoy[k], "coste": gasto, "ri": ri,
                                   "g": g, "p": p, "d": d, "dias": 0}
            en_acc = sum(q["acciones"] * ult[k] for k, q in cart.pos.items())
            vb = cart.efectivo + en_acc
            cart.invertido += en_acc / vb
            cart.curva.append(vb)
        base_curva.append([cal[t], u_spy * ult[idx["SPY"]], sum(u * ult[idx[s]] for s, u in u_ig.items()),
                           sum(u * ult[k] for k, u in u_univ.items())])
    print("Recorrido en %.0f s." % (time.time() - t0), flush=True)

    # 4) Resultados y elección
    n = len(base_curva)
    def cagr(v1):
        return (v1 / cap) ** (252 / n) - 1
    filas = []
    mitad = n // 2
    def tramo(cv, a, b):
        return (cv[b - 1] / cv[a]) ** (252 / (b - a)) - 1
    fs0 = [c[1] for c in base_curva]
    spy1, spy2 = tramo(fs0, 0, mitad), tramo(fs0, mitad, n)
    for cart in carteras:
        m1, m2 = tramo(cart.curva, 0, mitad), tramo(cart.curva, mitad, n)
        filas.append({"nombre": cart.nombre, "final": cart.curva[-1], "anual": cagr(cart.curva[-1]),
                      "caida": max_caida(cart.curva), "ops": len(cart.ops), "m1": m1, "m2": m2,
                      "calmar": cagr(cart.curva[-1]) / max(0.05, -max_caida(cart.curva))})
        print("  %-75s %9.0f $  %+5.1f %%/año  caída %5.1f %%  mitades %+5.1f / %+5.1f %%  %d ops" % (
            cart.nombre, cart.curva[-1], cagr(cart.curva[-1]) * 100, max_caida(cart.curva) * 100, m1 * 100, m2 * 100, len(cart.ops)))
    print("  (S&P 500 por mitades: %+5.1f / %+5.1f %%)" % (spy1 * 100, spy2 * 100))
    fs = [c[1] for c in base_curva]
    fu = [c[3] for c in base_curva]
    print("  S&P 500: %.0f $ (%+.1f %%/año, caída %.1f %%) | Todas a partes iguales: %.0f $ (%+.1f %%/año)" % (
        fs[-1], cagr(fs[-1]) * 100, max_caida(fs) * 100, fu[-1], cagr(fu[-1]) * 100))
    # La elegida: entre las que ganan al S&P 500 en las dos mitades de la prueba, la que más gana por cada punto
    # de caída (rentabilidad al año / peor caída). Así no se elige una que solo acertó en una época.
    elegibles = [i for i, c in enumerate(carteras) if c.cfg["nuevas"] and filas[i]["m1"] > spy1 and filas[i]["m2"] > spy2] \
        or [i for i, c in enumerate(carteras) if c.cfg["nuevas"]]
    ib = max(elegibles, key=lambda i: filas[i]["calmar"])
    best = carteras[ib]
    print("Elegida: %s" % best.nombre, flush=True)
    top = sorted(best.ops, key=lambda o: -o["resultado"])
    tot = sum(o["resultado"] for o in best.ops)
    print("  Resultado de todas las ventas: %.0f $. Las 10 mejores: %.0f $ (%s)" % (
        tot, sum(o["resultado"] for o in top[:10]), ", ".join("%s %s %+.0f%%" % (o["sym"], o["fecha"][:7], o["pct"] * 100) for o in top[:10])))

    curva = [[base_curva[i][0], best.curva[i], base_curva[i][1], base_curva[i][2]] for i in range(n)]
    anual = {}
    for c in curva:
        anual.setdefault(c[0][:4], []).append(c)
    anios, previo = [], [None, cap, cap, cap]
    for a in sorted(anual):
        u = anual[a][-1]
        anios.append({"anio": a, "bot": u[1] / previo[1] - 1, "spy": u[2] / previo[2] - 1, "iguales": u[3] / previo[3] - 1})
        previo = u
    ops = best.ops
    por_regla = {}
    for o in ops:
        x = por_regla.setdefault(o["regla"], {"n": 0, "ganadas": 0, "resultado": 0.0})
        x["n"] += 1
        x["ganadas"] += 1 if o["resultado"] > 0 else 0
        x["resultado"] += o["resultado"]
    for x in por_regla.values():
        x["resultado"] = round(x["resultado"], 2)
    semanal = [curva[i] for i in range(0, n, 5)] + ([curva[-1]] if (n - 1) % 5 else [])
    serie = lambda k: [c[k] for c in curva]
    prueba = {
        "generado": datetime.now(yahoo.NY).isoformat(timespec="minutes"),
        "desde": cal[0], "opera_desde": cal[INICIO], "hasta": cal[-1], "capital": cap, "comision": com,
        "empresas": len(syms), "iguales_empresas": tuyas, "sin_datos": sin_datos,
        "version": best.nombre, "modelo": best.cfg,
        "final": {"bot": round(curva[-1][1], 2), "spy": round(curva[-1][2], 2), "iguales": round(curva[-1][3], 2), "todas": round(fu[-1], 2)},
        "anual_medio": {"bot": cagr(curva[-1][1]), "spy": cagr(curva[-1][2]), "iguales": cagr(curva[-1][3]), "todas": cagr(fu[-1])},
        "peor_caida": {"bot": max_caida(serie(1)), "spy": max_caida(serie(2)), "iguales": max_caida(serie(3)), "todas": max_caida(fu)},
        "operaciones": len(ops), "ganadoras": sum(1 for o in ops if o["resultado"] > 0),
        "media_operacion": sum(o["pct"] for o in ops) / len(ops) if ops else 0,
        "en_acciones": best.invertido / max(1, n), "max_por_regla": cfg.get("max_por_regla"), "max_por_sector": cfg.get("max_por_sector"),
        "mejor": max(ops, key=lambda o: o["pct"]) if ops else None, "peor": min(ops, key=lambda o: o["pct"]) if ops else None,
        "anios": anios, "por_regla": por_regla,
        "curva": [[c[0], round(c[1], 2), round(c[2], 2), round(c[3], 2)] for c in semanal],
        "concentracion": {"total": round(tot, 2), "top10": round(sum(o["resultado"] for o in top[:10]), 2),
                          "lista": [[o["sym"], o["fecha"], round(o["pct"], 4)] for o in top[:10]]},
        "variantes": {"calculado": cal[-1], "elegida": best.nombre,
                      "filas": [[f["nombre"], round(f["final"]), round(f["caida"], 3), round(f["anual"], 4), f["ops"]] for f in filas]},
    }
    for k in ("mejor", "peor"):
        if prueba[k]:
            prueba[k] = {x: (round(v, 4) if isinstance(v, float) else v) for x, v in prueba[k].items()}
    with open(os.path.join(AQUI, "prueba.json"), "w", encoding="utf-8") as f:
        json.dump(prueba, f, ensure_ascii=False, separators=(",", ":"))
    for x in anios:
        print("  %s  bot %+6.1f %%  spy %+6.1f %%  tuyas %+6.1f %%" % (x["anio"], x["bot"] * 100, x["spy"] * 100, x["iguales"] * 100))

    if not reaprender:
        return
    # 5) Pasar lo aprendido al bot en vivo, sin tocar lo que tiene
    m = mem["todas"]
    regs = motor.regimenes(True)
    fl, fr = motor.OLVIDO ** N, motor.OLVIDO_CORTO ** N
    while j < len(ev_dia):              # lo que ya se sabe al cierre del último día
        j2 = j
        while j2 < len(ev_dia) and ev_dia[j2] == ev_dia[j]:
            j2 += 1
        m.anotar(N, np.unravel_index(ev_idx[j:j2], forma), ev_val[j:j2])
        j = j2
    est, rec = {}, {}
    nombres_salida = list(motor.SALIDAS)
    for M, f, dest in ((m.L, fl, est), (m.R, fr, rec)):
        nz = np.argwhere(M[0] * f > 0.3)
        for ri, cx, rg, e in nz:
            regla = motor.IDS[ri] + ("@" + motor.CONTEXTOS[cx - 1] if cx else "")
            dest[motor.clave(regla, regs[rg], nombres_salida[e])] = [round(float(M[q][ri, cx, rg, e] * f), 3) for q in range(3)]
    fm = os.path.join(AQUI, "memoria.json.gz")
    sombra = []
    for x in pendientes:
        x["regimen"] = regs[x.pop("regimen4")]
        sombra.append(x)
    memoria = {"version": 3, "aprendido_desde": cal[0], "aprendido_hasta": cal[-1], "ultimo_dia": cal[-1], "modelo": best.cfg, "version_nombre": best.nombre,
               "est": est, "rec": rec, "sombra": sombra}
    with gzip.open(fm, "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump(memoria, f, ensure_ascii=False, separators=(",", ":"))
    print("Memoria del bot en vivo cambiada: %d estadísticas, %d señales pendientes. Versión: %s." % (len(est), len(sombra), best.nombre))


if __name__ == "__main__":
    main()
