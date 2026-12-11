"""Acceso a datos y catálogo para la app."""
from __future__ import annotations

import os
import sys
import tempfile
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import duckdb
import pandas as pd
import requests
import streamlit as st
import yaml

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from etl.common import cargar_catalogo  # noqa: E402

FRECUENCIAS = {"D": "Diaria", "M": "Mensual", "T": "Trimestral"}
FUENTES = {"bcra": "BCRA", "datos_gob": "INDEC / Min. de Economía (datos.gob.ar)",
           "medios": "Promedio de El Cronista y Ámbito Financiero",
           "byma": "BYMA",
           "argentinadatos": "argentinadatos.com"}


# ---------------------------------------------------------------- configuración
def _config(clave: str) -> str | None:
    try:
        if clave in st.secrets:
            return st.secrets[clave]
    except Exception:  # noqa: BLE001 - no hay secrets.toml
        pass
    return os.environ.get(clave)


@st.cache_resource(ttl=timedelta(hours=3), show_spinner="Descargando la base actualizada…")
def ruta_db() -> str:
    """Usa la base local si existe; si no, baja la última publicada por el ETL."""
    local = Path(_config("PORTAL_DB") or ROOT / "data" / "portal.duckdb")
    repo, token, url = _config("GITHUB_REPO"), _config("GITHUB_TOKEN"), _config("DATA_URL")
    destino = Path(tempfile.gettempdir()) / "portal.duckdb"
    if repo and token:
        h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
        rel = requests.get(f"https://api.github.com/repos/{repo}/releases/tags/data-latest",
                           headers=h, timeout=30)
        rel.raise_for_status()
        asset = next(a for a in rel.json()["assets"] if a["name"] == "portal.duckdb")
        r = requests.get(asset["url"], headers={**h, "Accept": "application/octet-stream"}, timeout=120)
        r.raise_for_status()
        destino.write_bytes(r.content)
        return str(destino)
    if repo and not url:
        url = f"https://github.com/{repo}/releases/download/data-latest/portal.duckdb"
    if url:
        r = requests.get(url, timeout=120)
        r.raise_for_status()
        destino.write_bytes(r.content)
        return str(destino)
    if local.exists():
        return str(local)
    st.error("No encuentro la base de datos. Corré `python -m etl.run` o configurá GITHUB_REPO.")
    st.stop()


def consulta(sql: str, params: list | None = None) -> pd.DataFrame:
    with duckdb.connect(ruta_db(), read_only=True) as con:
        return con.execute(sql, params or []).df()


# ---------------------------------------------------------------- catálogo
@dataclass
class Subtema:
    slug: str
    nombre: str
    series: list[str]


@dataclass
class Seccion:
    slug: str
    nombre: str
    intro: str
    subtemas: list[Subtema]

    @property
    def series(self) -> list[str]:
        return [s for t in self.subtemas for s in t.series]

    def subtema(self, slug: str) -> Subtema | None:
        return next((t for t in self.subtemas if t.slug == slug), None)


@st.cache_data
def catalogo() -> pd.DataFrame:
    filas = []
    for s in cargar_catalogo():
        filas.append({"id": s.id, "nombre": s.nombre, "categoria": s.categoria, "subtema": s.subtema,
                      "fuente": s.fuente, "frecuencia": s.frecuencia, "unidad": s.unidad,
                      "fuente_nombre": s.fuente_nombre or FUENTES.get(s.fuente, s.fuente),
                      "descripcion": s.descripcion})
    return pd.DataFrame(filas).set_index("id")


@st.cache_data
def secciones() -> list[Seccion]:
    raw = yaml.safe_load((ROOT / "catalog" / "secciones.yaml").read_text(encoding="utf-8"))
    cat = catalogo()
    out = []
    for s in raw["secciones"]:
        subs = []
        for t in s["subtemas"]:
            ids = cat[(cat["categoria"] == s["nombre"]) & (cat["subtema"] == t["slug"])].index.tolist()
            subs.append(Subtema(t["slug"], t["nombre"], ids))
        out.append(Seccion(s["slug"], s["nombre"], " ".join(s["intro"].split()), subs))
    return out


def seccion_de(serie_id: str) -> tuple[Seccion, Subtema] | None:
    for s in secciones():
        for t in s.subtemas:
            if serie_id in t.series:
                return s, t
    return None


# ---------------------------------------------------------------- datos
@st.cache_data(ttl=timedelta(hours=3))
def estado() -> pd.DataFrame:
    return consulta("SELECT * FROM estado").set_index("id")


@st.cache_data(ttl=timedelta(hours=3))
def serie(serie_id: str) -> pd.Series:
    df = consulta("SELECT fecha, valor FROM observaciones WHERE serie_id = ? ORDER BY fecha", [serie_id])
    df["fecha"] = pd.to_datetime(df["fecha"])
    return df.set_index("fecha")["valor"]


def brecha(a: str, b: str) -> pd.Series:
    """Brecha porcentual entre dos tipos de cambio diarios (a sobre b)."""
    sa, sb = serie(a), serie(b)
    sb = sb.reindex(sa.index, method="ffill", tolerance=pd.Timedelta(days=5))
    return ((sa / sb - 1) * 100).dropna()


BRECHAS = {
    "brecha_mep": ("Brecha MEP vs. mayorista", "dolar_mep", "tc_mayorista",
                   "Diferencia porcentual entre el dólar MEP y el mayorista oficial. Mide cuánto más "
                   "caro es dolarizarse vía bonos que al tipo de cambio oficial."),
    "brecha_ccl": ("Brecha CCL vs. mayorista", "dolar_ccl", "tc_mayorista",
                   "Diferencia porcentual entre el contado con liquidación y el mayorista. Es la brecha "
                   "relevante para empresas que giran fondos al exterior."),
    "brecha_blue": ("Brecha blue vs. minorista", "dolar_blue", "tc_minorista",
                    "Diferencia porcentual entre el dólar informal y el oficial minorista que pagan las "
                    "personas en los bancos."),
}


@st.cache_data(ttl=timedelta(hours=3))
def componentes(serie_id: str) -> dict[str, pd.Series]:
    """Cotizaciones de cada medio para las series promediadas (dólares paralelos)."""
    out = {}
    for col, nombre in (("byma", "BYMA"), ("cronista", "El Cronista"), ("ambito", "Ámbito Financiero")):
        df = consulta("SELECT fecha, valor FROM observaciones WHERE serie_id = ? ORDER BY fecha", [f"{serie_id}__{col}"])
        if not df.empty:
            df["fecha"] = pd.to_datetime(df["fecha"])
            out[nombre] = df.set_index("fecha")["valor"]
    return out
