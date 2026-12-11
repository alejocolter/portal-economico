"""Portal Económico — explorador de series, glosario y estado de los datos.

Correr localmente:  streamlit run app/streamlit_app.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.transform import TRANSFORMACIONES, aplicar, es_tasa, resumen_serie  # noqa: E402

st.set_page_config(page_title="Portal Económico", page_icon="📈", layout="wide")

FRECUENCIAS = {"D": "Diaria", "M": "Mensual", "T": "Trimestral"}
FUENTES = {"bcra": "BCRA", "datos_gob": "datos.gob.ar (INDEC / Economía)",
           "argentinadatos": "argentinadatos.com"}


# ---------------------------------------------------------------- datos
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
        # Repo privado: buscar el asset del release 'data-latest' vía API
        h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
        rel = requests.get(f"https://api.github.com/repos/{repo}/releases/tags/data-latest",
                           headers=h, timeout=30)
        rel.raise_for_status()
        asset = next(a for a in rel.json()["assets"] if a["name"] == "portal.duckdb")
        r = requests.get(asset["url"], headers={**h, "Accept": "application/octet-stream"}, timeout=120)
        r.raise_for_status()
        destino.write_bytes(r.content)
        return str(destino)
    if repo and not url:  # Repo público: el asset se baja sin token
        url = f"https://github.com/{repo}/releases/download/data-latest/portal.duckdb"
    if url:
        r = requests.get(url, timeout=120)
        r.raise_for_status()
        destino.write_bytes(r.content)
        return str(destino)
    if local.exists():
        return str(local)
    st.error("No encuentro la base de datos. Corré `python -m etl.run` o configurá DATA_URL.")
    st.stop()


def consulta(sql: str, params: list | None = None) -> pd.DataFrame:
    with duckdb.connect(ruta_db(), read_only=True) as con:
        return con.execute(sql, params or []).df()


@st.cache_data(ttl=timedelta(hours=3))
def meta() -> pd.DataFrame:
    return consulta("SELECT * FROM estado e JOIN series_meta m USING (id, nombre, categoria, fuente, frecuencia, tolerancia_dias) ORDER BY categoria, nombre")


@st.cache_data(ttl=timedelta(hours=3))
def serie(serie_id: str) -> pd.Series:
    df = consulta("SELECT fecha, valor FROM observaciones WHERE serie_id = ? ORDER BY fecha", [serie_id])
    df["fecha"] = pd.to_datetime(df["fecha"])
    return df.set_index("fecha")["valor"]


def fmt(v: float, unidad: str) -> str:
    if pd.isna(v):
        return "–"
    if unidad.startswith("%") or "pp" in unidad:
        s = f"{v:,.2f}"
    elif abs(v) >= 1000:
        s = f"{v:,.0f}"
    elif abs(v) >= 10:
        s = f"{v:,.2f}"
    else:
        s = f"{v:,.4f}"
    s = s.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{s} %" if unidad.startswith("%") else s


M = meta()
INFO = M.set_index("id")

# ---------------------------------------------------------------- layout
st.title("📈 Portal Económico")
tab_exp, tab_glos, tab_estado = st.tabs(["Explorador", "Glosario", "Estado de los datos"])

# ================================================================ EXPLORADOR
with tab_exp:
    with st.sidebar:
        st.header("Consulta")
        cats = st.multiselect("Categorías", M["categoria"].unique().tolist(),
                              placeholder="Todas las categorías")
        disponibles = M[M["categoria"].isin(cats)] if cats else M
        elegidas = st.multiselect(
            "Series", disponibles["id"].tolist(),
            default=[x for x in ["inflacion_mensual"] if x in disponibles["id"].values],
            format_func=lambda i: INFO.loc[i, "nombre"],
            help="Podés elegir varias para compararlas. Debajo de cada una aparece qué es.",
        )
        transf = st.radio("Transformación", list(TRANSFORMACIONES),
                          help="En tasas y porcentajes, las variaciones se muestran en puntos porcentuales.")
        rango = st.radio("Período", ["1 año", "3 años", "5 años", "10 años", "Todo", "Personalizado"],
                         index=2, horizontal=True)
        hoy = date.today()
        if rango == "Personalizado":
            d1, d2 = st.date_input("Desde / hasta", (hoy - timedelta(days=5 * 365), hoy),
                                   format="DD/MM/YYYY")
        else:
            años = {"1 año": 1, "3 años": 3, "5 años": 5, "10 años": 10, "Todo": 100}[rango]
            d1, d2 = hoy - timedelta(days=int(años * 365.25)), hoy

    if not elegidas:
        st.info("Elegí una o más series en el panel de la izquierda.")
    else:
        # --- Fichas: qué es cada variable + último dato
        cols = st.columns(min(len(elegidas), 3))
        for i, sid in enumerate(elegidas):
            m = INFO.loc[sid]
            r = resumen_serie(serie(sid), m["frecuencia"], m["unidad"])
            with cols[i % len(cols)].container(border=True):
                st.markdown(f"**{m['nombre']}**")
                delta = r["var_interanual"]
                if pd.notna(delta):
                    delta_txt = f"{delta:+.2f}".replace(".", ",") + (" pp" if es_tasa(m["unidad"]) else " %") + " interanual"
                else:
                    delta_txt = None
                st.metric(f"Último dato ({r['fecha']:%d/%m/%Y})", fmt(r["valor"], m["unidad"]),
                          delta_txt, delta_color="off")
                st.caption(f"**¿Qué es?** {m['descripcion']}")
                st.caption(f"Unidad: {m['unidad']} · {FRECUENCIAS[m['frecuencia']]} · "
                           f"Fuente: {FUENTES.get(m['fuente'], m['fuente'])}")

        # --- Datos transformados
        datos = {}
        for sid in elegidas:
            m = INFO.loc[sid]
            s = aplicar(serie(sid), transf, m["frecuencia"], m["unidad"], pd.Timestamp(d1))
            datos[sid] = s[(s.index >= pd.Timestamp(d1)) & (s.index <= pd.Timestamp(d2))]

        # Unidades resultantes, para decidir ejes
        def unidad_final(sid):
            u = INFO.loc[sid, "unidad"]
            if transf == "Nivel":
                return u
            if transf == "Base 100 al inicio del período":
                return "Base 100"
            return "pp" if es_tasa(u) else "%"

        unidades = list(dict.fromkeys(unidad_final(s) for s in elegidas))
        if len(unidades) > 2:
            st.warning("Las series elegidas tienen más de dos unidades distintas. "
                       "Probá la transformación *Base 100* para compararlas en un mismo gráfico.")

        fig = go.Figure()
        for sid in elegidas:
            u = unidad_final(sid)
            eje = "y2" if len(unidades) == 2 and u == unidades[1] else "y"
            modo = "lines+markers" if INFO.loc[sid, "frecuencia"] != "D" and len(datos[sid]) < 80 else "lines"
            fig.add_trace(go.Scatter(x=datos[sid].index, y=datos[sid].values, mode=modo,
                                     name=f"{INFO.loc[sid, 'nombre']} ({u})", yaxis=eje))
        fig.update_layout(
            height=480, hovermode="x unified", margin=dict(l=10, r=10, t=30, b=10),
            legend=dict(orientation="h", y=-0.15), yaxis=dict(title=unidades[0]),
            separators=",.",
        )
        if len(unidades) == 2:
            fig.update_layout(yaxis2=dict(title=unidades[1], overlaying="y", side="right"))
        if transf != "Nivel":
            fig.add_hline(y=100 if "Base 100" in transf else 0, line_dash="dot", line_color="gray")
        st.plotly_chart(fig, width="stretch")

        with st.expander("Ver tabla y descargar"):
            tabla = pd.DataFrame({INFO.loc[s, "nombre"]: datos[s] for s in elegidas})
            tabla.index.name = "fecha"
            st.dataframe(tabla.sort_index(ascending=False), width="stretch")
            st.download_button("Descargar CSV", tabla.to_csv(sep=";", decimal=",").encode("utf-8-sig"),
                               file_name="portal_economico.csv", mime="text/csv")

# ================================================================ GLOSARIO
with tab_glos:
    st.subheader("Glosario de variables")
    q = st.text_input("Buscar", placeholder="Ej.: UVA, reservas, tasa…").strip().lower()
    for cat, grupo in M.groupby("categoria", sort=False):
        filas = grupo[grupo.apply(lambda r: not q or q in r["nombre"].lower()
                                  or q in r["descripcion"].lower(), axis=1)]
        if filas.empty:
            continue
        st.markdown(f"#### {cat}")
        for _, r in filas.iterrows():
            with st.expander(r["nombre"], expanded=bool(q)):
                st.write(r["descripcion"])
                st.caption(f"Unidad: {r['unidad']} · {FRECUENCIAS[r['frecuencia']]} · "
                           f"Fuente: {FUENTES.get(r['fuente'], r['fuente'])} · "
                           f"Datos desde {pd.to_datetime(r['primera_fecha']):%m/%Y} hasta "
                           f"{pd.to_datetime(r['ultima_fecha']):%d/%m/%Y}")

# ================================================================ ESTADO
with tab_estado:
    st.subheader("Estado de los datos")
    ok = (M["estado"] == "ok").sum()
    c1, c2, c3 = st.columns(3)
    c1.metric("Series al día", f"{ok} de {len(M)}")
    ult = pd.to_datetime(M["ultima_corrida"]).max()
    if pd.notna(ult):
        ult_ar = ult.tz_localize("UTC").tz_convert("America/Argentina/Buenos_Aires")
        c2.metric("Última actualización", f"{ult_ar:%d/%m/%Y %H:%M}")
    c3.metric("Con problemas", len(M) - ok)

    iconos = {"ok": "🟢 al día", "atrasada": "🟡 atrasada", "error": "🔴 error", "sin datos": "⚪ sin datos"}
    vista = M[["nombre", "fuente", "frecuencia", "ultima_fecha", "dias_sin_dato",
               "tolerancia_dias", "estado", "mensaje"]].copy()
    vista["estado"] = vista["estado"].map(iconos)
    vista["fuente"] = vista["fuente"].map(lambda f: FUENTES.get(f, f))
    vista["frecuencia"] = vista["frecuencia"].map(FRECUENCIAS)
    st.dataframe(vista.rename(columns={
        "nombre": "Serie", "fuente": "Fuente", "frecuencia": "Frecuencia",
        "ultima_fecha": "Último dato", "dias_sin_dato": "Días sin dato",
        "tolerancia_dias": "Tolerancia (días)", "estado": "Estado", "mensaje": "Detalle"}),
        width="stretch", hide_index=True)
    st.caption("Una serie figura *atrasada* cuando pasaron más días que su tolerancia desde el último "
               "dato. Es normal en series con rezago de publicación (EMAE, PBI, desempleo), por eso "
               "cada una tiene su propia tolerancia en el catálogo.")
