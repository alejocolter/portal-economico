"""Utilidades compartidas: rutas, catálogo y cliente HTTP con reintentos."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import logging
import os
import time
from urllib.parse import urlparse
from dataclasses import dataclass, field
from pathlib import Path

import requests
import yaml


def hoy_ar() -> date:
    """Fecha de hoy en Buenos Aires. Los servidores de GitHub usan UTC: después de las 21 h
    de Argentina ya es "mañana" para ellos, y una cotización de cierre quedaba fechada al día siguiente."""
    return datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).date()


def rueda_abierta() -> bool:
    """True si hoy hay rueda en BYMA y ya abrió (días hábiles desde las 11 h de Argentina). Antes de la
    apertura, los paneles todavía muestran el cierre anterior: fecharlo hoy repetía el precio y la
    variación del día daba 0%."""
    ahora = datetime.now(ZoneInfo("America/Argentina/Buenos_Aires"))
    return ahora.weekday() < 5 and ahora.hour >= 11

ROOT = Path(__file__).resolve().parent.parent
CATALOG_PATH = ROOT / "catalog" / "series.yaml"
CATALOGOS_EXTRA = [ROOT / "catalog" / "mercados.yaml", ROOT / "catalog" / "renta_fija.yaml", ROOT / "catalog" / "provincias.yaml", ROOT / "catalog" / "internacional.yaml"]
DB_PATH = Path(os.environ.get("PORTAL_DB", ROOT / "data" / "portal.duckdb"))

# Días sin dato nuevo tolerados por defecto, según frecuencia
MAX_DIAS_DEFAULT = {"D": 7, "M": 75, "T": 200, "A": 800}

log = logging.getLogger("portal")


@dataclass
class Serie:
    id: str
    nombre: str
    categoria: str
    fuente: str
    fuente_id: str
    frecuencia: str
    unidad: str
    descripcion: str
    subtema: str | None = None
    fuente_nombre: str | None = None
    control: str | None = None
    max_dias: int | None = None
    extra: dict = field(default_factory=dict)

    @property
    def clave_fuente(self) -> str:
        """Identifica de dónde sale la serie; si cambia, el ETL recarga toda su historia."""
        r = self.extra.get("recarga")
        return f"{self.fuente}:{self.fuente_id}" + (f"#r{r}" if r else "")

    @property
    def tolerancia_dias(self) -> int:
        vence = self.extra.get("vence")
        if vence and str(vence) < hoy_ar().isoformat():
            return 100000  # instrumento vencido: ya no cotiza y no debe alertar
        return self.max_dias or MAX_DIAS_DEFAULT.get(self.frecuencia, 30)


def cargar_catalogo(path: Path = CATALOG_PATH, extras: bool = True) -> list[Serie]:
    """Lee el catálogo principal y, si `extras`, también los catálogos adicionales (mercados)."""
    items = yaml.safe_load(path.read_text(encoding="utf-8"))["series"]
    if extras and path == CATALOG_PATH:
        for extra in CATALOGOS_EXTRA:
            if extra.exists():
                items += yaml.safe_load(extra.read_text(encoding="utf-8"))["series"]
    campos = Serie.__dataclass_fields__.keys()
    series, vistos = [], set()
    for item in items:
        if item["id"] in vistos:
            raise ValueError(f"id duplicado en el catálogo: {item['id']}")
        vistos.add(item["id"])
        item = dict(item)
        item["fuente_id"] = str(item["fuente_id"])
        item["descripcion"] = " ".join(str(item["descripcion"]).split())
        extra = {k: v for k, v in item.items() if k not in campos}
        base = {k: v for k, v in item.items() if k in campos}
        series.append(Serie(**base, extra=extra))
    return series


class Http:
    """Sesión HTTP con reintentos exponenciales y pausa entre pedidos."""

    def __init__(self, reintentos: int = 3, pausa: float = 0.3, timeout: int = 25):
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": "portal-economico/1.0 (uso personal)",
            "Accept-Encoding": "gzip",
        })
        self.reintentos, self.pausa, self.timeout = reintentos, pausa, timeout
        self.fallas = {}  # host -> pedidos seguidos que fallaron todos sus reintentos

    def get_json(self, url: str, params: dict | None = None):
        host = urlparse(url).netloc
        if self.fallas.get(host, 0) >= 2:
            # Si un sitio está caído, no insistir con cada serie: se reintenta en la próxima corrida.
            raise RuntimeError(f"{host} no responde en esta corrida; se saltea")
        ultimo_error = None
        for intento in range(self.reintentos):
            try:
                r = self.s.get(url, params=params, timeout=self.timeout)
                if r.status_code == 404:
                    r.raise_for_status()  # no tiene sentido reintentar
                if r.status_code >= 500 or r.status_code == 429:
                    raise requests.HTTPError(f"HTTP {r.status_code}", response=r)
                r.raise_for_status()
                time.sleep(self.pausa)
                datos = r.json()
                self.fallas[host] = 0
                return datos
            except requests.HTTPError as e:
                if e.response is not None and e.response.status_code == 404:
                    raise
                ultimo_error = e
            except (requests.ConnectionError, requests.Timeout, ValueError) as e:
                ultimo_error = e
            espera = 2 ** intento
            log.warning("Error en %s (intento %d): %s. Reintento en %ss",
                        url, intento + 1, ultimo_error, espera)
            time.sleep(espera)
        self.fallas[host] = self.fallas.get(host, 0) + 1
        raise RuntimeError(f"Falló {url} tras {self.reintentos} intentos: {ultimo_error}")
