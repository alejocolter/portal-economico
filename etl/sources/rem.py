"""Relevamiento de Expectativas de Mercado (REM) del BCRA.

Cada mes el BCRA encuesta a consultoras, bancos y centros de investigación sobre lo que
esperan para la inflación, el tipo de cambio, la tasa de interés y la actividad. Publica la
base histórica completa en un Excel (hoja "Base de Datos Completa"), con una fila por fecha
de relevamiento, variable y período pronosticado. Acá se toma la mediana de las respuestas.

Claves de fuente_id:
  IPC_MES   inflación mensual esperada para el mes del relevamiento
  IPC_12M   inflación esperada para los próximos 12 meses (i.a.)
  IPC_24M   inflación esperada para los 12 meses siguientes a los próximos 12 (i.a. a 24 meses)
  NUC_12M   inflación núcleo esperada próximos 12 meses
  IPC_ANIO  inflación esperada para diciembre del año en curso (i.a.)
  TC_12M    tipo de cambio mayorista esperado dentro de 12 meses
  TC_ANIO   tipo de cambio mayorista esperado para diciembre del año en curso
  TASA_12M  tasa de interés de referencia esperada dentro de 12 meses (LELIQ, BADLAR o TAMAR según la época)
  PBI_ANIO  crecimiento esperado del PBI en el año en curso (var. % promedio anual)
  PBI_PROX  crecimiento esperado del PBI el año próximo
"""
from __future__ import annotations

import io
from datetime import date

import pandas as pd

from ..common import Http, Serie

URL = "https://www.bcra.gob.ar/archivos/Pdfs/PublicacionesEstadisticas/informes/relevamiento-expectativas-mercado-historico.xlsx"

IPC, NUC, TC, TASA, PBI = "Precios minoristas (IPC nivel general", "Precios minoristas (IPC núcleo", "Tipo de cambio nominal", "Tasa de interés", "PIB a precios constantes"


class Rem:
    def __init__(self, http: Http):
        self.http = http
        self._base: pd.DataFrame | None = None

    def verificar(self, serie: Serie) -> str | None:
        return None

    def base(self) -> pd.DataFrame:
        if self._base is None:
            r = self.http.s.get(URL, timeout=90)
            r.raise_for_status()
            df = pd.read_excel(io.BytesIO(r.content), sheet_name="Base de Datos Completa", header=1)
            df = df.rename(columns={"Fecha de pronóstico": "fecha", "Variable": "var", "Referencia": "ref", "Período": "per", "Mediana": "med"})
            df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
            df = df.dropna(subset=["fecha", "med"])
            df["var"] = df["var"].astype(str)
            df["ref"] = df["ref"].astype(str)
            df["per_txt"] = df["per"].map(lambda p: p.strftime("%Y-%m") if hasattr(p, "strftime") else str(p).strip().lower())
            self._base = df
        return self._base

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        df = self.base()
        clave = serie.fuente_id
        anio = df["fecha"].dt.year.astype(str)
        prox = (df["fecha"].dt.year + 1).astype(str)
        mes = df["fecha"].dt.strftime("%Y-%m")
        es = lambda pref: df["var"].str.startswith(pref)  # noqa: E731
        filtros = {
            "IPC_MES": es(IPC) & (df["ref"] == "var. % mensual") & (df["per_txt"] == mes),
            "IPC_12M": es(IPC) & (df["per_txt"] == "próx. 12 meses"),
            "IPC_24M": es(IPC) & (df["per_txt"] == "próx. 24 meses"),
            "NUC_12M": es(NUC) & (df["per_txt"] == "próx. 12 meses"),
            "IPC_ANIO": es(IPC) & df["ref"].str.startswith("var. % i.a.") & (df["per_txt"] == anio),
            "TC_12M": es(TC) & (df["per_txt"] == "próx. 12 meses"),
            "TC_ANIO": es(TC) & (df["per_txt"] == anio),
            "TASA_12M": es(TASA) & (df["per_txt"] == "próx. 12 meses"),
            "PBI_ANIO": es(PBI) & (df["ref"] == "var. % prom. anual") & (df["per_txt"] == anio),
            "PBI_PROX": es(PBI) & (df["ref"] == "var. % prom. anual") & (df["per_txt"] == prox),
        }
        x = df[filtros[clave]]
        s = x.groupby(x["fecha"].dt.to_period("M").dt.to_timestamp())["med"].last().astype(float)
        if s.empty:
            raise RuntimeError(f"REM sin datos para {clave}")
        return pd.DataFrame({"fecha": s.index.date, "valor": s.values})

    def sendero(self) -> dict:
        """Senderos mensuales esperados en el último relevamiento (para gráficos)."""
        df = self.base()
        ult = df["fecha"].max()
        x = df[(df["fecha"] == ult) & df["per"].map(lambda p: hasattr(p, "strftime"))]
        out = {"fecha": ult.date().isoformat()}
        for clave, pref, ref in (("ipc", IPC, "var. % mensual"), ("nucleo", NUC, "var. % mensual"),
                                 ("tc", TC, "$/USD"), ("tasa", TASA, "TNA; %")):
            y = x[x["var"].str.startswith(pref) & (x["ref"] == ref)].sort_values("per")
            out[clave] = [[p.strftime("%Y-%m-%d"), round(float(v), 4)] for p, v in zip(y["per"], y["med"])]
        return out
