"""Tasas del mercado de trabajo (EPH) directo del INDEC.

La API de datos.gob.ar tarda días o semanas en sumar un trimestre nuevo de la EPH. El INDEC publica
el mismo día la planilla "cuadros_tasas_indicadores_eph_MM_AA.xls" (Cuadro 1.1, 31 aglomerados).
Esta fuente toma la historia larga de datos.gob.ar (fuente_id) y le suma o corrige los trimestres que
ya están en la planilla del INDEC (fila del cuadro en el campo `fila`). Valores en proporción (0,079)."""
from __future__ import annotations

import io
import re
from datetime import date

import pandas as pd

from ..common import Http, Serie
from .datos_gob import DatosGob

PAGINA = "https://www.indec.gob.ar/Nivel4/Tema/4/31/58"
BASE = "https://www.indec.gob.ar/"


class IndecEph:
    def __init__(self, http: Http):
        self.http = http
        self.dg = DatosGob(http)
        self._cuadro: pd.DataFrame | None = None

    def verificar(self, serie: Serie) -> str | None:
        return None

    def cuadro(self) -> pd.DataFrame:
        if self._cuadro is None:
            html = self.http.s.get(PAGINA, timeout=60).text
            archivos = set(re.findall(r'ftp/cuadros/sociedad/cuadros_tasas_indicadores_eph_(\d\d)_(\d\d)\.xls', html))
            if not archivos:
                raise RuntimeError("no encontré la planilla de tasas de la EPH en la página del INDEC")
            mm, aa = max(archivos, key=lambda x: (x[1], x[0]))
            r = self.http.s.get(f"{BASE}ftp/cuadros/sociedad/cuadros_tasas_indicadores_eph_{mm}_{aa}.xls", timeout=90)
            r.raise_for_status()
            self._cuadro = pd.read_excel(io.BytesIO(r.content), sheet_name="Cuadro 1.1", header=None, engine="xlrd")
        return self._cuadro

    def indec(self, fila: str) -> pd.DataFrame:
        c = self.cuadro()
        anios = c.iloc[3].ffill()
        filas = c[c[0].astype(str).str.strip().str.lower() == fila.lower()]
        if filas.empty:
            raise RuntimeError(f"no está la fila «{fila}» en el cuadro 1.1 de la EPH")
        reg = filas.iloc[0]
        out = []
        for j in range(1, c.shape[1]):
            m = re.match(r"\s*([1-4])", str(c.iat[4, j])); a = re.search(r"(\d{4})", str(anios.iat[j]))
            v = pd.to_numeric(reg.iat[j], errors="coerce")
            if m and a and pd.notna(v):
                out.append({"fecha": date(int(a.group(1)), 3 * int(m.group(1)) - 2, 1), "valor": float(v) / 100})
        return pd.DataFrame(out)

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        try:
            hist = self.dg.datos(serie, None)
        except Exception:
            hist = pd.DataFrame(columns=["fecha", "valor"])
        nuevo = self.indec(serie.extra["fila"])
        df = pd.concat([hist[~hist["fecha"].isin(nuevo["fecha"])], nuevo]).sort_values("fecha")
        if desde:
            df = df[df["fecha"] >= desde]
        return df.reset_index(drop=True)
