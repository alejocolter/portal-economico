"""Portal Económico — punto de entrada.

Correr localmente:  streamlit run app/streamlit_app.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import data as D  # noqa: E402
from app import paginas as P  # noqa: E402
from app import ui  # noqa: E402

st.set_page_config(page_title="Portal Económico", page_icon="📈", layout="wide",
                   initial_sidebar_state="expanded")
ui.estilos()

# ---------------------------------------------------------------- páginas
paginas: dict = {}
paginas["inicio"] = st.Page(P.pagina_inicio, title="Inicio", url_path="inicio", default=True)
for s in D.secciones():
    paginas[s.slug] = st.Page(P.pagina_seccion(s.slug, paginas), title=s.nombre, url_path=s.slug)
paginas["explorador"] = st.Page(P.pagina_explorador, title="Explorador de series", url_path="explorador")
paginas["glosario"] = st.Page(P.pagina_glosario, title="Glosario", url_path="glosario")
paginas["estado"] = st.Page(P.pagina_estado, title="Estado de los datos", url_path="estado")
paginas["internacional"] = st.Page(P.pagina_internacional, title="Internacional", url_path="internacional")

actual = st.navigation(list(paginas.values()), position="hidden")
slug_actual = next(k for k, v in paginas.items() if v.url_path == actual.url_path)

# ---------------------------------------------------------------- encabezado
est = D.estado()
ok = int((est["estado"] == "ok").sum())
ult = pd.to_datetime(est["ultima_corrida"]).max()
cuando = (ult.tz_localize("UTC").tz_convert("America/Argentina/Buenos_Aires").strftime("%d/%m/%Y %H:%M")
          if pd.notna(ult) else "–")
ui.encabezado("intl" if slug_actual == "internacional" else "ar",
              f"Actualizado {cuando} · {ok} de {len(est)} series al día")

# Buscador (se ubica visualmente dentro del encabezado)
cat = D.catalogo()


def _ir_a_serie():
    sid = st.session_state.get("buscar")
    if sid:
        st.session_state["_ir"] = sid
        st.session_state["buscar"] = None


with st.container(key="buscador"):
    st.selectbox("Buscar una variable", [sid for s in D.secciones() for sid in s.series], index=None,
                 format_func=lambda s: cat.loc[s, "nombre"], key="buscar", on_change=_ir_a_serie,
                 placeholder="Buscar una variable (ej.: UVA, reservas)", label_visibility="collapsed")
if "_ir" in st.session_state:
    sid = st.session_state.pop("_ir")
    sec, sub = D.seccion_de(sid)
    st.switch_page(paginas[sec.slug], query_params={"sub": sub.slug, "serie": sid})

# ---------------------------------------------------------------- menú lateral
with st.sidebar:
    st.html('<div class="pe-rotulo">ARGENTINA</div>')
    with st.container(key="secon_inicio" if slug_actual == "inicio" else "sec_inicio"):
        st.page_link(paginas["inicio"], label="Inicio")
    sub_actual = st.query_params.get("sub", "resumen")
    for s in D.secciones():
        activa = slug_actual == s.slug
        with st.container(key=f"secon_{s.slug}" if activa else f"sec_{s.slug}"):
            st.page_link(paginas[s.slug], label=s.nombre)
        if activa:
            for t in [("resumen", "Resumen")] + [(t.slug, t.nombre) for t in s.subtemas]:
                on = sub_actual == t[0]
                with st.container(key=f"{'subon' if on else 'sub'}_{s.slug}_{t[0]}"):
                    st.page_link(paginas[s.slug], label=t[1], query_params={"sub": t[0]})
    st.divider()
    st.html('<div class="pe-rotulo">HERRAMIENTAS</div>')
    for k in ("explorador", "glosario", "estado"):
        with st.container(key=f"secon_{k}" if slug_actual == k else f"sec_{k}"):
            st.page_link(paginas[k])

actual.run()
