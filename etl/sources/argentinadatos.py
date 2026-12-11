"""Conector a argentinadatos.com (dólares paralelos, MEP, CCL, riesgo país).

Es una API comunitaria (no oficial): si deja de funcionar, el panel de estado
lo va a mostrar y se puede reemplazar la fuente en el catálogo.
Documentación: https://argentinadatos.com/docs/
"""
from __future__ import annotations

from datetime import date

import pandas as pd

from ..common import Http, Serie

BASE = "https://api.argentinadatos.com/v1/"


class ArgentinaDatos:
    def __init__(self, http: Http):
        self.http = http

    def verificar(self, serie: Serie) -> str | None:
        return None

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        d = self.http.get_json(BASE + serie.fuente_id.strip("/"))
        df = pd.DataFrame(d)
        if df.empty:
            return pd.DataFrame(columns=["fecha", "valor"])
        # Cotizaciones traen compra/venta; índices traen valor
        col = "venta" if "venta" in df.columns else "valor"
        df = df[["fecha", col]].rename(columns={col: "valor"})
        df["fecha"] = pd.to_datetime(df["fecha"]).dt.date
        df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
        df = df.dropna().drop_duplicates("fecha", keep="last")
        if desde:
            df = df[df["fecha"] >= desde]
        return df
