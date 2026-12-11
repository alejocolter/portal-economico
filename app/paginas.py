"""Páginas del portal: inicio, secciones, explorador, glosario, estado e internacional."""
from __future__ import annotations

import html
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from app import data as D
from app import ui
from app.transform import TRANSFORMACIONES, _hace_un_año, aplicar, es_tasa

PERIODOS = {"1M": 31, "3M": 92, "1A": 366, "5A": 1827, "10A": 3653, "Todo": 40000}
TRANSF_CORTAS = {"Nivel": "Nivel", "Interanual": "Variación interanual",
                 "Vs. anterior": "Variación vs. período anterior", "Base 100": "Base 100 al inicio del período"}


# ---------------------------------------------------------------- información de una serie
def info(serie_id: str) -> dict:
    """Metadatos + datos de una serie del catálogo o derivada (brechas)."""
    if serie_id in D.BRECHAS:
        nombre, a, b, desc = D.BRECHAS[serie_id]
        return {"id": serie_id, "nombre": nombre, "unidad": "%", "frecuencia": "D",
                "fuente": "Cálculo propio: BCRA y promedio de El Cronista y Ámbito Financiero", "descripcion": desc,
                "datos": D.brecha(a, b)}
    m = D.catalogo().loc[serie_id]
    datos, unidad = D.serie(serie_id), m["unidad"]
    if unidad.lower().startswith("proporción"):  # ej. desocupación: 0,079 -> 7,9 %
        datos, unidad = datos * 100, "% de la PEA"
    return {"id": serie_id, "nombre": m["nombre"], "unidad": unidad, "frecuencia": m["frecuencia"],
            "fuente": m["fuente_nombre"], "descripcion": m["descripcion"], "medios": m["fuente"] in ("medios", "byma"), "tipo_fuente": m["fuente"],
            "datos": datos}


def resumen(i: dict) -> dict:
    s = i["datos"].dropna()
    if s.empty:
        return {"valor": float("nan"), "fecha": None, "var_ant": float("nan"), "var_ia": float("nan")}
    tasa = es_tasa(i["unidad"])
    ult, prev = s.iloc[-1], (s.iloc[-2] if len(s) > 1 else float("nan"))
    hace_un_año = _hace_un_año(s, i["frecuencia"]).iloc[-1]

    def var(a, b):
        if pd.isna(b) or (b == 0 and not tasa):
            return float("nan")
        return a - b if tasa else (a / b - 1) * 100

    return {"valor": ult, "fecha": s.index[-1], "var_ant": var(ult, prev), "var_ia": var(ult, hace_un_año)}


def meta_txt(i: dict) -> str:
    return f"{i['unidad']} · {D.FRECUENCIAS[i['frecuencia']]}"


def detalle_medios(i: dict) -> str:
    """Última cotización de cada medio, para las series promediadas."""
    if not i.get("medios"):
        return ""
    partes = []
    comp = D.componentes(i["id"])
    if i.get("tipo_fuente") == "byma":
        b, a = comp.get("BYMA"), comp.get("Ámbito Financiero")
        if b is not None and not b.empty:
            partes.append(f"BYMA desde {b.index[0]:%m/%Y}")
        if a is not None and not a.empty:
            partes.append(f"Ámbito Financiero de {a.index[0]:%m/%Y} a {a.index[-1]:%m/%Y}")
        return "Datos: " + " · ".join(partes) if partes else ""
    for nombre, s in comp.items():
        s = s.dropna()
        if not s.empty:
            partes.append(f"{nombre}: {ui.num(s.iloc[-1], 2)} ({s.index[-1]:%d/%m})")
    return " · ".join(partes)


# ---------------------------------------------------------------- piezas comunes
def tabla_series(ids: list[str]) -> str:
    filas = []
    for sid in ids:
        i = info(sid)
        r = resumen(i)
        v, u = ui.valor_fmt(r["valor"], i["unidad"])
        tasa = es_tasa(i["unidad"])
        nombre = (f'<th scope="row" title="{html.escape(i["descripcion"])}">{html.escape(i["nombre"])}'
                  f'<div class="det">{html.escape(i["unidad"])} · {D.FRECUENCIAS[i["frecuencia"]]}</div>'
                  f'{ui.linea_fuente(i["fuente"])}</th>')
        filas.append([nombre, f"<b>{v}</b> <span class='det'>{html.escape(u)}</span>",
                      ui.var_fmt(r["var_ant"], i["unidad"]), ui.var_fmt(r["var_ia"], i["unidad"]),
                      f"<span class='det'>{ui.fecha_fmt(r['fecha'], i['frecuencia'])}</span>"])
    return ui.tabla([("Indicador", "36%", False), ("Último dato", "20%", True), ("Var. vs. anterior", "15%", True),
                     ("Var. interanual", "15%", True), ("Fecha", "14%", True)], filas)


def panel_grafico(ids: list[str], key: str, preseleccion: list[str] | None = None):
    """Selector de series + período + transformación + gráfico."""
    infos = {sid: info(sid) for sid in ids}
    if preseleccion:
        defecto = [s for s in preseleccion if s in ids]
    else:
        u0 = infos[ids[0]]["unidad"]
        defecto = [s for s in ids if infos[s]["unidad"] == u0][:3]
    st.html('<div class="pe-h2">EVOLUCIÓN</div>')
    elegidas = st.pills("Series a graficar", ids, selection_mode="multi", default=defecto,
                        format_func=lambda s: infos[s]["nombre"], key=f"pills_{key}",
                        label_visibility="collapsed") or []
    todas_diarias = all(infos[s]["frecuencia"] == "D" for s in (elegidas or ids))
    with st.container():
        periodo = st.segmented_control("Período", list(PERIODOS), default="1A" if todas_diarias else "5A",
                                       key=f"per_{key}", required=True)
        transf = st.segmented_control("Ver como", list(TRANSF_CORTAS), default="Nivel",
                                      key=f"tr_{key}", required=True)
    if not elegidas:
        st.info("Elegí al menos una serie para graficar.")
        return []
    desde = pd.Timestamp(date.today() - timedelta(days=PERIODOS[periodo]))
    nombre_t = TRANSF_CORTAS[transf]
    series, unidades = {}, {}
    for sid in elegidas:
        i = infos[sid]
        s = aplicar(i["datos"], nombre_t, i["frecuencia"], i["unidad"], desde)
        series[i["nombre"]] = s[s.index >= desde]
        if transf == "Nivel":
            unidades[i["nombre"]] = i["unidad"]
        elif transf == "Base 100":
            unidades[i["nombre"]] = "Base 100"
        else:
            unidades[i["nombre"]] = "pp" if es_tasa(i["unidad"]) else "%"
    if len(set(unidades.values())) > 2:
        st.warning("Hay más de dos unidades distintas. Probá *Base 100* para compararlas en un mismo gráfico.")
    st.plotly_chart(ui.grafico(series, unidades), width="stretch", config={"displayModeBar": False})
    fuentes = list(dict.fromkeys(infos[s]["fuente"] for s in elegidas))
    st.html(ui.linea_fuente(" · ".join(fuentes), grande=True))
    return elegidas


def fichas(ids: list[str]):
    for sid in ids:
        i = info(sid)
        st.html(ui.ficha_que_es(i["nombre"], i["descripcion"], meta_txt(i), i["fuente"], detalle_medios(i)))


# ---------------------------------------------------------------- INICIO
KPIS = [
    ("tc_mayorista", "Dólar mayorista", "ia"),
    ("dolar_mep", "Dólar MEP", "brecha:brecha_mep:Brecha con mayorista"),
    ("inflacion_mensual", "Inflación mensual", "otra:inflacion_interanual:Interanual"),
    ("riesgo_pais", "Riesgo país", "ia"),
    ("reservas", "Reservas brutas", "ia"),
    ("tamar", "TAMAR bancos privados", "ia"),
    ("uva", "UVA", "ia"),
    ("rem_inflacion_12m", "Expectativa de inflación 12 m", "texto:Encuesta REM del BCRA"),
]


def pagina_inicio():
    st.html('<div class="pe-miga">Argentina › Inicio</div>'
            '<h1 class="pe-h1">Panorama de la economía argentina</h1>'
            '<p class="pe-intro">Los indicadores clave del día. Tocá cualquiera para ir a su sección; '
            'pasá el mouse para ver qué mide.</p>')

    tarjetas = []
    for sid, label, modo in KPIS:
        i = info(sid)
        r = resumen(i)
        v, u = ui.valor_fmt(r["valor"], i["unidad"])
        if modo == "ia":
            pie = f"{ui.var_fmt(r['var_ia'], i['unidad'])} interanual"
        elif modo.startswith("brecha:"):
            _, bid, txt = modo.split(":")
            pie = f"{txt}: {ui.num(resumen(info(bid))['valor'], 1)} %"
        elif modo.startswith("otra:"):
            _, oid, txt = modo.split(":")
            pie = f"{txt}: {ui.num(resumen(info(oid))['valor'], 1)} %"
        else:
            pie = modo.split(":", 1)[1]
        sec, sub = D.seccion_de(sid)
        fecha = ui.fecha_fmt(r["fecha"], i["frecuencia"])
        tarjetas.append(ui.tarjeta_kpi(f"/{sec.slug}?sub={sub.slug}", label, fecha, v, u, pie,
                                       ui.sparkline(i["datos"], i["frecuencia"]), i["descripcion"], i["fuente"]))
    # st.markdown (y no st.html) para que se conserven los mini gráficos SVG
    st.markdown('<div class="pe-h2">LO CLAVE HOY</div><div class="pe-grid">' + "".join(tarjetas) + "</div>",
                unsafe_allow_html=True)

    temas = []
    for s in D.secciones():
        subs = " · ".join(t.nombre for t in s.subtemas)
        temas.append(f'<a class="pe-card pe-tema" href="/{s.slug}" target="_self"><div class="tit">{html.escape(s.nombre)}</div>'
                     f'<div class="subs">{html.escape(subs)}</div>'
                     f'<div class="mas">{len(s.series)} series →</div></a>')
    st.html('<div class="pe-h2" style="margin-top:20px">EXPLORAR POR TEMA</div><div class="pe-grid">' + "".join(temas) + "</div>")

    cat = D.catalogo()
    periodicas = [sid for sid in cat.index if cat.loc[sid, "frecuencia"] in ("M", "T")]
    rs = sorted(((sid, resumen(info(sid))) for sid in periodicas), key=lambda x: x[1]["fecha"], reverse=True)[:8]
    filas = ""
    for sid, r in rs:
        i = info(sid)
        v, u = ui.valor_fmt(r["valor"], i["unidad"])
        filas += (f'<div class="pe-fila"><span>{html.escape(i["nombre"])} · {ui.fecha_fmt(r["fecha"], i["frecuencia"])}</span>'
                  f'<b class="num">{v} {html.escape(u)}</b></div>')
    st.html('<div class="pe-panel" style="margin-top:20px"><div class="pe-h2">ÚLTIMOS DATOS MENSUALES Y TRIMESTRALES</div>'
            f'<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));column-gap:32px">{filas}</div></div>')


# ---------------------------------------------------------------- SECCIÓN
def pagina_seccion(slug: str, paginas: dict):
    def run():
        sec = next(s for s in D.secciones() if s.slug == slug)
        opciones = ["resumen"] + [t.slug for t in sec.subtemas]
        nombres = {"resumen": "Resumen", **{t.slug: t.nombre for t in sec.subtemas}}
        clave = f"tab_{slug}"
        qp = st.query_params.get("sub", "resumen")
        qp = qp if qp in opciones else "resumen"
        if st.session_state.get(f"_qp_{slug}") != qp:
            st.session_state[clave] = qp
            st.session_state[f"_qp_{slug}"] = qp

        def al_cambiar():
            v = st.session_state[clave] or "resumen"
            st.query_params["sub"] = v
            st.session_state[f"_qp_{slug}"] = v

        actual = st.session_state.get(clave, "resumen") or "resumen"
        miga = f'<a href="/" target="_self">Argentina</a> › {html.escape(sec.nombre)} › {html.escape(nombres[actual])}'
        st.html(f'<div class="pe-miga">{miga}</div><h1 class="pe-h1">{html.escape(sec.nombre)}</h1>'
                f'<p class="pe-intro">{html.escape(sec.intro)}</p>')
        st.segmented_control("Subtema", opciones, format_func=lambda o: nombres[o], key=clave,
                             required=True, on_change=al_cambiar, label_visibility="collapsed")

        if actual == "resumen":
            ids = sec.series
        elif slug == "tipo-de-cambio" and actual == "brechas":
            ids = list(D.BRECHAS)
        else:
            ids = sec.subtema(actual).series
        destacada = st.query_params.get("serie")
        pre = [destacada] if destacada in ids else None

        col1, col2 = st.columns([2.35, 1], gap="large")
        with col1:
            st.html('<div class="pe-h2" style="margin-top:8px">INDICADORES</div>' + tabla_series(ids))
            with st.container(border=True):
                elegidas = panel_grafico(ids, key=f"{slug}_{actual}", preseleccion=pre)
                st.page_link(paginas["explorador"], label="Abrir en el explorador →",
                             query_params={"series": ",".join(elegidas)} if elegidas else None)
        with col2:
            if slug == "tipo-de-cambio" and actual != "brechas":
                filas = "".join(
                    f'<div class="pe-fila"><span>{html.escape(n.replace("Brecha ", ""))}</span>'
                    f'<b class="num">{ui.num(resumen(info(b))["valor"], 1)} %</b></div>'
                    for b, (n, *_r) in D.BRECHAS.items())
                st.html(f'<div class="pe-panel"><div class="pe-h2">BRECHAS CAMBIARIAS</div>{filas}</div>')
            fichas(elegidas or ids[:2])
            otros = [t for t in sec.subtemas if t.slug != actual]
            if otros:
                with st.container(key="otros"):
                    st.html('<div class="pe-h2" style="margin-top:8px">OTROS SUBTEMAS</div>')
                    for t in otros:
                        st.page_link(paginas[slug], label=f"{t.nombre} →", query_params={"sub": t.slug})
    return run


# ---------------------------------------------------------------- EXPLORADOR
def pagina_explorador():
    st.html('<div class="pe-miga">Herramientas › Explorador</div><h1 class="pe-h1">Explorador de series</h1>'
            '<p class="pe-intro">Combiná cualquier serie del portal, elegí el período y la transformación, '
            'y descargá los datos.</p>')
    cat = D.catalogo()
    pedido = [s for s in st.query_params.get("series", "").split(",") if s in cat.index]
    orden = [sid for s in D.secciones() for sid in s.series]
    elegidas = st.multiselect("Series", orden, default=pedido or ["inflacion_mensual"],
                              format_func=lambda s: f"{cat.loc[s, 'nombre']}  ·  {cat.loc[s, 'categoria']}",
                              placeholder="Elegí una o más series")
    if not elegidas:
        st.info("Elegí al menos una serie.")
        return
    with st.container(border=True):
        panel_grafico(elegidas, key="explorador", preseleccion=elegidas)
    datos = pd.DataFrame({cat.loc[s, "nombre"]: D.serie(s) for s in elegidas})
    datos.index.name = "fecha"
    with st.expander("Ver tabla y descargar"):
        st.dataframe(datos.sort_index(ascending=False), width="stretch")
        st.download_button("Descargar CSV", datos.to_csv(sep=";", decimal=",").encode("utf-8-sig"),
                           file_name="portal_economico.csv", mime="text/csv")
    st.html('<div class="pe-h2" style="margin-top:16px">QUÉ MIDE CADA SERIE</div>')
    cols = st.columns(min(len(elegidas), 3))
    for k, sid in enumerate(elegidas):
        with cols[k % len(cols)]:
            fichas([sid])


# ---------------------------------------------------------------- GLOSARIO
def pagina_glosario():
    st.html('<div class="pe-miga">Herramientas › Glosario</div><h1 class="pe-h1">Glosario</h1>'
            '<p class="pe-intro">Qué mide cada variable del portal, organizado por tema.</p>')
    q = st.text_input("Buscar", placeholder="Ej.: UVA, reservas, tasa…", label_visibility="collapsed").strip().lower()
    cat = D.catalogo()
    est = D.estado()
    for sec in D.secciones():
        bloques = []
        for t in sec.subtemas:
            ids = [s for s in t.series if not q or q in cat.loc[s, "nombre"].lower() or q in cat.loc[s, "descripcion"].lower()]
            if ids:
                bloques.append((t, ids))
        if not bloques:
            continue
        st.html(f'<h2 class="pe-h1" style="font-size:24px;margin-top:20px">{html.escape(sec.nombre)}</h2>')
        for t, ids in bloques:
            st.html(f'<div class="pe-h2">{html.escape(t.nombre.upper())}</div>')
            for sid in ids:
                m = cat.loc[sid]
                with st.expander(m["nombre"], expanded=bool(q)):
                    st.write(m["descripcion"])
                    e = est.loc[sid] if sid in est.index else None
                    rango = (f" · Datos desde {pd.Timestamp(e['primera_fecha']):%m/%Y} hasta "
                             f"{pd.Timestamp(e['ultima_fecha']):%d/%m/%Y}") if e is not None and pd.notna(e["ultima_fecha"]) else ""
                    st.caption(f"{m['unidad']} · {D.FRECUENCIAS[m['frecuencia']]} · "
                               f"Fuente: {m['fuente_nombre']}{rango}")


# ---------------------------------------------------------------- ESTADO
def pagina_estado():
    st.html('<div class="pe-miga">Herramientas › Estado de los datos</div><h1 class="pe-h1">Estado de los datos</h1>'
            '<p class="pe-intro">Cuándo se actualizó cada serie y si alguna fuente tiene problemas.</p>')
    est = D.estado()
    cat = D.catalogo()
    ok = (est["estado"] == "ok").sum()
    c1, c2, c3 = st.columns(3)
    c1.metric("Series al día", f"{ok} de {len(est)}")
    ult = pd.to_datetime(est["ultima_corrida"]).max()
    if pd.notna(ult):
        c2.metric("Última actualización",
                  f"{ult.tz_localize('UTC').tz_convert('America/Argentina/Buenos_Aires'):%d/%m/%Y %H:%M}")
    c3.metric("Con problemas", len(est) - ok)
    iconos = {"ok": "🟢 al día", "atrasada": "🟡 atrasada", "error": "🔴 error", "sin datos": "⚪ sin datos"}
    vista = est[["nombre", "categoria", "fuente", "ultima_fecha", "dias_sin_dato", "tolerancia_dias", "estado", "mensaje"]].copy()
    vista["estado"] = vista["estado"].map(iconos)
    vista["fuente"] = vista.index.map(lambda sid: cat.loc[sid, "fuente_nombre"] if sid in cat.index else "")
    st.dataframe(vista.rename(columns={
        "nombre": "Serie", "categoria": "Sección", "fuente": "Fuente", "ultima_fecha": "Último dato",
        "dias_sin_dato": "Días sin dato", "tolerancia_dias": "Tolerancia (días)", "estado": "Estado",
        "mensaje": "Detalle"}), width="stretch", hide_index=True)
    st.caption("Una serie figura atrasada cuando pasaron más días que su tolerancia desde el último dato. "
               "Es normal en series con rezago de publicación (EMAE, PBI, desempleo).")


# ---------------------------------------------------------------- INTERNACIONAL
def pagina_internacional():
    st.html('<div class="pe-miga">Internacional</div><h1 class="pe-h1">Economía internacional</h1>'
            '<p class="pe-intro">Esta sección está en preparación. Va a reunir tasas de los principales bancos '
            'centrales, bonos del Tesoro de EE.UU., dólar global, commodities e índices bursátiles.</p>'
            '<div class="pe-panel">Mientras tanto, podés explorar toda la información de Argentina desde el menú.</div>')
