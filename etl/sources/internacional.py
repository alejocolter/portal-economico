"""Fuentes oficiales para la sección Internacional.

- TesoroEEUU: curva de rendimientos diaria del Tesoro de Estados Unidos (home.treasury.gov), un CSV por año.
  fuente_id = columna del CSV ("2 Yr", "10 Yr"…).
- NYFed: tasa efectiva de fondos federales (EFFR) de la Fed de Nueva York; fuente_id "effr", "techo" o "piso"
  (el rango objetivo que fija la Fed).
- Fred: series de la Reserva Federal de St. Louis vía el CSV público de sus gráficos (inflación, desempleo, empleo).
- BCB: series del Banco Central de Brasil (SGS); fuente_id = código de la serie. Las diarias se piden de a 10 años.
"""
from __future__ import annotations

import io
from datetime import date, timedelta

import pandas as pd

from ..common import Http, Serie, hoy_ar


def _df(fechas, valores) -> pd.DataFrame:
    df = pd.DataFrame({"fecha": pd.DatetimeIndex(pd.to_datetime(list(fechas))).date, "valor": pd.to_numeric(list(valores), errors="coerce")})
    return df.dropna().drop_duplicates("fecha", keep="last").sort_values("fecha").reset_index(drop=True)


class TesoroEEUU:
    URL = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{a}/all"
           "?type=daily_treasury_yield_curve&field_tdr_date_value={a}&page&_format=csv")

    def __init__(self, http: Http):
        self.http = http
        self._anios: dict[int, pd.DataFrame] = {}

    def verificar(self, serie: Serie) -> str | None:
        return None

    def _anio(self, a: int) -> pd.DataFrame:
        if a not in self._anios:
            r = self.http.s.get(self.URL.format(a=a), timeout=60, headers={"User-Agent": "Mozilla/5.0"})
            r.raise_for_status()
            self._anios[a] = pd.read_csv(io.BytesIO(r.content)) if r.content.strip() else pd.DataFrame()
        return self._anios[a]

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        a0 = max((desde or date(2006, 1, 1)).year, 2006)
        partes = []
        for a in range(a0, hoy_ar().year + 1):
            df = self._anio(a)
            if not df.empty and serie.fuente_id in df.columns:
                partes.append(_df(pd.to_datetime(df["Date"], format="%m/%d/%Y"), df[serie.fuente_id]))
        if not partes:
            raise RuntimeError(f"el Tesoro no trae la columna {serie.fuente_id}")
        out = pd.concat(partes).drop_duplicates("fecha", keep="last").sort_values("fecha")
        return out[out["fecha"] >= desde] if desde else out


class NYFed:
    URL = "https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json"

    def __init__(self, http: Http):
        self.http = http
        self._d: pd.DataFrame | None = None

    def verificar(self, serie: Serie) -> str | None:
        return None

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        if self._d is None:
            ini = date(2010, 1, 1) if not desde else desde - timedelta(days=10)
            j = self.http.get_json(self.URL, {"startDate": ini.isoformat(), "endDate": hoy_ar().isoformat()})
            self._d = pd.DataFrame(j.get("refRates", []))
        d = self._d
        if d.empty:
            raise RuntimeError("la Fed de Nueva York no devolvió datos")
        col = {"effr": "percentRate", "techo": "targetRateTo", "piso": "targetRateFrom"}[serie.fuente_id]
        out = _df(d["effectiveDate"], d[col])
        return out[out["fecha"] >= desde] if desde else out


class Fred:
    """Series mensuales de Estados Unidos. Primero intenta el CSV público de FRED; si no responde, va directo a la API
    de la Oficina de Estadísticas Laborales (BLS). Las transformaciones se calculan acá, igual para las dos fuentes:
    pc1 = variación % contra el mismo mes del año anterior; chg = diferencia con el mes anterior."""
    URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
    BLS = {"CPIAUCSL": "CUSR0000SA0", "CPILFESL": "CUSR0000SA0L1E", "UNRATE": "LNS14000000", "PAYEMS": "CES0000000001"}

    def __init__(self, http: Http):
        self.http = http
        self._niveles: dict[str, pd.DataFrame] = {}

    def verificar(self, serie: Serie) -> str | None:
        return None

    def _fred(self, sid: str) -> pd.DataFrame:
        r = self.http.s.get(self.URL, params={"id": sid, "cosd": "1995-01-01"}, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        df = pd.read_csv(io.BytesIO(r.content))
        return _df(df.iloc[:, 0], df.iloc[:, 1].replace(".", None))

    def _bls(self, sid: str) -> pd.DataFrame:
        filas, fin = [], hoy_ar().year
        for ini in range(fin - 19, fin + 1, 10):   # la API sin registro da hasta 10 años por pedido
            r = self.http.s.post("https://api.bls.gov/publicAPI/v1/timeseries/data/", timeout=60,
                                 json={"seriesid": [self.BLS[sid]], "startyear": str(ini), "endyear": str(min(ini + 9, fin))})
            j = r.json()
            if j.get("status") != "REQUEST_SUCCEEDED":
                raise RuntimeError("BLS: " + "; ".join(j.get("message", [])))
            for x in j["Results"]["series"][0]["data"]:
                if x["period"].startswith("M") and x["period"] != "M13":
                    filas.append((f"{x['year']}-{x['period'][1:]}-01", x["value"]))
        return _df([f for f, _ in filas], [v for _, v in filas])

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        sid = serie.fuente_id
        if sid not in self._niveles:
            try:
                self._niveles[sid] = self._fred(sid)
            except Exception:
                self._niveles[sid] = self._bls(sid)
        d = self._niveles[sid].copy()
        t = serie.extra.get("transformacion")
        if t == "pc1":
            d["valor"] = (d["valor"] / d["valor"].shift(12) - 1) * 100
        elif t == "chg":
            d["valor"] = d["valor"].diff()
        d = d.dropna().reset_index(drop=True)
        return d[d["fecha"] >= desde] if desde else d


class BCB:
    URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{id}/dados"

    def __init__(self, http: Http):
        self.http = http

    def verificar(self, serie: Serie) -> str | None:
        return None

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        ini, fin, partes = desde or date(2005, 1, 1), hoy_ar(), []
        while ini <= fin:
            hasta = min(date(ini.year + 9, 12, 31), fin)
            j = self.http.get_json(self.URL.format(id=serie.fuente_id),
                                   {"formato": "json", "dataInicial": ini.strftime("%d/%m/%Y"), "dataFinal": hasta.strftime("%d/%m/%Y")})
            if j:
                partes.append(_df(pd.to_datetime([x["data"] for x in j], format="%d/%m/%Y"), [x["valor"] for x in j]))
            ini = hasta + timedelta(days=1)
        if not partes:
            raise RuntimeError(f"el Banco Central de Brasil no devolvió datos de la serie {serie.fuente_id}")
        out = pd.concat(partes).drop_duplicates("fecha", keep="last")
        return out[out["fecha"] <= fin].reset_index(drop=True)   # el SGS publica la Selic meta con fechas futuras
