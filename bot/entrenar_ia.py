#!/usr/bin/env python3
"""Entrena el modelo del Bot IA con 10 años de historia de sus ~1.500 empresas y lo guarda en modelo_ia.joblib.

Se lanza una vez al mes (el sábado, desde bot_ia.py) o a mano: python3 bot/entrenar_ia.py
Con --si-toca solo entrena si el modelo tiene más de 27 días.
"""
import json, os, sys, time, warnings
from datetime import datetime
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view as ventanas

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ia, motor, yahoo  # noqa: E402
from prueba import descargar, matrices  # noqa: E402

warnings.simplefilter("ignore")
AQUI = os.path.dirname(os.path.abspath(__file__))
F_MODELO = os.path.join(AQUI, "modelo_ia.joblib")
F_META = os.path.join(AQUI, "modelo_ia.json")
LIQ_PRECIO, LIQ_DINERO = 5.0, 10e6


def toca():
    try:
        with open(F_META, encoding="utf-8") as f:
            m = json.load(f)
        return (datetime.now() - datetime.fromisoformat(m["entrenado"][:19])).days > 27
    except Exception:
        return True


def main():
    if "--si-toca" in sys.argv and not toca():
        print("El modelo de IA es reciente; no toca entrenarlo.")
        return
    import joblib
    import sklearn
    t0 = time.time()
    with open(os.path.join(AQUI, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    todas = list(dict.fromkeys(cfg["tuyas"] + cfg["grandes"] + cfg.get("sp500", []) + cfg.get("sp400", []) + cfg.get("sp600", [])))
    datos = descargar(todas + ["^VIX"])
    ahora_ny = datetime.now(yahoo.NY)
    if ahora_ny.weekday() < 5 and ahora_ny.hour < 16:
        hoy_ny = ahora_ny.strftime("%Y-%m-%d")
        datos = {s: [x for x in v if x[0] < hoy_ny] for s, v in datos.items()}
    cal = [x[0] for x in datos["SPY"]]
    N = len(cal)
    syms = [s for s in todas if s in datos and len(datos[s]) > 60]
    C, Vm, B = matrices(datos, syms, cal)
    pv = {x[0]: x[1] for x in datos.get("^VIX", [])}
    del datos
    S = len(syms)
    idx = {s: i for i, s in enumerate(syms)}
    sec = cfg.get("sectores", {})
    sectores = sorted(set(sec.values()))
    vix = np.full(N, np.nan)
    ult = np.nan
    for t, f in enumerate(cal):
        ult = pv.get(f, ult)
        vix[t] = ult
    TT = []
    for k in range(S):
        c = C[k]
        ok = np.where(~np.isnan(c))[0]
        T = {}
        if len(ok) > 30:
            a = ok[0]
            for nom, arr in motor.tabla(c[a:], Vm[k, a:]).items():
                full = np.full(N, np.nan)
                full[a:] = arr
                T[nom] = full
            dv = C[k] * Vm[k]
            d20 = np.full(N, np.nan)
            if N - a > 21:
                d20[a + 20:] = np.nanmean(ventanas(dv[a:-1], 20), axis=1)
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
            T["sector"] = np.full(N, float(sectores.index(sec[syms[k]])) if syms[k] in sec else np.nan)
    SOBRE = np.array([(T["p"] > T["sma200"]) if T else np.zeros(N, dtype=bool) for T in TT])
    amplitud = (SOBRE & LIQ).sum(axis=0) / np.maximum(1, LIQ.sum(axis=0))
    spy = C[idx["SPY"]]
    TS = TT[idx["SPY"]]
    mercado = {"r20": TS["r20"], "r126": TS["r126"], "dsma200": spy / TS["sma200"] - 1, "vix": vix, "amplitud": amplitud}
    print("Datos listos en %.0f s (%d empresas, %s → %s)." % (time.time() - t0, S, cal[0], cal[-1]), flush=True)

    dias = np.arange(60, N - ia.H - 1, 5)
    Xs, ys = [], []
    for k, T in enumerate(TT):
        if not T or syms[k] == "SPY":
            continue
        X = ia.caracteristicas(T, mercado)
        y = np.full(N, np.nan)
        y[:N - ia.H] = np.clip(C[k, ia.H:] / C[k, :N - ia.H] - 1 - (spy[ia.H:] / spy[:N - ia.H] - 1), -0.5, 0.5)
        d = dias[LIQ[k, dias] & ~np.isnan(y[dias])]
        if len(d):
            Xs.append(X[d])
            ys.append(y[d])
    Xs, ys = np.concatenate(Xs), np.concatenate(ys).astype(np.float32)
    mod = ia.entrenar(Xs, ys)
    joblib.dump(mod, F_MODELO, compress=3)
    meta = {"entrenado": datetime.now().isoformat(timespec="minutes"), "datos_hasta": cal[-1], "desde": cal[0],
            "ejemplos": int(len(ys)), "empresas": S, "sectores": sectores, "caract": ia.CARACT, "h": ia.H,
            "umbral": ia.UMBRAL, "sklearn": sklearn.__version__, "numpy": np.__version__}
    with open(F_META, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print("Modelo de IA entrenado con %d ejemplos en %.0f s (%.1f MB)." % (len(ys), time.time() - t0, os.path.getsize(F_MODELO) / 1e6))


if __name__ == "__main__":
    main()
