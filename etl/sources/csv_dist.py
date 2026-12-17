"""Tablas completas (CSV) de las distribuciones de datos.gob.ar.

Algunas series de la API de Series de Tiempo vuelven vacías aunque el dataset las tiene; en esos
casos se lee el CSV completo de la distribución, que trae todas las columnas juntas.
fuente_id es el nombre de la columna; la dirección del CSV va en el campo `csv` del catálogo."""
from __future__ import annotations

import io
from datetime import date

import pandas as pd

from ..common import Http, Serie


class CsvDist:
    def __init__(self, http: Http):
        self.http = http
        self._cache: dict[str, pd.DataFrame] = {}

    def verificar(self, serie: Serie) -> str | None:
        return None

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        url = serie.extra["csv"]
        if url not in self._cache:
            r = self.http.s.get(url, timeout=90)
            r.raise_for_status()
            self._cache[url] = pd.read_csv(io.BytesIO(r.content))
        df = self._cache[url]
        x = df[["indice_tiempo", serie.fuente_id]].dropna()
        return pd.DataFrame({"fecha": pd.to_datetime(x["indice_tiempo"]).dt.date, "valor": x[serie.fuente_id].astype(float)})
