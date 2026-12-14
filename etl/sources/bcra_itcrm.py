"""Índice de Tipo de Cambio Real Multilateral (ITCRM) del BCRA y sus bilaterales.

El BCRA publica la serie diaria en un Excel (ITCRMSerie.xlsx), hoja "ITCRM y bilaterales",
con base 17-12-2015 = 100. Un valor más alto indica un peso más depreciado en términos reales
(más competitividad cambiaria). fuente_id es el encabezado de la columna, p. ej. "ITCRM" o
"ITCRB Estados Unidos". El Excel trae los últimos días con un rezago de algunas semanas."""
from __future__ import annotations

import io
from datetime import date

import pandas as pd

from ..common import Http, Serie

URL = "https://www.bcra.gob.ar/Pdfs/PublicacionesEstadisticas/ITCRMSerie.xlsx"


class BcraItcrm:
    def __init__(self, http: Http):
        self.http = http
        self._df: pd.DataFrame | None = None

    def verificar(self, serie: Serie) -> str | None:
        return None

    def tabla(self) -> pd.DataFrame:
        if self._df is None:
            r = self.http.s.get(URL, timeout=120)
            r.raise_for_status()
            df = pd.read_excel(io.BytesIO(r.content), sheet_name=0, header=1)
            df.columns = [str(c).strip() for c in df.columns]
            df["Período"] = pd.to_datetime(df["Período"], errors="coerce")
            self._df = df.dropna(subset=["Período"])
        return self._df

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        df = self.tabla()
        col = serie.fuente_id.strip()
        x = df[["Período", col]].dropna()
        x = x[pd.to_numeric(x[col], errors="coerce").notna()]
        return pd.DataFrame({"fecha": x["Período"].dt.date, "valor": x[col].astype(float)})
