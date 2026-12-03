#!/usr/bin/env python3
"""Bot IA: el segundo bot, que compite con el de reglas. Elige qué comprar con un modelo de inteligencia artificial.

Con 5.000 $ de mentira, cada hora con la bolsa abierta el modelo (ia.py) puntúa las ~1.500 empresas que se pueden
comprar según cuánto espera que ganen MÁS QUE EL S&P 500 en los próximos 20 días de bolsa, y compra las que más
(hasta 10 a la vez, como mucho 3 del mismo sector, nada justo antes de resultados). Vende si cae 2,5 veces lo que
suele moverse, o a los 20 días si el modelo ya no la ve clara. El modelo se reentrena solo cada mes (entrenar_ia.py).

Usa los precios y la historia que deja el bot de reglas en la misma vuelta (bot/web/ahora.json y la caché),
así que se ejecuta justo después de él. Sus datos van en datos_ia.json, con el mismo formato que datos.json.
"""
import json, os, sys, time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bot as B  # noqa: E402
import ia, motor  # noqa: E402

AQUI = os.path.dirname(os.path.abspath(__file__))
F_DATOS = os.path.join(AQUI, "datos_ia.json")
F_MODELO = os.path.join(AQUI, "modelo_ia.joblib")
F_META = os.path.join(AQUI, "modelo_ia.json")
MAX_POS, MAX_SECTOR = 10, 3


def cargar():
    with open(os.path.join(AQUI, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["_univ"] = "1510"
    if os.path.exists(F_DATOS):
        with open(F_DATOS, encoding="utf-8") as f:
            d = json.load(f)
    else:
        d = {"version": 1, "tipo": "ia", "capital": cfg["capital"], "efectivo": float(cfg["capital"]), "posiciones": {},
             "operaciones": [], "reales": {}, "curva": [], "precios": {}, "resumenes": [], "inicio": B.hoy()}
    return cfg, d


def precios_de_ahora(cfg, H):
    """Los precios que acaba de guardar el bot de reglas (si son de hace menos de 20 minutos); si no, los pide."""
    try:
        with open(B.F_AHORA, encoding="utf-8") as f:
            j = json.load(f)
        if B.mock() or time.time() - j["t"] < 20 * 60 or not B.bolsa_abierta_por_hora(B.ahora()):
            return {s: {"c": x[0], "dp": x[1], "pc": x[2], "t": j["t"], "v": 0} for s, x in j["p"].items()}
    except Exception:
        pass
    return B.precios(B.universo(cfg) + ["^VIX"], H)


def modelo():
    """Carga el modelo. Si no se puede (por ejemplo, otra versión de scikit-learn), lo vuelve a entrenar aquí mismo."""
    import joblib
    try:
        with open(F_META, encoding="utf-8") as f:
            meta = json.load(f)
        return joblib.load(F_MODELO), meta
    except Exception as e:
        print("[ia] No se puede cargar el modelo (%s): lo entreno de nuevo." % e, flush=True)
        import entrenar_ia
        entrenar_ia.main()
        with open(F_META, encoding="utf-8") as f:
            meta = json.load(f)
        return joblib.load(F_MODELO), meta


def predecir(cfg, H, qs, fecha, con_hoy=False):
    """Lo que espera el modelo de cada empresa que se puede comprar: {sym: (ventaja esperada, sigma)}."""
    import numpy as np
    mod, meta = modelo()
    filas = B.filas_de_hoy(H, qs, fecha, con_hoy_en_historia=con_hoy)
    spy = filas.get("SPY")
    if not spy:
        return {}, None, meta
    amp = B.amplitud(filas)
    vix = (qs.get("^VIX") or {}).get("c") or motor.NAN
    m = {"r20": spy["r20"], "r126": spy["r126"], "dsma200": spy["p"] / spy["sma200"] - 1, "vix": vix,
         "amplitud": amp if amp is not None else motor.NAN}
    sec, sectores = cfg.get("sectores", {}), meta["sectores"]
    syms = [s for s, f in filas.items() if f.get("liq") and s != "SPY"]
    if not syms:
        return {}, amp, meta
    T = {k: np.array([filas[s].get(k, motor.NAN) for s in syms], dtype=float)
         for k in ("p", "dp", "r5", "r20", "r63", "r126", "r252", "sma20", "sma50", "sma200", "max20", "min20", "max252",
                   "rsi", "sigma", "vr", "dpa", "pc126", "pc252", "rs126", "dv20")}
    T["sector"] = np.array([float(sectores.index(sec[s])) if sec.get(s) in sectores else np.nan for s in syms])
    pred = mod.predict(ia.caracteristicas(T, m))
    return {s: (float(p), filas[s].get("sigma")) for s, p in zip(syms, pred)}, amp, meta


def iniciar_comparaciones(cfg, d, qs, fecha):
    """El primer día: con qué se compara (el S&P 500 y tus empresas a partes iguales, con el mismo dinero)."""
    if d.get("indice") or "SPY" not in qs:
        return
    cap, com = d["capital"], cfg["comision"]
    d["indice"] = {"unidades": (cap - com) / qs["SPY"]["c"], "desde": fecha}
    tuyas = [s for s in cfg["tuyas"] if s != "SPY" and s in qs]
    d["iguales"] = {"unidades": {s: (cap / len(tuyas) - com) / qs[s]["c"] for s in tuyas}, "desde": fecha}
    d["comparar_desde"] = {"fecha": fecha, "valor": cap, "motivo": "El Bot IA empezó este día con 5.000 $; el S&P 500 y tus empresas, también."}
    for s in ["SPY"] + tuyas:
        d["precios"][s] = qs[s]


def vender(cfg, d, H, qs, fecha, hora, pred=None):
    notas, com = [], cfg["comision"]
    for s in list(d["posiciones"]):
        p, q = d["posiciones"][s], qs.get(s)
        if not q or p["fecha"] >= fecha:
            continue
        rend = q["c"] / p["precio"] - 1
        dias = B.dias_de_bolsa_desde(H, p["fecha"], True)
        motivo = None
        if rend <= -p["lim"]:
            motivo = "ha caído un %s, su límite de pérdida" % B.pct(rend).lstrip("+")
        elif pred is not None and dias >= ia.H:
            e = pred.get(s, (None,))[0]
            if e is None or e <= ia.UMBRAL:
                motivo = "han pasado %d días de bolsa (%s) y el modelo ya no espera que gane al S&P 500%s" % (
                    dias, B.pct(rend), "" if e is None else " (espera %s)" % B.pct(e))
        if not motivo:
            continue
        importe = p["acciones"] * q["c"]
        neto = importe - com
        resultado = neto - p["coste"]
        d["efectivo"] += neto
        x = d["reales"].setdefault("modelo_ia", {"n": 0, "suma": 0.0, "ganadas": 0, "resultado": 0.0})
        x["n"] += 1
        x["suma"] += resultado / p["coste"]
        x["ganadas"] += 1 if resultado > 0 else 0
        x["resultado"] = B.r2(x["resultado"] + resultado)
        d["operaciones"].append({"fecha": fecha, "hora": hora, "tipo": "venta", "sym": s, "acciones": round(p["acciones"], 6),
                                 "precio": B.r2(q["c"]), "importe": B.r2(importe), "comision": com, "regla": "modelo_ia",
                                 "motivo": "Vende porque " + motivo + ".", "resultado": B.r2(resultado),
                                 "resultado_pct": round(resultado / p["coste"] * 100, 2), "dias": dias})
        del d["posiciones"][s]
        notas.append("vende %s (%s $)" % (s, ("+" if resultado >= 0 else "") + B.fmt(resultado)))
    return notas


def operar(cfg, d, H, forzar=False):
    t = B.ahora()
    if not forzar and not B.bolsa_abierta_por_hora(t):
        return "La bolsa está cerrada; no hago nada."
    fecha, hora = t.strftime("%Y-%m-%d"), t.strftime("%H:%M")
    qs = precios_de_ahora(cfg, H)
    if "SPY" not in qs:
        return "No hay precios; no hago nada."
    iniciar_comparaciones(cfg, d, qs, fecha)
    pred, amp, meta = predecir(cfg, H, qs, fecha)
    for s in set(d["posiciones"]) | {"SPY"} | set(d["iguales"]["unidades"]):
        if s in qs:
            d["precios"][s] = qs[s]
    notas = vender(cfg, d, H, qs, fecha, hora, pred)
    total = B.valor_total(d)
    sec = cfg.get("sectores", {})
    vendidas_hoy = {o["sym"] for o in d["operaciones"] if o["fecha"] == fecha and o["tipo"] == "venta"}
    fh = B.Finnhub(os.environ["FINNHUB_KEY"]) if os.environ.get("FINNHUB_KEY") and not B.mock() else None
    hasta = (t + timedelta(days=3)).strftime("%Y-%m-%d")
    evita = []
    for s, (e, sigma) in sorted(pred.items(), key=lambda x: -x[1][0]):
        if e <= ia.UMBRAL or len(d["posiciones"]) >= MAX_POS:
            break
        if s in d["posiciones"] or s in vendidas_hoy or s not in qs:
            continue
        if sum(1 for x in d["posiciones"] if sec.get(x) == sec.get(s)) >= MAX_SECTOR:
            continue
        if fh and fh.resultados_pronto(s, fecha, hasta):
            evita.append(s)
            continue
        gasto = min(total / MAX_POS * min(1.5, max(0.5, 0.5 + (e / 2) / 0.01)), d["efectivo"])
        if gasto < cfg["minimo_compra"]:
            break
        precio = qs[s]["c"]
        acciones = (gasto - cfg["comision"]) / precio
        lim = ia.limite_perdida(sigma)
        d["efectivo"] -= gasto
        d["posiciones"][s] = {"acciones": acciones, "precio": precio, "coste": gasto, "fecha": fecha, "regla": "modelo_ia",
                              "esperado": round(e, 4), "lim": round(lim, 4), "obj": None, "dias_max": ia.H, "sector": sec.get(s, "")}
        d["precios"][s] = qs[s]
        d["operaciones"].append({"fecha": fecha, "hora": hora, "tipo": "compra", "sym": s, "acciones": round(acciones, 6),
                                 "precio": B.r2(precio), "importe": B.r2(gasto - cfg["comision"]), "comision": cfg["comision"],
                                 "regla": "modelo_ia", "esperado": round(e, 4), "lim": round(lim, 4), "dias_max": ia.H,
                                 "motivo": "Compra porque el modelo de IA espera que gane al S&P 500 un %s en los próximos %d días de bolsa "
                                           "(es de las que mejor ve de las %d que mira). Venderá si cae un %s o, a los %d días, si ya no la ve clara." % (
                                               B.pct(e), ia.H, len(pred), B.pct(lim).lstrip("+"), ia.H)})
        notas.append("compra %s" % s)
    d["ultimo_operar"] = t.isoformat(timespec="minutes")
    d["amplitud"] = round(amp, 3) if amp is not None else None
    d["modelo_info"] = {"entrenado": meta.get("entrenado"), "datos_hasta": meta.get("datos_hasta"), "ejemplos": meta.get("ejemplos")}
    buenas = sum(1 for e, _ in pred.values() if e > ia.UMBRAL)
    msg = "El modelo ha puntuado %d empresas: %s espera%s que ganen al S&P 500 por más de un 1 %%. " % (
        len(pred), B.plural(buenas, "", "").strip() or str(buenas), "" if buenas == 1 else "n")
    msg += ("Operaciones: " + ", ".join(notas) + ".") if notas else "No ha hecho ninguna operación."
    if evita:
        msg += " No compra %s porque presenta%s resultados estos días." % (", ".join(evita[:5]), "n" if len(evita) > 1 else "")
    return msg


def vigilar(cfg, d, H):
    t = B.ahora()
    if not d["posiciones"] or not B.bolsa_abierta_por_hora(t):
        return None
    qs = precios_de_ahora(cfg, H)
    for s in set(d["posiciones"]) | {"SPY"}:
        if s in qs:
            d["precios"][s] = qs[s]
    notas = vender(cfg, d, H, qs, t.strftime("%Y-%m-%d"), t.strftime("%H:%M"))
    return ("Vigilando lo que tiene: " + ", ".join(notas) + ".") if notas else None


def repasar(cfg, d, H):
    t = B.ahora()
    fecha = t.strftime("%Y-%m-%d")
    qs = precios_de_ahora(cfg, H)
    spy = qs.get("SPY")
    if not spy or not d.get("indice"):
        return "Aún no ha empezado a operar; no repaso."
    if datetime.fromtimestamp(spy["t"], B.NY).strftime("%Y-%m-%d") != fecha and not B.mock():
        return "Hoy no ha habido bolsa; no repaso."
    for s in set(d["posiciones"]) | {"SPY"} | set(d["iguales"]["unidades"]):
        if s in qs:
            d["precios"][s] = qs[s]
    vb, vi, vg = B.valor_total(d), B.valor_indice(d), B.valor_iguales(d)
    fila = [fecha, B.r2(vb), B.r2(vi), B.r2(vg)]
    if d["curva"] and d["curva"][-1][0] == fecha:
        d["curva"][-1] = fila
    else:
        d["curva"].append(fila)
    cap = d["comparar_desde"]["valor"]
    hoy_ops = [o for o in d["operaciones"] if o["fecha"] == fecha]
    txt = "Bot IA: %s $ (%s). S&P 500: %s $ (%s). Tus empresas a partes iguales: %s $ (%s). Hoy: %s. Tiene %s." % (
        B.fmt(vb), B.pct(vb / cap - 1), B.fmt(vi), B.pct(vi / cap - 1), B.fmt(vg), B.pct(vg / cap - 1),
        B.plural(len(hoy_ops), "operación", "operaciones"), B.plural(len(d["posiciones"]), "empresa", "empresas"))
    d["resumenes"] = [x for x in d["resumenes"] if not (x["fecha"] == fecha and x["tipo"] == "dia")]
    d["resumenes"].append({"fecha": fecha, "tipo": "dia", "texto": txt})
    d["repasado"] = fecha
    return txt


def main():
    modo = sys.argv[1] if len(sys.argv) > 1 else "auto"
    forzar = "--forzar" in sys.argv
    cfg, d = cargar()
    if not os.path.exists(F_MODELO):
        print("[ia] Aún no hay modelo entrenado.")
        return
    H = B.leer_cache()
    if modo == "auto":
        modo = B.que_toca(d)
        if modo is None:
            print("[ia] A esta hora no toca nada.")
            return
    if modo == "preparar":
        d["plan"] = {"fecha": B.hoy(), "texto": "Hoy el modelo puntuará las ~1.500 empresas cada hora y comprará las que más espere que ganen al S&P 500."}
        nota = d["plan"]["texto"]
    elif modo == "operar":
        nota = operar(cfg, d, H, forzar)
    elif modo == "vigilar":
        nota = vigilar(cfg, d, H)
        if nota is None:
            print("[ia vigilar] Nada que vender.")
            return
    elif modo == "repasar":
        nota = repasar(cfg, d, H)
    elif modo == "semanal":
        nota = B.semanal(cfg, d)
        import entrenar_ia
        if entrenar_ia.toca():                      # una vez al mes, el modelo aprende con los datos nuevos
            entrenar_ia.main()
    else:
        raise SystemExit("Modo desconocido: " + modo)
    d["ultima"] = {"cuando": B.ahora().isoformat(timespec="minutes"), "modo": modo, "nota": nota}
    d["operaciones"] = d["operaciones"][-B.MAX_OPS:]
    d["resumenes"] = d["resumenes"][-B.MAX_RESUMENES:]
    B._escribir(F_DATOS, d)
    print("[ia %s] %s" % (modo, nota))


if __name__ == "__main__":
    main()
