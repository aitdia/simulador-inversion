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
from numpy.lib.stride_tricks import sliding_window_view as ventanas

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
# Base: la versión que usa ahora el bot (reglas nuevas + contexto + salidas por volatilidad + más dinero si confía).
BASE = {"modo": "reglas", "univ": "510", "reg": "spy", "trail": False, "npos": 10,
        "nuevas": True, "ctx": True, "vix": False, "salidas": "vol", "tam": "confianza"}


def V(nombre, **cambios):
    c = dict(BASE)
    c.update(cambios)
    return (nombre, c)


VERSIONES = [
    V("Como ahora: ~510 empresas, 10 posiciones"),
    V("Con ~1.500 empresas (medianas y pequeñas)", univ="1510"),
    V("~1.500 + dejar correr las ganancias", univ="1510", trail=True),
    V("~1.500 + salud del mercado por dentro", univ="1510", reg="amplitud"),
    V("~1.500 + 15 posiciones", univ="1510", npos=15),
    V("~1.500 + 20 posiciones", univ="1510", npos=20),
    V("~1.500 + dejar correr + salud + 15 posiciones", univ="1510", trail=True, reg="amplitud", npos=15),
    V("~1.500 + dejar correr + salud + 20 posiciones", univ="1510", trail=True, reg="amplitud", npos=20),
    V("~510 + dejar correr + salud + 15 posiciones", trail=True, reg="amplitud", npos=15),
    V("Modelo de IA, ~1.500, 10 posiciones", modo="ml", univ="1510"),
    V("Modelo de IA, ~1.500, 20 posiciones", modo="ml", univ="1510", npos=20),
    V("Modelo de IA, ~1.500, 20 posiciones + dejar correr", modo="ml", univ="1510", npos=20, trail=True),
    V("Modelo de IA, ~510, 20 posiciones", modo="ml", univ="510", npos=20),
]
if os.environ.get("BOT_SOLO"):
    VERSIONES = [v for v in VERSIONES if any(x in v[0] for x in os.environ["BOT_SOLO"].split("|"))]

LIQ_PRECIO = 5.0          # no compra acciones de menos de 5 $
LIQ_DINERO = 10e6         # ni las que mueven menos de 10 millones de $ al día
H_ML = 20                 # el modelo de IA mira 20 días de bolsa hacia delante


class Cartera:
    def __init__(self, cap, v):
        self.nombre, self.cfg = v
        self.efectivo, self.pos, self.ops, self.curva = float(cap), {}, [], []
        self.invertido = 0.0
        n = self.cfg["npos"]
        self.max_regla = 3 if n <= 10 else (4 if n <= 15 else 5)
        self.max_sector = 3 if n <= 10 else (4 if n <= 15 else 5)


# ---------------------------------------------------------------- modelo de IA
CARACT = ["dp", "r5", "r20", "r63", "r126", "r252", "d_sma20", "d_sma50", "d_sma200", "d_max20", "d_min20",
          "d_max252", "rsi", "sigma", "vr", "dpa", "pc126", "pc252", "rs126", "ldv",
          "m_r20", "m_r126", "m_dsma200", "m_vix", "m_amplitud", "sector"]


def caracteristicas(T, m):
    """Columnas del modelo para una empresa (T: sus indicadores; m: los del mercado). Todo en proporciones."""
    p = T["p"]
    with np.errstate(divide="ignore", invalid="ignore"):
        cols = [T["dp"], T["r5"], T["r20"], T["r63"], T["r126"], T["r252"], p / T["sma20"] - 1, p / T["sma50"] - 1,
                p / T["sma200"] - 1, p / T["max20"] - 1, p / T["min20"] - 1, p / T["max252"] - 1, T["rsi"] / 100,
                T["sigma"], np.log(T["vr"]), T["dpa"], T["pc126"], T["pc252"], T["rs126"], np.log10(T["dv20"] + 1),
                m["r20"], m["r126"], m["dsma200"], m["vix"] / 100, m["amplitud"], T["sector"]]
    return np.vstack(cols).T.astype(np.float32)


def entrenar(X, y):
    from sklearn.ensemble import HistGradientBoostingRegressor
    mod = HistGradientBoostingRegressor(loss="absolute_error", max_iter=250, learning_rate=0.05, max_leaf_nodes=31,
                                        min_samples_leaf=200, l2_regularization=1.0, categorical_features=[len(CARACT) - 1],
                                        random_state=7)
    X = X.copy()
    for j in range(X.shape[1]):                 # una columna sin ningún dato (al principio) se deja a 0
        if np.isnan(X[:, j]).all():
            X[:, j] = 0
    mod.fit(X, y)
    return mod


def main():
    reaprender = "--reaprender" in sys.argv
    with open(os.path.join(AQUI, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    base110 = list(dict.fromkeys(cfg["tuyas"] + cfg["grandes"]))
    g510 = list(dict.fromkeys(base110 + cfg.get("sp500", [])))
    todas = list(dict.fromkeys(g510 + cfg.get("sp400", []) + cfg.get("sp600", [])))
    if os.environ.get("BOT_SOLO510"):
        todas = g510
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
    print("Calendario %s → %s (%d días). %d empresas con datos; sin datos: %d" % (cal[0], cal[-1], N, len(syms), len(sin_datos)), flush=True)
    C, Vm, B = matrices(datos, syms, cal)
    S = len(syms)
    idx = {s: i for i, s in enumerate(syms)}
    grupos = {"110": np.array([s in set(base110) for s in syms]), "510": np.array([s in set(g510) for s in syms]),
              "1510": np.ones(S, dtype=bool)}
    vix = np.full(N, np.nan)
    if "^VIX" in datos:
        pv = {x[0]: x[1] for x in datos["^VIX"]}
        ult = np.nan
        for t, f in enumerate(cal):
            ult = pv.get(f, ult)
            vix[t] = ult
    spy = C[idx["SPY"]]
    sec = cfg.get("sectores", {})
    sectores = sorted(set(sec.values()))
    sec_id = np.array([sectores.index(sec[s]) if s in sec else -1 for s in syms])

    # 1) Indicadores de todas las empresas
    t0 = time.time()
    TT = []
    for k in range(S):
        c = C[k]
        ok = np.where(~np.isnan(c))[0]
        T = {}
        if len(ok) > 30:
            a = ok[0]
            Tk = motor.tabla(c[a:], Vm[k, a:])
            for nom, arr in Tk.items():
                full = np.full(N, np.nan)
                full[a:] = arr
                T[nom] = full
            dv = C[k] * Vm[k]                                   # dinero movido al día (media de 20 días, sin hoy)
            d20 = np.full(N, np.nan)
            d20[a + 20:] = np.nanmean(ventanas(dv[a:-1], 20), axis=1) if N - a > 20 else np.nan
            T["dv20"] = d20
        TT.append(T)
    vacio = np.full(N, np.nan)
    LIQ = np.zeros((S, N), dtype=bool)
    for k, T in enumerate(TT):
        if T and syms[k] != "SPY":
            with np.errstate(invalid="ignore"):
                LIQ[k] = (B[k] >= LIQ_PRECIO) & (T["dv20"] >= LIQ_DINERO)
    R126 = np.array([T.get("r126", vacio) for T in TT])
    R252 = np.array([T.get("r252", vacio) for T in TT])
    R126[~LIQ], R252[~LIQ] = np.nan, np.nan
    P126, P252 = motor.percentiles(R126), motor.percentiles(R252)
    for k, T in enumerate(TT):
        if T:
            T["pc126"], T["pc252"] = P126[k], P252[k]
            T["rs126"] = T["r126"] - TT[idx["SPY"]]["r126"]
            T["sector"] = np.full(N, float(sec_id[k]) if sec_id[k] >= 0 else np.nan)
    # Salud del mercado por dentro: % de empresas (que se pueden comprar) por encima de su media de 200 días
    SOBRE = np.array([(T["p"] > T["sma200"]) if T else np.zeros(N, dtype=bool) for T in TT])
    with np.errstate(invalid="ignore"):
        amplitud = (SOBRE & LIQ).sum(axis=0) / np.maximum(1, LIQ.sum(axis=0))
    TS = TT[idx["SPY"]]
    mercado = {"r20": TS["r20"], "r126": TS["r126"], "dsma200": spy / TS["sma200"] - 1, "vix": vix, "amplitud": amplitud}
    nerv = np.array([1 if v == v and v >= motor.VIX_NERVIOS else 0 for v in vix])
    regs = {"spy": np.array([(0 if t < 200 or spy[t] > np.nanmean(spy[t - 200:t]) else 1) * 2 for t in range(N)]) + nerv,
            "amplitud": np.where(amplitud >= 0.5, 0, 2) + nerv}
    print("Indicadores en %.0f s. Amplitud media: %.0f %%." % (time.time() - t0, np.nanmean(amplitud[252:]) * 100), flush=True)

    # 2) Señales (solo de empresas que se pueden comprar) y su resultado con cada forma de vender
    cap, com = cfg["capital"], cfg["comision"]
    coste = 2 * com / (cap / 10)
    PS = caminos(spy)
    NR, NE = len(motor.REGLAS), len(motor.SALIDAS)
    trozos = []                                   # resultados por aprender, en bloques numpy (ocupan poco)
    senales_dia = [[] for _ in range(N)]
    pendientes = []
    hay_reglas = any(v[1]["modo"] == "reglas" for v in VERSIONES)
    for k in range(S):
        T = TT[k]
        if not T or syms[k] == "SPY" or not hay_reglas:
            continue
        M = motor.matriz_senales(T) & LIQ[k]
        ctx = np.where(T["p"] > T["sma200"], 1, np.where(T["p"] <= T["sma200"], 2, 0))
        res = resultados(caminos(C[k]), PS, T["sigma"], coste)
        VAL = np.array([r[0] for r in res], dtype=np.float32)      # salidas × días
        DIA = np.array([r[1] for r in res], dtype=np.int32)
        for ri in range(NR):
            ts, ultima = [], -10 ** 9
            for t in np.where(M[ri])[0]:
                if t - ultima >= motor.SEPARACION:
                    ts.append(t)
                    ultima = t
            if not ts:
                continue
            ts = np.array(ts, dtype=np.int32)
            cxs = ctx[ts]
            for t, cx in zip(ts, cxs):
                senales_dia[t].append((k, ri, int(cx)))
            for slot_ctx in (False, True):
                tt = ts[cxs > 0] if slot_ctx else ts
                if not len(tt):
                    continue
                slot = cxs[cxs > 0] if slot_ctx else np.zeros(len(tt), dtype=np.int32)
                d = DIA[:, tt]                                   # salidas × señales
                e_i, s_i = np.nonzero(d)
                trozos.append((tt[s_i], (tt[s_i] + d[e_i, s_i]).astype(np.int32), (ri * 3 + slot[s_i]).astype(np.int32),
                               e_i.astype(np.int16), np.full(len(s_i), k, dtype=np.int32), VAL[e_i, tt[s_i]]))
            for t, cx in zip(ts[ts > N - 45], cxs[ts > N - 45]):
                faltan = [e for e in range(NE) if DIA[e, t] == 0]
                if faltan:
                    pendientes.append({"sym": syms[k], "regla": motor.IDS[ri], "ctx": motor.CONTEXTOS[cx - 1] if cx else None,
                                       "t": int(t), "fecha": cal[t], "precio": round(float(B[k, t]), 4),
                                       "spy": round(float(B[idx["SPY"], t]), 4),
                                       "sigma": round(float(T["sigma"][t]), 5) if T["sigma"][t] == T["sigma"][t] else None, "faltan": faltan})
    nombres = ("t0", "t1", "rs", "e", "k", "v")
    E = {n: (np.concatenate([x[i] for x in trozos]) if trozos else np.array([], dtype=np.int32)) for i, n in enumerate(nombres)}
    del trozos
    usadas = {SALIDA_IDX[x] for _, c in VERSIONES if c["modo"] == "reglas" for x in (motor.POR_VOL if c["salidas"] == "vol" else motor.FIJAS)}
    if len(E["e"]) and len(usadas) < NE:                       # solo las formas de vender que usa alguna versión
        m = np.isin(E["e"], list(usadas))
        E = {n: x[m] for n, x in E.items()}
    print("Señales en %.0f s: %d resultados por aprender (%.0f MB)." % (time.time() - t0, len(E["v"]), sum(x.nbytes for x in E.values()) / 1e6), flush=True)

    # Memorias que hacen falta (una por grupo de empresas y forma de medir el mercado)
    forma = (NR * 3, 4, NE)
    mems = {}
    for _, c in VERSIONES:
        if c["modo"] == "reglas":
            mems.setdefault((c["univ"], c["reg"]), None)
    plan = {}
    if len(E["t0"]):
        orden = np.argsort(E["t1"], kind="stable")
        E = {n: x[orden] for n, x in E.items()}
        del orden
        for key in mems:
            u, rg = key
            sel = np.where(grupos[u][E["k"]])[0] if u != "1510" else slice(None)
            plan[key] = {"t1": E["t1"][sel], "idx": ((E["rs"][sel].astype(np.int32) * 4 + regs[rg][E["t0"][sel]].astype(np.int32)) * NE
                                                     + E["e"][sel]).astype(np.int32), "v": E["v"][sel], "j": 0}
            mems[key] = Memoria2(forma)
    del E

    # 3) Modelo de IA: se entrena cada 3 meses con lo ya conocido y predice los 3 meses siguientes
    PRED = None
    if any(v[1]["modo"] == "ml" for v in VERSIONES):
        PRED = np.full((S, N), np.nan, dtype=np.float32)
        X_all = [None] * S
        Y = np.full((S, N), np.nan, dtype=np.float32)
        for k, T in enumerate(TT):
            if not T or syms[k] == "SPY":
                continue
            X_all[k] = caracteristicas(T, mercado)
            fut = np.full(N, np.nan)
            fut[:N - H_ML] = C[k, H_ML:] / C[k, :N - H_ML] - 1 - (spy[H_ML:] / spy[:N - H_ML] - 1)
            Y[k] = np.clip(fut, -0.5, 0.5)
        cortes = list(range(INICIO, N, 63)) + [N]
        for i in range(len(cortes) - 1):
            a, b = cortes[i], cortes[i + 1]
            dias_ent = np.arange(60, a - H_ML - 1, 5)            # cada 5 días, solo con resultados ya conocidos
            Xs, ys = [], []
            for k in range(S):
                if X_all[k] is None:
                    continue
                d = dias_ent[LIQ[k, dias_ent] & ~np.isnan(Y[k, dias_ent])]
                if len(d):
                    Xs.append(X_all[k][d]); ys.append(Y[k, d])
            Xs, ys = np.concatenate(Xs), np.concatenate(ys)
            mod = entrenar(Xs, ys)
            for k in range(S):
                if X_all[k] is not None:
                    PRED[k, a:b] = mod.predict(X_all[k][a:b])
            print("  modelo %d/%d (hasta %s): %d ejemplos, %.0f s" % (i + 1, len(cortes) - 1, cal[a], len(ys), time.time() - t0), flush=True)
        del X_all

    # 4) Recorrido día a día con todas las versiones a la vez
    carteras = [Cartera(cap, v) for v in VERSIONES]
    p0 = spy[INICIO]
    u_spy = (cap - com) / p0
    tuyas = [s for s in cfg["tuyas"] if s != "SPY" and s in idx and C[idx[s], INICIO] == C[idx[s], INICIO]]
    u_ig = {s: (cap / len(tuyas) - com) / C[idx[s], INICIO] for s in tuyas}
    univ_ini = {u: [k for k in range(S) if g[k] and syms[k] != "SPY" and LIQ[k, INICIO]] for u, g in grupos.items()}
    u_univ = {u: {k: (cap / len(l)) / C[k, INICIO] for k in l} for u, l in univ_ini.items()}
    ult = C[:, 0].copy()
    base_curva = []
    salidas_lista = list(motor.SALIDAS)
    for t in range(N):
        for key, pl in plan.items():
            j = pl["j"]
            j2 = np.searchsorted(pl["t1"], t - 1, side="right")
            if j2 > j:
                mems[key].anotar(t, pl["idx"][j:j2], pl["v"][j:j2])
                pl["j"] = j2
        hoy = C[:, t]
        ult = np.where(np.isnan(hoy), ult, hoy)
        if t < INICIO:
            continue
        evaluados = {}
        for cart in carteras:
            cf = cart.cfg
            vendidas = set()
            for k in list(cart.pos):
                q = cart.pos[k]
                if hoy[k] != hoy[k]:
                    continue
                q["dias"] += 1
                q["pico"] = max(q["pico"], hoy[k])
                r = hoy[k] / q["precio"] - 1
                if cf["modo"] == "ml":
                    fin = r <= -q["p"] or (q["dias"] >= H_ML and not (PRED[k, t] == PRED[k, t] and PRED[k, t] > cfg_ml["umbral"]))
                    if cf["trail"] and q["dias"] >= H_ML and hoy[k] <= q["pico"] * (1 - q["p"]):
                        fin = True
                elif cf["trail"]:
                    if r >= q["g"]:
                        q["sigue"] = True
                    if q.get("sigue"):
                        fin = hoy[k] <= q["pico"] * (1 - q["p"]) or q["dias"] >= 3 * q["d"]
                    else:
                        fin = r <= -q["p"] or q["dias"] >= q["d"]
                else:
                    fin = r >= q["g"] or r <= -q["p"] or q["dias"] >= q["d"]
                if fin:
                    neto = q["acciones"] * hoy[k] - com
                    cart.efectivo += neto
                    cart.ops.append({"fecha": cal[t], "sym": syms[k], "regla": q["regla"], "dias": q["dias"],
                                     "resultado": neto - q["coste"], "pct": (neto - q["coste"]) / q["coste"]})
                    del cart.pos[k]
                    vendidas.add(k)
            total = cart.efectivo + sum(q["acciones"] * ult[k] for k, q in cart.pos.items())
            npos = cf["npos"]
            if len(cart.pos) < npos:
                cands = []
                if cf["modo"] == "reglas":
                    mem, rg4 = mems[(cf["univ"], cf["reg"])], int(regs[cf["reg"]][t])
                    for k, ri, cx in senales_dia[t]:
                        if not grupos[cf["univ"]][k]:
                            continue
                        mejor = None
                        for slot in ((cx, 0) if cf["ctx"] and cx else (0,)):
                            ce = (cf["univ"], cf["reg"], ri, slot)
                            if ce not in evaluados:
                                evaluados[ce] = evaluar3(mem, t, ri, slot, rg4, cf)
                            if evaluados[ce]:
                                mejor = evaluados[ce]
                                break
                        if mejor:
                            cands.append((mejor[0], k, motor.IDS[ri], salidas_lista[mejor[1]]))
                else:
                    pr = PRED[:, t]
                    ok = np.where(grupos[cf["univ"]] & LIQ[:, t] & (pr > cfg_ml["umbral"]))[0]
                    for k in ok[np.argsort(-pr[ok])][:60]:
                        cands.append((float(pr[k]) / 2, k, "modelo_ia", None))
                cands.sort(key=lambda x: -x[0])
                for punt, k, regla, sid in cands:
                    if k in cart.pos or k in vendidas or len(cart.pos) >= npos:
                        continue
                    if regla != "modelo_ia" and sum(1 for q in cart.pos.values() if q["regla"] == regla) >= cart.max_regla:
                        continue
                    sk = sec.get(syms[k])
                    if sk != "Índice" and sum(1 for x in cart.pos if sec.get(syms[x]) == sk) >= cart.max_sector:
                        continue
                    gasto = total / npos
                    if cf["tam"] == "confianza":
                        gasto *= min(1.5, max(0.5, 0.5 + punt / 0.01))
                    gasto = min(gasto, cart.efectivo)
                    if gasto < cfg["minimo_compra"]:
                        break
                    sg = TT[k]["sigma"][t]
                    if sid:
                        g, p, d = motor.params(sid, sg)
                    else:
                        g, p, d = 1.0, min(0.5, max(0.08, 2.5 * (sg if sg == sg else 0.02) * np.sqrt(10))), H_ML
                    cart.efectivo -= gasto
                    cart.pos[k] = {"acciones": (gasto - com) / hoy[k], "precio": hoy[k], "coste": gasto, "regla": regla,
                                   "g": g, "p": p, "d": d, "dias": 0, "pico": hoy[k]}
            en_acc = sum(q["acciones"] * ult[k] for k, q in cart.pos.items())
            vb = cart.efectivo + en_acc
            cart.invertido += en_acc / vb
            cart.curva.append(vb)
        base_curva.append([cal[t], u_spy * ult[idx["SPY"]], sum(u * ult[idx[s]] for s, u in u_ig.items()),
                           sum(u * ult[k] for k, u in u_univ["510"].items()), sum(u * ult[k] for k, u in u_univ["1510"].items())])
        if t % 250 == 0:
            print("  %s… (%.0f s)" % (cal[t][:4], time.time() - t0), flush=True)
    print("Recorrido en %.0f s." % (time.time() - t0), flush=True)
    informe(cfg, carteras, base_curva, cap, com, N, syms, sin_datos, cal, tuyas, mems, plan, regs, pendientes, reaprender)


cfg_ml = {"umbral": 0.01}


class Memoria2:
    """Lo aprendido: matrices [regla×contexto, régimen(4), salida]. El olvido se aplica con potencias."""
    def __init__(self, forma):
        self.forma = forma
        self.L = [np.zeros(int(np.prod(forma))) for _ in range(3)]
        self.R = [np.zeros(int(np.prod(forma))) for _ in range(3)]

    def anotar(self, t, idx, vals):
        fl, fr = motor.OLVIDO ** (-t), motor.OLVIDO_CORTO ** (-t)
        for M, f in ((self.L, fl), (self.R, fr)):
            np.add.at(M[0], idx, f)
            np.add.at(M[1], idx, vals * f)
            np.add.at(M[2], idx, (vals > 0) * f)

    def stats(self, t, ri, cx):
        fl, fr = motor.OLVIDO ** t, motor.OLVIDO_CORTO ** t
        a = (ri * 3 + cx)
        return ([m.reshape(self.forma)[a] * fl for m in self.L], [m.reshape(self.forma)[a] * fr for m in self.R])


def evaluar3(mem, t, ri, cx, reg4, cf):
    return evaluar(mem, t, ri, cx, reg4, cf)


def informe(cfg, carteras, base_curva, cap, com, N, syms, sin_datos, cal, tuyas, mems, plan, regs, pendientes, reaprender):
    n = len(base_curva)
    mitad = n // 2

    def cagr(v1):
        return (v1 / cap) ** (252 / n) - 1

    def tramo(cv, a, b):
        return (cv[b - 1] / cv[a]) ** (252 / (b - a)) - 1
    fs = [c[1] for c in base_curva]
    f510 = [c[3] for c in base_curva]
    f1510 = [c[4] for c in base_curva]
    spy1, spy2 = tramo(fs, 0, mitad), tramo(fs, mitad, n)
    filas = []
    for cart in carteras:
        m1, m2 = tramo(cart.curva, 0, mitad), tramo(cart.curva, mitad, n)
        top = sorted(cart.ops, key=lambda o: -o["resultado"])
        tot = sum(o["resultado"] for o in cart.ops) or 1
        filas.append({"nombre": cart.nombre, "final": cart.curva[-1], "anual": cagr(cart.curva[-1]), "caida": max_caida(cart.curva),
                      "ops": len(cart.ops), "m1": m1, "m2": m2, "calmar": cagr(cart.curva[-1]) / max(0.05, -max_caida(cart.curva)),
                      "top10": sum(o["resultado"] for o in top[:10]) / tot})
        print("  %-55s %9.0f $ %+6.1f %%/año caída %6.1f %% mitades %+6.1f/%+6.1f %% top10 %3.0f %% %5d ops" % (
            cart.nombre, cart.curva[-1], filas[-1]["anual"] * 100, filas[-1]["caida"] * 100, m1 * 100, m2 * 100,
            filas[-1]["top10"] * 100, len(cart.ops)), flush=True)
    print("  S&P 500: %.0f $ (%+.1f %%/año, caída %.1f %%, mitades %+.1f/%+.1f) | ~510 a partes iguales %+.1f %%/año | ~1.500 a partes iguales %+.1f %%/año" % (
        fs[-1], cagr(fs[-1]) * 100, max_caida(fs) * 100, spy1 * 100, spy2 * 100, cagr(f510[-1]) * 100, cagr(f1510[-1]) * 100), flush=True)
    # La elegida: entre las que ganan al S&P 500 en las dos mitades, la que más gana por cada punto de caída.
    # (El bot en vivo aún no sabe usar el modelo de IA: si ganara él, se elige la mejor por reglas y se avisa.)
    elegibles = [i for i, f in enumerate(filas) if f["m1"] > spy1 and f["m2"] > spy2] or list(range(len(filas)))
    ib = max(elegibles, key=lambda i: filas[i]["calmar"])
    if carteras[ib].cfg["modo"] != "reglas":
        print("  (La mejor es con el modelo de IA; el bot en vivo usa la mejor por reglas.)")
        ib = max([i for i in elegibles if carteras[i].cfg["modo"] == "reglas"] or [0], key=lambda i: filas[i]["calmar"])
    best = carteras[ib]
    print("Elegida: %s" % best.nombre, flush=True)
    fu = f1510 if best.cfg["univ"] == "1510" else f510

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
    top = sorted(ops, key=lambda o: -o["resultado"])
    tot = sum(o["resultado"] for o in ops)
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
        "en_acciones": best.invertido / max(1, n), "max_por_regla": best.max_regla, "max_por_sector": best.max_sector,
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

    # Pasar lo aprendido al bot en vivo (memoria de la versión elegida), sin tocar lo que tiene
    key = (best.cfg["univ"], best.cfg["reg"])
    m, pl = mems[key], plan[key]
    if pl["j"] < len(pl["t1"]):
        m.anotar(N, pl["idx"][pl["j"]:], pl["v"][pl["j"]:])
    nombres_reg = motor.regimenes(True)
    nombres_salida = list(motor.SALIDAS)
    fl, fr = motor.OLVIDO ** N, motor.OLVIDO_CORTO ** N
    est, rec = {}, {}
    for M, f, dest in ((m.L, fl, est), (m.R, fr, rec)):
        A = [x.reshape(m.forma) for x in M]
        for rs, rg, e in np.argwhere(A[0] * f > 0.3):
            ri, cx = divmod(int(rs), 3)
            regla = motor.IDS[ri] + ("@" + motor.CONTEXTOS[cx - 1] if cx else "")
            dest[motor.clave(regla, nombres_reg[rg], nombres_salida[e])] = [round(float(A[q][rs, rg, e] * f), 3) for q in range(3)]
    sombra = []
    for x in pendientes:
        x = dict(x)
        x["regimen"] = nombres_reg[int(regs[best.cfg["reg"]][x.pop("t")])]
        sombra.append(x)
    modelo = {k: best.cfg[k] for k in ("nuevas", "ctx", "vix", "salidas", "tam", "univ", "reg", "trail", "npos")}
    memoria = {"version": 3, "aprendido_desde": cal[0], "aprendido_hasta": cal[-1], "ultimo_dia": cal[-1],
               "modelo": modelo, "version_nombre": best.nombre, "est": est, "rec": rec, "sombra": sombra}
    with gzip.open(os.path.join(AQUI, "memoria.json.gz"), "wt", encoding="utf-8", compresslevel=9) as f:
        json.dump(memoria, f, ensure_ascii=False, separators=(",", ":"))
    print("Memoria del bot en vivo cambiada: %d estadísticas, %d señales pendientes. Versión: %s." % (len(est), len(sombra), best.nombre))


if __name__ == "__main__":
    main()
