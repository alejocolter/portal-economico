"""Precios de futuros internacionales (CBOT, NYMEX, ICE) vía la API pública de gráficos de
Yahoo Finance: soja, maíz, trigo, petróleo WTI y Brent. Se toma el cierre diario del
contrato más cercano (serie continua). `factor` convierte unidades: los granos cotizan en
centavos de dólar por bushel y se pasan a dólares por tonelada."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pandas as pd

from ..common import Http, Serie

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}"


class Yahoo:
    def __init__(self, http: Http):
        self.http = http

    def verificar(self, serie: Serie) -> str | None:
        return None

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        ini = desde or date(2005, 1, 1)
        p1 = int(datetime(ini.year, ini.month, ini.day, tzinfo=timezone.utc).timestamp())
        p2 = int((datetime.now(timezone.utc) + timedelta(days=1)).timestamp())
        d = self.http.get_json(URL.format(sym=serie.fuente_id), {"period1": p1, "period2": p2, "interval": "1d"})
        r = (d.get("chart", {}).get("result") or [None])[0]
        if not r or not r.get("timestamp"):
            raise RuntimeError(f"Yahoo sin datos para {serie.fuente_id}")
        off = r["meta"].get("gmtoffset", 0)
        fechas = [(datetime.fromtimestamp(t + off, timezone.utc)).date() for t in r["timestamp"]]
        cierre = r["indicators"]["quote"][0]["close"]
        s = pd.Series(cierre, index=fechas, dtype=float).dropna()
        s = s[s > 0].groupby(level=0).last() * float(serie.extra.get("factor", 1))
        return pd.DataFrame({"fecha": s.index, "valor": s.values})
