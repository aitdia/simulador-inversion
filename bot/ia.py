"""El modelo de IA del Bot IA: qué mira, cómo aprende y cómo predice.

Para cada empresa y día calcula unas 26 «pistas» (fuerza a 1 semana, 1, 3, 6 y 12 meses, distancia a sus medias y
máximos, RSI, lo que se mueve, volumen, sector, y cómo está el mercado entero) y aprende a predecir cuánto ganará
esa acción MÁS QUE EL S&P 500 en los 20 días de bolsa siguientes. Usa un «gradient boosting» (muchos árboles de
decisión pequeños que se corrigen unos a otros), el mismo tipo de modelo que usan muchos fondos cuantitativos.
Lo comparten la prueba de 10 años (prueba.py), el entrenamiento mensual (entrenar_ia.py) y el bot (bot_ia.py).
"""
import numpy as np

H = 20                  # días de bolsa que mira hacia delante
UMBRAL = 0.01           # solo compra si espera ganar al S&P 500 por más de un 1 % en esos 20 días
CARACT = ["dp", "r5", "r20", "r63", "r126", "r252", "d_sma20", "d_sma50", "d_sma200", "d_max20", "d_min20",
          "d_max252", "rsi", "sigma", "vr", "dpa", "pc126", "pc252", "rs126", "ldv",
          "m_r20", "m_r126", "m_dsma200", "m_vix", "m_amplitud", "sector"]
NOMBRES = {"r5": "lo que ha subido en una semana", "r20": "lo que ha subido en un mes", "r63": "lo que ha subido en 3 meses",
           "r126": "lo que ha subido en 6 meses", "r252": "lo que ha subido en un año", "d_sma200": "su distancia a la media de 200 días",
           "d_max252": "lo lejos que está de su máximo del año", "rsi": "el RSI", "sigma": "lo que se mueve",
           "vr": "el volumen de ayer", "pc126": "su puesto entre todas a 6 meses", "pc252": "su puesto entre todas a 12 meses",
           "m_amplitud": "la salud del mercado", "m_vix": "el índice del miedo", "sector": "su sector"}


def caracteristicas(T, m):
    """Columnas del modelo. T: indicadores de una empresa (de motor.tabla, más dv20, pc, rs y sector);
    m: los del mercado (r20, r126 y dsma200 del S&P 500, vix y amplitud). Sirven arrays de días o un solo día."""
    g = lambda k: np.asarray(T[k], dtype=float)
    p = g("p")
    with np.errstate(divide="ignore", invalid="ignore"):
        cols = [g("dp"), g("r5"), g("r20"), g("r63"), g("r126"), g("r252"), p / g("sma20") - 1, p / g("sma50") - 1,
                p / g("sma200") - 1, p / g("max20") - 1, p / g("min20") - 1, p / g("max252") - 1, g("rsi") / 100,
                g("sigma"), np.log(g("vr")), g("dpa"), g("pc126"), g("pc252"), g("rs126"), np.log10(g("dv20") + 1),
                np.broadcast_to(np.asarray(m["r20"], float), p.shape), np.broadcast_to(np.asarray(m["r126"], float), p.shape),
                np.broadcast_to(np.asarray(m["dsma200"], float), p.shape), np.broadcast_to(np.asarray(m["vix"], float) / 100, p.shape),
                np.broadcast_to(np.asarray(m["amplitud"], float), p.shape), g("sector")]
    X = np.vstack([np.atleast_1d(c) for c in cols]).T.astype(np.float32)
    X[~np.isfinite(X)] = np.nan
    return X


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


def limite_perdida(sigma):
    """Vende si cae 2,5 veces lo que suele moverse en 10 días (entre un 8 % y un 50 %)."""
    s = sigma if sigma is not None and sigma == sigma else 0.02
    return float(min(0.5, max(0.08, 2.5 * s * np.sqrt(10))))
