"""Conector a la API de Series de Tiempo de datos.gob.ar (INDEC, Economía, etc.).

Documentación: https://datosgobar.github.io/series-tiempo-ar-api/
"""
from __future__ import annotations

from datetime import date

import pandas as pd

from ..common import Http, Serie

BASE = "https://apis.datos.gob.ar/series/api/series/"
LIMIT = 5000


class DatosGob:
    def __init__(self, http: Http):
        self.http = http

    def verificar(self, serie: Serie) -> str | None:
        return None  # un id inválido devuelve error en datos()

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        # Las series de datos.gob son chicas y suelen revisarse hacia atrás,
        # así que siempre se trae la historia completa.
        filas, start = [], 0
        while True:
            d = self.http.get_json(BASE, {
                "ids": serie.fuente_id, "limit": LIMIT, "start": start,
                "format": "json", "metadata": "none",
            })
            if "errors" in d:
                raise RuntimeError(f"datos.gob.ar: {d['errors']}")
            data = d.get("data", [])
            filas.extend(data)
            total = d.get("count", len(data))
            start += LIMIT
            if start >= total or not data:
                break
        if not filas and not getattr(self, "_reintento", False):
            # La API a veces devuelve vacío cuando recibe muchos pedidos seguidos: se reintenta una vez con pausa
            import time
            time.sleep(3)
            self._reintento = True
            try:
                return self.datos(serie, desde)
            finally:
                self._reintento = False
        df = pd.DataFrame(filas, columns=["fecha", "valor"])
        df["fecha"] = pd.to_datetime(df["fecha"]).dt.date
        df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
        return df.dropna()
