"""Datos de Yahoo Finance para el bot y la prueba (sin clave).

- historia(sym, rango): cierres y volumen de cada día de bolsa.
- precios(syms): precio de ahora de muchas empresas a la vez (de 20 en 20).
Los símbolos con punto (BRK.B) en Yahoo van con guion (BRK-B).
"""
import json, time, urllib.parse, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}


def _y(sym):
    return sym.replace(".", "-")


def _json(url, intentos=3):
    ultimo = None
    for i in range(intentos):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            ultimo = e
            time.sleep(2 + 4 * i)
    raise ultimo


def historia(sym, rango="2y", ajustado=False):
    """Lista de [fecha, cierre, volumen] del más antiguo al más reciente.
    ajustado=True usa el cierre con dividendos (para la prueba); si no, el cierre normal (como el precio de ahora)."""
    j = _json("https://query1.finance.yahoo.com/v8/finance/chart/%s?range=%s&interval=1d" % (urllib.parse.quote(_y(sym)), rango))
    res = j["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    cierre = q["close"]
    if ajustado:
        cierre = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or cierre
    vol = q.get("volume") or [None] * len(cierre)
    out, vistos = [], set()
    for t, c, v in zip(res.get("timestamp") or [], cierre, vol):
        if not c:
            continue
        f = datetime.fromtimestamp(t, NY).strftime("%Y-%m-%d")
        if f in vistos:              # a veces el día de hoy sale repetido
            out[-1] = [f, round(c, 4), v or 0]
            continue
        vistos.add(f)
        out.append([f, round(c, 4), v or 0])
    return out


def precios(syms, pausa=0.3):
    """{sym: {"c": precio, "pc": cierre anterior, "dp": % del día, "t": hora unix, "v": volumen}} de las que haya."""
    out = {}
    syms = list(syms)
    for i in range(0, len(syms), 20):
        lote = syms[i:i + 20]
        url = "https://query1.finance.yahoo.com/v7/finance/spark?symbols=%s&range=1d&interval=1d" % urllib.parse.quote(",".join(_y(s) for s in lote))
        try:
            j = _json(url)
        except Exception:
            continue
        por_y = {_y(s): s for s in lote}
        for r in (j.get("spark") or {}).get("result") or []:
            try:
                m = r["response"][0]["meta"]
                c, pc = float(m["regularMarketPrice"]), float(m.get("chartPreviousClose") or m.get("previousClose") or 0)
            except Exception:
                continue
            s = por_y.get(r.get("symbol"))
            if s and c > 0:
                out[s] = {"c": c, "pc": pc, "dp": (c / pc - 1) * 100 if pc else 0.0,
                          "t": int(m.get("regularMarketTime") or 0), "v": int(m.get("regularMarketVolume") or 0)}
        time.sleep(pausa)
    return out
