"""IPC directo del INDEC.

datos.gob.ar suele tardar días o semanas en sumar el IPC del mes. El INDEC publica el mismo día la planilla
"sh_ipc_divisiones.xls" con la hoja "Índices IPC Cobertura Nacional" (base dic-2016=100, igual que datos.gob.ar).
Esta fuente toma la historia de datos.gob.ar (fuente_id) y le suma o corrige los meses que trae la planilla.
Campos extra: `fila` (Nivel general, Núcleo, Regulados…) y `bloque` (Total nacional, Región GBA, Región Pampeana…)."""
from __future__ import annotations

import io
from datetime import date

import pandas as pd

from ..common import Http, Serie
from .datos_gob import DatosGob

URL = "https://www.indec.gob.ar/ftp/cuadros/economia/sh_ipc_divisiones.xls"
HOJA = "Índices IPC Cobertura Nacional"


class IndecIpc:
    def __init__(self, http: Http):
        self.http = http
        self.dg = DatosGob(http)
        self._hoja: pd.DataFrame | None = None

    def verificar(self, serie: Serie) -> str | None:
        return None

    def hoja(self) -> pd.DataFrame:
        if self._hoja is None:
            r = self.http.s.get(URL, timeout=90, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            if not r.content.startswith(b"\xd0\xcf"):   # firma de un .xls; si no, el INDEC devolvió una página
                raise RuntimeError("el INDEC no devolvió la planilla del IPC")
            self._hoja = pd.read_excel(io.BytesIO(r.content), sheet_name=HOJA, header=None, engine="xlrd")
        return self._hoja

    def indec(self, fila: str, bloque: str) -> pd.DataFrame:
        h = self.hoja()
        etq = h[0].fillna("").astype(str).str.strip()
        ini = etq[etq.str.lower() == bloque.lower()].index
        if not len(ini):
            raise RuntimeError(f"no está el bloque «{bloque}» en la planilla del IPC")
        i0 = ini[0]
        fin = etq[(etq.index > i0) & (etq.str.startswith("Región") | etq.str.startswith("Nota"))].index
        i1 = fin[0] if len(fin) else len(h)
        filas = [i for i in range(i0 + 1, i1) if etq.iat[i].lower() == fila.lower()]
        if not filas:
            raise RuntimeError(f"no está la fila «{fila}» en el bloque «{bloque}» del IPC")
        fechas, reg = h.iloc[i0], h.iloc[filas[0]]
        out = []
        for j in range(1, h.shape[1]):
            f, v = pd.to_datetime(fechas.iat[j], errors="coerce"), pd.to_numeric(reg.iat[j], errors="coerce")
            if pd.notna(f) and pd.notna(v):
                out.append({"fecha": date(f.year, f.month, 1), "valor": float(v)})
        return pd.DataFrame(out)

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        try:
            hist = self.dg.datos(serie, None)
        except Exception:
            hist = pd.DataFrame(columns=["fecha", "valor"])
        try:
            nuevo = self.indec(serie.extra.get("fila", "Nivel general"), serie.extra.get("bloque", "Total nacional"))
        except Exception:
            if hist.empty:
                raise
            nuevo = pd.DataFrame(columns=["fecha", "valor"])   # sin planilla: queda la historia de datos.gob.ar
        df = pd.concat([hist[~hist["fecha"].isin(nuevo["fecha"])], nuevo]).sort_values("fecha")
        if desde:
            df = df[df["fecha"] >= desde]
        return df.reset_index(drop=True)


MESES = {m: i + 1 for i, m in enumerate(["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                                          "septiembre", "octubre", "noviembre", "diciembre"])}


class IndecSalarios:
    """Índice de salarios directo del INDEC (planilla "variaciones_salarios_MM_AA.xls", Cuadro 1, oct-2016=100).
    Campo extra `columna`: encabezado del sector (por defecto "Total índice de salarios"); se toma su número índice."""
    PAGINA = "https://www.indec.gob.ar/Nivel4/Tema/4/31/61"

    def __init__(self, http: Http):
        self.http = http
        self.dg = DatosGob(http)
        self._c: pd.DataFrame | None = None

    def verificar(self, serie: Serie) -> str | None:
        return None

    def cuadro(self) -> pd.DataFrame:
        if self._c is None:
            import re
            html = self.http.s.get(self.PAGINA, timeout=60, headers={"User-Agent": "Mozilla/5.0"}).text
            arch = set(re.findall(r"ftp/cuadros/sociedad/variaciones_salarios_(\d\d)_(\d\d)\.xls", html))
            if not arch:
                raise RuntimeError("no encontré la planilla del índice de salarios en la página del INDEC")
            mm, aa = max(arch, key=lambda x: (x[1], x[0]))
            r = self.http.s.get(f"https://www.indec.gob.ar/ftp/cuadros/sociedad/variaciones_salarios_{mm}_{aa}.xls", timeout=90,
                                headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            self._c = pd.read_excel(io.BytesIO(r.content), sheet_name="Cuadro 1", header=None, engine="xlrd")
        return self._c

    def indec(self, columna: str) -> pd.DataFrame:
        c = self.cuadro()
        cab = c.iloc[2:4].fillna("").astype(str)
        js = [j for j in range(c.shape[1]) if any(columna.lower() in cab.iat[k, j].lower() for k in range(2))]
        if not js:
            raise RuntimeError(f"no está la columna «{columna}» en el índice de salarios")
        j = js[0] + 1   # al lado de la variación porcentual está el número índice
        anio, out = None, []
        for i in range(c.shape[0]):
            a = pd.to_numeric(c.iat[i, 0], errors="coerce")
            if pd.notna(a) and 2000 < a < 2100:
                anio = int(a)
            mes = MESES.get(str(c.iat[i, 1]).strip().lower())
            v = pd.to_numeric(c.iat[i, j], errors="coerce")
            if anio and mes and pd.notna(v):
                out.append({"fecha": date(anio, mes, 1), "valor": float(v)})
        return pd.DataFrame(out)

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        try:
            hist = self.dg.datos(serie, None)
        except Exception:
            hist = pd.DataFrame(columns=["fecha", "valor"])
        try:
            nuevo = self.indec(serie.extra.get("columna", "Total índice de salarios"))
        except Exception:
            if hist.empty:
                raise
            nuevo = pd.DataFrame(columns=["fecha", "valor"])
        df = pd.concat([hist[~hist["fecha"].isin(nuevo["fecha"])], nuevo]).sort_values("fecha")
        if desde:
            df = df[df["fecha"] >= desde]
        return df.reset_index(drop=True)


class IndecEmae:
    """EMAE directo del INDEC (planilla "sh_emae_mensual_base2004.xls", base 2004=100). Trae la serie completa con las
    revisiones del INDEC; datos.gob.ar queda solo como respaldo. Campo extra `columna`: 2 = serie original,
    4 = desestacionalizada, 6 = tendencia-ciclo."""
    URL = "https://www.indec.gob.ar/ftp/cuadros/economia/sh_emae_mensual_base2004.xls"

    def __init__(self, http: Http):
        self.http = http
        self.dg = DatosGob(http)
        self._t: pd.DataFrame | None = None

    def verificar(self, serie: Serie) -> str | None:
        return None

    def tabla(self) -> pd.DataFrame:
        if self._t is None:
            r = self.http.s.get(self.URL, timeout=90, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            if not r.content.startswith(b"\xd0\xcf"):
                raise RuntimeError("el INDEC no devolvió la planilla del EMAE")
            self._t = pd.read_excel(io.BytesIO(r.content), sheet_name=0, header=None, engine="xlrd")
        return self._t

    def indec(self, col: int) -> pd.DataFrame:
        t, anio, out = self.tabla(), None, []
        for i in range(t.shape[0]):
            a = pd.to_numeric(t.iat[i, 0], errors="coerce")
            if pd.notna(a) and 2000 < a < 2100:
                anio = int(a)
            mes = MESES.get(str(t.iat[i, 1]).strip().lower())
            v = pd.to_numeric(t.iat[i, col], errors="coerce")
            if anio and mes and pd.notna(v):
                out.append({"fecha": date(anio, mes, 1), "valor": float(v)})
        return pd.DataFrame(out)

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        try:
            df = self.indec(int(serie.extra.get("columna", 2)))
            if len(df) < 100:
                raise RuntimeError("planilla del EMAE incompleta")
        except Exception:
            df = self.dg.datos(serie, None)   # sin planilla: datos.gob.ar
        if desde:
            df = df[df["fecha"] >= desde]
        return df.reset_index(drop=True)
