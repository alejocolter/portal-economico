"""Conector a la API de Estadísticas Monetarias v4.0 del BCRA.

Documentación: https://www.bcra.gob.ar/apis-banco-central/
- GET /estadisticas/v4.0/monetarias               -> listado de variables
- GET /estadisticas/v4.0/monetarias/{id}?desde&hasta&limit&offset -> datos (limit máx. 3000)
"""
from __future__ import annotations

import unicodedata
from datetime import date

import pandas as pd

from ..common import Http, Serie, hoy_ar

BASE = "https://api.bcra.gob.ar/estadisticas/v4.0/monetarias"
LIMIT = 3000


def _norm(txt: str) -> str:
    txt = unicodedata.normalize("NFKD", txt.lower())
    return "".join(c for c in txt if not unicodedata.combining(c))


class BCRA:
    def __init__(self, http: Http):
        self.http = http
        self._listado: dict[int, dict] | None = None

    def listado(self) -> dict[int, dict]:
        """Listado completo de variables (paginado), cacheado por corrida."""
        if self._listado is None:
            out, offset = {}, 0
            while True:
                d = self.http.get_json(BASE, {"limit": 1000, "offset": offset})
                for r in d["results"]:
                    out[int(r["idVariable"])] = r
                total = d["metadata"]["resultset"]["count"]
                offset += 1000
                if offset >= total:
                    break
            self._listado = out
        return self._listado

    def verificar(self, serie: Serie) -> str | None:
        """Chequea que el id siga correspondiendo a la variable esperada.
        Devuelve un mensaje de error o None si está todo bien."""
        meta = self.listado().get(int(serie.fuente_id))
        if meta is None:
            return f"idVariable {serie.fuente_id} ya no existe en la API del BCRA"
        if serie.control and _norm(serie.control) not in _norm(meta["descripcion"]):
            return (f"idVariable {serie.fuente_id} ahora es '{meta['descripcion']}', "
                    f"se esperaba algo con '{serie.control}'. Revisar catálogo.")
        return None

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        url = f"{BASE}/{serie.fuente_id}"
        params = {"limit": LIMIT, "hasta": hoy_ar().isoformat()}
        params["desde"] = (desde or date(1990, 1, 1)).isoformat()
        filas, offset = [], 0
        while True:
            params["offset"] = offset
            d = self.http.get_json(url, params)
            res = d.get("results") or []
            detalle = res[0].get("detalle", []) if res else []
            filas.extend(detalle)
            total = d.get("metadata", {}).get("resultset", {}).get("count", len(detalle))
            offset += LIMIT
            if offset >= total or not detalle:
                break
        df = pd.DataFrame(filas, columns=["fecha", "valor"])
        df["fecha"] = pd.to_datetime(df["fecha"]).dt.date
        df["valor"] = pd.to_numeric(df["valor"], errors="coerce")
        return df.dropna()
