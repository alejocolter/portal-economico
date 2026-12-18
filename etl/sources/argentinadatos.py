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

    def _riesgo_hoy(self, df: pd.DataFrame) -> pd.DataFrame:
        """argentinadatos publica el riesgo país del día recién al día siguiente; durante la rueda se suma
        el último valor de Ámbito con la fecha de hoy (al otro día lo reemplaza el cierre de argentinadatos)."""
        from ..common import hoy_ar, rueda_abierta
        try:
            a = self.http.get_json("https://mercados.ambito.com//riesgopais/variacion")
            dd, mm, aa = a["fecha"].split("-")
            f = date(int(aa), int(mm), int(dd))
            v = float(str(a["ultimo"]).replace(".", "").replace(",", "."))
        except Exception:
            return df
        if f != hoy_ar() or not rueda_abierta() or (not df.empty and f <= df["fecha"].max()):
            return df
        return pd.concat([df, pd.DataFrame([{"fecha": f, "valor": v}])], ignore_index=True)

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
        if "riesgo-pais" in serie.fuente_id:
            df = self._riesgo_hoy(df)
        if desde:
            df = df[df["fecha"] >= desde]
        return df
