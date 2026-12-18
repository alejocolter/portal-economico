"""A3 Mercados (ex Matba Rofex): precios de ajuste diarios de su Centro de Estadísticas de
Mercado (apicem.matbarofex.com.ar, acceso libre).

fuente_id:
  agro:SOJ.ROS/DIS   precio disponible de la soja en Rosario (USD por tonelada); igual MAI, TRI
  dlr:1              futuro de dólar de la posición más cercana (ARS por USD)
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from ..common import Http, Serie, hoy_ar

URL = "https://apicem.matbarofex.com.ar/api/v2/closing-prices"


def cierres(http: Http, segmento: str, d1: date, d2: date, producto: str | None = None) -> list[dict]:
    filas, ini = [], d1
    paso = timedelta(days=60 if segmento == "Agropecuario" else 365)
    while ini <= d2:
        fin = min(ini + paso, d2)
        p = {"segment": segmento, "type": "FUT", "excludeEmptyVol": "false", "from": ini.isoformat(), "to": fin.isoformat(),
             "page": 1, "pageSize": 5000, "sortDir": "ASC", "market": "ROFX"}
        if producto:
            p["product"] = producto
        filas += http.get_json(URL, p).get("data", [])
        ini = fin + timedelta(days=1)
    return filas


def vencimiento_dlr(simbolo: str) -> date:
    """DLR122026 -> último día de diciembre de 2026 (aproximado al fin de mes)."""
    m, a = int(simbolo[3:5]), int(simbolo[5:9])
    return (date(a + (m == 12), m % 12 + 1, 1) - timedelta(days=1))


class A3:
    def __init__(self, http: Http):
        self.http = http
        self._memo: dict = {}

    def _cierres(self, *args):
        if args not in self._memo:
            self._memo[args] = cierres(self.http, *args)
        return self._memo[args]

    def verificar(self, serie: Serie) -> str | None:
        return None

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        tipo, clave = serie.fuente_id.split(":", 1)
        d1, d2 = desde or date(2018, 1, 1), hoy_ar()
        if tipo == "agro":
            filas = [f for f in self._cierres("Agropecuario", d1, d2) if f["symbol"].startswith(clave)]
            s = pd.Series({pd.Timestamp(f["dateTime"][:10]).date(): f["settlement"] for f in filas}, dtype=float)
        elif tipo == "dlr":
            filas = [f for f in self._cierres("Monedas", d1, d2, "DLR") if f["symbol"].startswith("DLR") and len(f["symbol"]) == 9]
            df = pd.DataFrame(filas)
            df["fecha"] = pd.to_datetime(df["dateTime"].str[:10]).dt.date
            df["vto"] = df["symbol"].map(vencimiento_dlr)
            df = df[(df["vto"] >= df["fecha"]) & (df["settlement"] > 0)].sort_values(["fecha", "vto"])
            s = df.groupby("fecha")["settlement"].first().astype(float)
        else:
            raise ValueError(serie.fuente_id)
        s = s[s > 0].sort_index()
        if s.empty:
            raise RuntimeError(f"A3 sin datos para {serie.fuente_id}")
        return pd.DataFrame({"fecha": s.index, "valor": s.values})
