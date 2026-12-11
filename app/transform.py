"""Transformaciones de series (funciones puras, reutilizables por el futuro asistente)."""
from __future__ import annotations

import pandas as pd

TRANSFORMACIONES = {
    "Nivel": "nivel",
    "Variación vs. período anterior": "var_periodo",
    "Variación interanual": "var_interanual",
    "Base 100 al inicio del período": "base100",
}

PERIODOS_AÑO = {"M": 12, "T": 4}


def es_tasa(unidad: str) -> bool:
    """Series que ya están en % o puntos: sus variaciones se expresan como diferencia."""
    u = unidad.lower()
    return u.startswith("%") or "puntos básicos" in u or "proporción" in u


def _hace_un_año(s: pd.Series, frecuencia: str) -> pd.Series:
    """Valor de la serie un año antes de cada fecha."""
    if frecuencia in PERIODOS_AÑO:
        return s.shift(PERIODOS_AÑO[frecuencia])
    # Diarias: último dato disponible a fecha - 365 días
    previo = s.copy()
    previo.index = previo.index + pd.Timedelta(days=365)
    return previo.reindex(s.index, method="ffill", tolerance=pd.Timedelta(days=10))


def aplicar(s: pd.Series, nombre: str, frecuencia: str, unidad: str,
            inicio: pd.Timestamp | None = None) -> pd.Series:
    t = TRANSFORMACIONES[nombre]
    s = s.dropna().sort_index()
    if t == "nivel":
        return s
    if t == "base100":
        base = s[s.index >= inicio] if inicio is not None else s
        return s / base.iloc[0] * 100 if len(base) else s
    previo = s.shift(1) if t == "var_periodo" else _hace_un_año(s, frecuencia)
    if es_tasa(unidad):
        return (s - previo).dropna()
    return ((s / previo - 1) * 100).dropna()


def resumen_serie(s: pd.Series, frecuencia: str, unidad: str) -> dict:
    """Último dato y su variación interanual (en pp si la serie es una tasa)."""
    s = s.dropna().sort_index()
    nan = float("nan")
    if s.empty:
        return {"fecha": pd.NaT, "valor": nan, "var_interanual": nan}
    ult = s.iloc[-1]
    previo = _hace_un_año(s, frecuencia).iloc[-1]
    if pd.isna(previo) or (previo == 0 and not es_tasa(unidad)):
        var = nan
    else:
        var = ult - previo if es_tasa(unidad) else (ult / previo - 1) * 100
    return {"fecha": s.index[-1], "valor": ult, "var_interanual": var}
