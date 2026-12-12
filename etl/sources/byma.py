"""Dólar MEP y CCL con precios de BYMA (implícitos en el bono AL30).

BYMA publica gratis, en su API de datos abiertos (open.bymadata.com.ar, con 20 minutos
de demora), los precios de los bonos y su historia de los últimos dos años:

    MEP = precio del AL30 en pesos / precio del AL30 en dólares MEP (AL30D)
    CCL = precio del AL30 en pesos / precio del AL30 en dólares cable (AL30C)

con liquidación a 24 horas, que es el plazo estándar. Los índices oficiales "Dólar BYMA" y
"CCL BYMA" son un producto pago de BYMA, por eso se usa este cálculo, que es el método
habitual del mercado y da valores prácticamente iguales.

Para las fechas anteriores a la historia disponible en BYMA (diciembre de 2024) la serie se
empalma con Ámbito Financiero. Se devuelven las columnas `byma` y `ambito` por separado.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pandas as pd

from ..common import Http, Serie
from .medios import Medios

AR = timezone(timedelta(hours=-3))
BASE = "https://open.bymadata.com.ar/vanoms-be-core/rest/api/bymadata/free/"
BONOS = {"mep": ("AL30", "AL30D", "dolarrava/mep"), "ccl": ("AL30", "AL30C", "dolarrava/cl")}


class Byma:
    def __init__(self, http: Http):
        self.http = http
        self.medios = Medios(Http())

    def verificar(self, serie: Serie) -> str | None:
        return None if serie.fuente_id in BONOS else f"fuente_id '{serie.fuente_id}' no reconocido (mep o ccl)"

    def _historia(self, especie: str, desde: date) -> pd.Series:
        d1 = int(datetime(desde.year, desde.month, desde.day, tzinfo=AR).timestamp())
        d2 = int((datetime.now(AR) + timedelta(days=1)).timestamp())
        d = self.http.get_json(BASE + "chart/historical-series/history",
                               {"symbol": f"{especie} 24HS", "resolution": "D", "from": d1, "to": d2})
        if d.get("s") != "ok":
            return pd.Series(dtype=float)
        fechas = [datetime.fromtimestamp(t, AR).date() for t in d["t"]]
        return pd.Series(d["c"], index=fechas, dtype=float)

    def _hoy(self) -> dict[str, float]:
        """Últimos precios del día (24 hs) de los bonos públicos."""
        r = self.http.s.post(BASE + "public-bonds", json={"excludeZeroPxAndQty": True, "T1": True, "T0": False},
                             timeout=self.http.timeout)
        r.raise_for_status()
        precios = {}
        for f in r.json().get("data", []):
            if f.get("settlementType") == "2" and f.get("symbol"):
                p = f.get("closingPrice") or f.get("trade")
                if p:
                    precios[f["symbol"]] = float(p)
        return precios

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        pesos, dolares, ruta_ambito = BONOS[serie.fuente_id]
        inicio_byma = max(desde or date(2000, 1, 1), date.today() - timedelta(days=729))
        ars, usd = self._historia(pesos, inicio_byma), self._historia(dolares, inicio_byma)
        byma = (ars / usd).dropna()
        # Precio del día, si el mercado operó hoy
        try:
            p = self._hoy()
            if p.get(pesos) and p.get(dolares) and date.today().weekday() < 5:
                byma.loc[date.today()] = p[pesos] / p[dolares]
        except Exception:  # noqa: BLE001 - la historia alcanza; el día se completa en la próxima corrida
            pass
        if byma.empty:
            raise RuntimeError(f"BYMA no devolvió precios de {pesos}/{dolares}")
        byma = byma[byma > 0].sort_index()
        df = pd.DataFrame({"byma": byma})
        # Empalme con Ámbito antes del primer dato de BYMA (solo hace falta en una carga completa)
        if desde is None or desde < byma.index[0]:
            ambito = self.medios.ambito(ruta_ambito, desde or date(2011, 1, 1))
            ambito = ambito[ambito.index < byma.index[0]]
            df = pd.concat([df, pd.DataFrame({"ambito": ambito})])
        if "ambito" not in df:
            df["ambito"] = float("nan")
        df.index.name = "fecha"
        df["valor"] = df["byma"].fillna(df["ambito"])
        return df.reset_index()[["fecha", "valor", "byma", "ambito"]]


class BymaEspecie:
    """Precio de cierre diario de una acción o CEDEAR en BYMA (liquidación 24 hs), con el
    último precio del día durante la rueda. La API gratuita trae dos años de historia."""

    PANELES = ("leading-equity", "general-equity", "cedears", "public-bonds", "negociable-obligations")

    def __init__(self, http: Http):
        self.http = http
        self._hoy: dict[str, float] | None = None

    def verificar(self, serie: Serie) -> str | None:
        return None

    def _precios_hoy(self) -> dict[str, float]:
        if self._hoy is None:
            self._hoy = {}
            if date.today().weekday() < 5:
                for panel in self.PANELES:
                    try:
                        r = self.http.s.post(BASE + panel, json={"excludeZeroPxAndQty": True, "T1": True, "T0": False},
                                             timeout=self.http.timeout)
                        r.raise_for_status()
                        filas = r.json()
                        filas = filas.get("data", filas) if isinstance(filas, dict) else filas
                        for f in filas:
                            p = f.get("trade") or f.get("closingPrice")
                            if f.get("settlementType") == "2" and p:
                                self._hoy.setdefault(f["symbol"], float(p))
                    except Exception:  # noqa: BLE001
                        continue
        return self._hoy

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        inicio = max(desde or date(2000, 1, 1), date.today() - timedelta(days=729))
        d1 = int(datetime(inicio.year, inicio.month, inicio.day, tzinfo=AR).timestamp())
        d2 = int((datetime.now(AR) + timedelta(days=1)).timestamp())
        d = self.http.get_json(BASE + "chart/historical-series/history",
                               {"symbol": f"{serie.fuente_id} 24HS", "resolution": "D", "from": d1, "to": d2})
        if d.get("s") != "ok" and not self._precios_hoy().get(serie.fuente_id):
            raise RuntimeError(f"BYMA no devolvió historia de {serie.fuente_id}")
        fechas = [datetime.fromtimestamp(t, AR).date() for t in d.get("t", [])]
        s = pd.Series(d.get("c", []), index=fechas, dtype=float)
        precio = self._precios_hoy().get(serie.fuente_id)
        if precio:
            s.loc[date.today()] = precio
        s = s[s > 0].groupby(level=0).last()
        return pd.DataFrame({"fecha": s.index, "valor": s.values})
