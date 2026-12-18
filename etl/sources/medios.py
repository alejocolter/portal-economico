"""Dólares paralelos (blue, MEP, CCL) como promedio de Ámbito Financiero y El Cronista.

- Ámbito: API pública de mercados.ambito.com, con historia completa.
- El Cronista: no tiene API; sus páginas de moneda traen incrustados el valor del día
  y una historia de unos 10 meses, que se leen del HTML.

Se usa siempre el precio de venta. En cada fecha el valor es el promedio de las fuentes
disponibles: si alguna no publicó ese día (o antes de que exista su historia), se usa la otra.
Además de la serie promedio se devuelven las columnas `ambito` y `cronista`, que el ETL
guarda como series auxiliares (`<id>__ambito`, `<id>__cronista`).
"""
from __future__ import annotations

import re
import time
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from ..common import Http, Serie, hoy_ar

AR = timezone(timedelta(hours=-3))

FUENTES = {
    # fuente_id: (ruta en Ámbito, página de El Cronista, Ric en El Cronista)
    "blue": ("dolar/informal", "ARSB", "ARSB="),
    "mep": ("dolarrava/mep", "ARSMEP", "ARSMEP="),
    "ccl": ("dolarrava/cl", "ARSCONT", "ARSCONT2="),
}
AMBITO = "https://mercados.ambito.com/"
CRONISTA = "https://www.cronista.com/MercadosOnline/moneda/{}/"
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/131.0 Safari/537.36"}


def _num(txt: str) -> float:
    return float(str(txt).replace(".", "").replace(",", "."))


class Medios:
    def __init__(self, http: Http):
        self.http = http
        self.http.s.headers.update(HEADERS)

    def verificar(self, serie: Serie) -> str | None:
        if serie.fuente_id not in FUENTES:
            return f"fuente_id '{serie.fuente_id}' no reconocido (usar blue, mep o ccl)"
        return None

    # ------------------------------------------------------------ Ámbito
    def _ambito_tramo(self, ruta: str, d1: date, d2: date) -> list | None:
        """Pide un tramo; si falla, lo parte en dos hasta aislar los días que dan error
        (Ámbito devuelve HTTP 500 para algunos rangos con datos dañados)."""
        url = f"{AMBITO}{ruta}/historico-general/{d1:%d-%m-%Y}/{d2:%d-%m-%Y}"
        for intento in range(4):
            try:
                r = self.http.s.get(url, timeout=self.http.timeout)
                if r.status_code == 200:
                    time.sleep(0.4)
                    return r.json()[1:]
                if r.status_code == 500 and intento >= 1:
                    break  # error propio del rango (datos dañados): conviene partirlo
            except Exception:  # noqa: BLE001
                pass
            time.sleep(2 * (intento + 1))  # pausa ante cortes o límites de pedidos
        if (d2 - d1).days <= 3:
            self.dias_perdidos += (d2 - d1).days + 1
            return []
        medio = d1 + (d2 - d1) / 2
        return (self._ambito_tramo(ruta, d1, medio) or []) + (self._ambito_tramo(ruta, medio + timedelta(days=1), d2) or [])

    def ambito(self, ruta: str, desde: date) -> pd.Series:
        hasta = hoy_ar()
        self.dias_perdidos = 0
        filas, d1 = [], desde
        while d1 <= hasta:
            d2 = min(date(d1.year + (d1.month > 9), (d1.month + 2) % 12 + 1, 1) - timedelta(days=1), hasta)
            filas += self._ambito_tramo(ruta, d1, d2)
            d1 = d2 + timedelta(days=1)
        obs = []
        for f in filas:
            try:
                obs.append((datetime.strptime(f[0], "%d/%m/%Y").date(), _num(f[-1])))  # última columna: venta/referencia
            except (ValueError, IndexError):
                continue
        # Valor del día (puede no estar todavía en el histórico)
        hoy = self.http.get_json(f"{AMBITO}{ruta}/variacion")
        f_hoy = datetime.strptime(hoy["fecha"].split(" - ")[0], "%d/%m/%Y").date()
        obs.append((f_hoy, _num(hoy.get("venta") or hoy.get("valor"))))
        s = pd.DataFrame(obs, columns=["fecha", "v"]).groupby("fecha")["v"].mean()
        return s[s > 0]

    # ------------------------------------------------------------ El Cronista
    def cronista(self, pagina: str, ric: str) -> pd.Series:
        r = self.http.s.get(CRONISTA.format(pagina), timeout=self.http.timeout)
        r.raise_for_status()
        html = r.text
        patron_hist = re.compile(r'\{"Compra":([\d.]+),"Venta":([\d.]+),"Ric":"' + re.escape(ric)
                                 + r'","Fecha":"/Date\((\d+)\)/"')
        obs = [(datetime.fromtimestamp(int(ms) / 1000, AR).date(), float(v)) for _, v, ms in patron_hist.findall(html)]
        # Cotización actual del bloque principal de la página
        m = re.search(r'"Compra":([\d.]+),"Venta":([\d.]+),"Ultimo":[\d.]+,"ValorCierreAnterior":[\d.]+,'
                      r'[^{}]*?"Ric":"' + re.escape(ric) + r'"[^{}]*?"UltimaActualizacion":"/Date\((\d+)\)/"', html)
        if m:
            obs.append((datetime.fromtimestamp(int(m.group(3)) / 1000, AR).date(), float(m.group(2))))
        if not obs:
            raise RuntimeError(f"El Cronista: no encontré cotizaciones de {ric} en la página {pagina}")
        s = pd.DataFrame(obs, columns=["fecha", "v"]).groupby("fecha")["v"].mean()
        return s[s > 0]

    # ------------------------------------------------------------ promedio
    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        ruta, pagina, ric = FUENTES[serie.fuente_id]
        inicio = desde or date(2011, 1, 1)
        partes, errores = {}, []
        try:
            partes["ambito"] = self.ambito(ruta, inicio)
        except Exception as e:  # noqa: BLE001
            errores.append(f"Ámbito: {e}")
        try:
            partes["cronista"] = self.cronista(pagina, ric)
        except Exception as e:  # noqa: BLE001
            errores.append(f"El Cronista: {e}")
        if not partes:
            raise RuntimeError("; ".join(errores))
        df = pd.DataFrame(partes)
        df.index.name = "fecha"
        df = df[df.index >= inicio]
        df["valor"] = df[list(partes)].mean(axis=1)
        df = df.reset_index()
        for col in ("ambito", "cronista"):
            if col not in df:
                df[col] = float("nan")
        if errores:
            # Se carga igual con la fuente disponible, pero queda registrado como advertencia
            df.attrs["advertencia"] = "; ".join(errores)
        return df[["fecha", "valor", "ambito", "cronista"]]


class CronistaIndice:
    """Índices bursátiles publicados por El Cronista (MercadosOnline): valor del día e
    historia reciente incrustados en la página del índice."""

    URL = "https://www.cronista.com/MercadosOnline/indice.html?id={}"

    def __init__(self, http: Http):
        self.http = http
        self.http.s.headers.update(HEADERS)

    def verificar(self, serie: Serie) -> str | None:
        return None

    def datos(self, serie: Serie, desde: date | None) -> pd.DataFrame:
        r = self.http.s.get(self.URL.format(serie.fuente_id), timeout=self.http.timeout)
        r.raise_for_status()
        ric = re.escape(serie.fuente_id)
        obs = [(datetime.fromtimestamp(int(ms) / 1000, AR).date(), float(v)) for v, ms in re.findall(
            r'"Venta":([\d.]+),"VariacionPorcentual":[-\d.]+,"Ric":"' + ric + r'","Fecha":"/Date\((\d+)\)/"', r.text)]
        m = re.search(r'"Ultimo":([\d.]+),"ValorCierreAnterior":[\d.]+,[^{}]*?"Ric":"' + ric
                      + r'"[^{}]*?"UltimaActualizacion":"/Date\((\d+)\)/"', r.text)
        if m:
            obs.append((datetime.fromtimestamp(int(m.group(2)) / 1000, AR).date(), float(m.group(1))))
        if not obs:
            raise RuntimeError(f"El Cronista: no encontré datos del índice {serie.fuente_id}")
        s = pd.DataFrame(obs, columns=["fecha", "valor"]).groupby("fecha")["valor"].last()
        s = s[s > 0]
        if desde:
            s = s[s.index >= desde]
        return pd.DataFrame({"fecha": s.index, "valor": s.values})
