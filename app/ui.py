"""Estilos y componentes visuales del portal (diseño opción A, sobrio institucional)."""
from __future__ import annotations

import html

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

TINTA = "#14213D"
ACENTO = "#1F4E8C"
GRIS = "#5B6576"
BORDE = "#DDE2E8"
PALETA = ["#1F4E8C", "#D07A2B", "#2E8B83", "#7A3B2E", "#6B7A99", "#B0457A"]

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter+Tight:wght@800&family=IBM+Plex+Sans:wght@400;500;600&family=Source+Serif+4:opsz,wght@8..60,500;8..60,600&display=swap');
.stApp{background:#F5F6F8}
.stApp, .stApp p, .stApp li, .stApp label, .stApp td, .stApp th, .stApp input,
.stApp h1, .stApp h2, .stApp h3{font-family:'IBM Plex Sans',system-ui,sans-serif;color:#14213D}
.num{font-variant-numeric:tabular-nums}

/* Encabezado fijo */
#pe-header{position:fixed;top:0;left:0;right:0;height:64px;background:#14213D;z-index:999990;
  display:flex;align-items:center;gap:24px;padding:0 28px;box-sizing:border-box}
#pe-header .logo{font-family:'Inter Tight',sans-serif;font-size:21px;font-weight:800;letter-spacing:-.8px;color:#fff;text-decoration:none;display:flex;align-items:baseline}
#pe-header .logo .pto{display:inline-block;width:7px;height:7px;background:#E8552D;margin-left:3px}
#pe-header nav{display:flex;align-self:stretch}
#pe-header nav a{display:flex;align-items:center;gap:8px;padding:0 16px;color:#B9C3D4;font-size:15px;
  text-decoration:none;border-bottom:3px solid transparent}
#pe-header nav a.on{color:#fff;font-weight:600;border-bottom-color:#8FB3E8}
#pe-header nav a:hover{color:#fff}
#pe-header .badge{font-size:11px;border:1px solid #5A6A88;border-radius:10px;padding:1px 8px}
#pe-header .estado{margin-left:auto;margin-right:350px;font-size:12px;color:#B9C3D4;text-align:right;line-height:1.3}
@media (max-width: 900px){#pe-header .estado{display:none}}
header[data-testid="stHeader"]{top:64px;background:transparent;height:2.5rem}
section[data-testid="stSidebar"]{top:64px !important;height:calc(100vh - 64px) !important;background:#fff;border-right:1px solid #DDE2E8}
.stMainBlockContainer, .block-container{padding-top:96px !important;max-width:1240px}

/* Buscador ubicado en el encabezado */
.st-key-buscador{position:fixed !important;top:13px;right:24px;width:320px !important;z-index:999995}
.st-key-buscador [data-baseweb="select"] > div{background:#22315A;border:0;min-height:38px}
.st-key-buscador [data-baseweb="select"] *{color:#fff !important}
@media (max-width: 1100px){.st-key-buscador{width:240px !important}#pe-header .estado{margin-right:270px}}

/* Menú lateral */
.pe-rotulo{font-size:11px;font-weight:600;letter-spacing:1.2px;color:#5B6576;margin:8px 0 4px 12px}
section[data-testid="stSidebar"] [data-testid="stPageLink"] a{padding:6px 12px;border-radius:6px;margin:0}
section[data-testid="stSidebar"] [data-testid="stPageLink"] a p{font-size:14px;color:#2B3445}
section[data-testid="stSidebar"] [data-testid="stPageLink"] a:hover{background:#EEF2F7}
section[data-testid="stSidebar"] [class*="st-key-secon_"] a{background:#E8EEF7}
section[data-testid="stSidebar"] [class*="st-key-secon_"] a p{font-weight:600;color:#14213D}
section[data-testid="stSidebar"] [class*="st-key-sub"] a{padding:4px 12px 4px 28px;background:transparent !important}
section[data-testid="stSidebar"] [class*="st-key-sub"] a:hover{background:#EEF2F7 !important}
section[data-testid="stSidebar"] [class*="st-key-sub"] a p{font-size:13px;color:#5B6576;font-weight:400}
.st-key-otros a{background:transparent !important;padding:4px 0 !important}
.st-key-otros a p{color:#1F4E8C !important;font-weight:400 !important;font-size:14px}
.st-key-otros a:hover p{text-decoration:underline}
section[data-testid="stSidebar"] [class*="st-key-subon_"] a{background:transparent}
section[data-testid="stSidebar"] [class*="st-key-subon_"] a p{font-weight:600;color:#14213D}
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"]{gap:2px}
section[data-testid="stSidebar"] hr{margin:14px 12px}

/* Tipografía de páginas */
.pe-miga{font-size:13px;color:#5B6576}
.pe-miga a{color:#1F4E8C;text-decoration:none}
.pe-h1{font-family:'Source Serif 4',Georgia,serif !important;font-weight:600;font-size:34px;margin:6px 0 4px;line-height:1.2}
.pe-intro{color:#5B6576;font-size:15px;max-width:760px;margin:0 0 8px}
.pe-h2{font-size:13px;font-weight:600;letter-spacing:1.2px;color:#5B6576;margin:8px 0 10px}

/* Tarjetas */
.pe-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:16px;margin-bottom:12px}
.pe-card{background:#fff;border:1px solid #DDE2E8;border-radius:8px;padding:16px 18px;display:flex;flex-direction:column;gap:6px;color:#14213D !important;text-decoration:none !important}
a.pe-card:hover{border-color:#9DB3D3;box-shadow:0 1px 4px rgba(20,33,61,.08)}
.pe-card .lab{font-size:13px;color:#5B6576;display:flex;justify-content:space-between;gap:8px}
.pe-card .val{font-size:27px;font-weight:600;letter-spacing:-.3px}
.pe-card .val small{font-size:14px;font-weight:500;color:#5B6576}
.pe-card .pie{display:flex;justify-content:space-between;align-items:flex-end;gap:8px;font-size:13px;color:#2B3445}
.pe-tema .tit{font-family:'Source Serif 4',Georgia,serif;font-size:19px;font-weight:600}
.pe-tema .subs{font-size:13px;color:#5B6576;line-height:1.5}
.pe-tema .mas{font-size:13px;color:#1F4E8C;font-weight:500}

/* Paneles y tablas */
.pe-panel{background:#fff;border:1px solid #DDE2E8;border-radius:8px;padding:16px 20px;margin-bottom:16px}
.pe-que{background:#EEF3FA;border:1px solid #D3DEEE;border-radius:8px;padding:14px 18px;margin-bottom:12px}
.pe-que h3{font-family:'Source Serif 4',Georgia,serif !important;font-size:17px;font-weight:600;margin:0 0 6px;padding:0}
.pe-que p{font-size:14px;line-height:1.6;color:#2B3445;margin:0}
.pe-que .meta{font-size:12px;color:#5B6576;margin-top:8px}
.pe-tabla-wrap{background:#fff;border:1px solid #DDE2E8;border-radius:8px;overflow-x:auto;margin-bottom:16px}
table.pe-t{width:100%;border-collapse:separate;border-spacing:0;font-size:14px}
table.pe-t th, table.pe-t td{padding:11px 16px;border-bottom:1px solid #EEF0F3;text-align:left}
table.pe-t thead th{font-size:12px;font-weight:600;color:#5B6576;background:#F8F9FB;border-bottom:1px solid #DDE2E8}
table.pe-t tbody tr:last-child td, table.pe-t tbody tr:last-child th{border-bottom:0}
table.pe-t .r{text-align:right}
table.pe-t .det{font-size:12px;color:#5B6576;font-weight:400}
table.pe-t th[scope=row]{font-weight:500}
table.pe-t th[title]{cursor:help}
.pe-fila{display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid #EEF0F3;font-size:14px}
.pe-fila:last-child{border-bottom:0}

/* Celular */
@media (max-width: 640px){
  #pe-header{padding:0 12px;gap:6px}
  #pe-header .logo{font-size:17px;line-height:1.1}
  #pe-header nav a{padding:0 8px;font-size:14px}
  #pe-header .badge{display:none}
  .st-key-buscador{position:static !important;width:100% !important;margin-bottom:4px}
  .st-key-buscador [data-baseweb="select"] > div{background:#fff;border:1px solid #DDE2E8}
  .st-key-buscador [data-baseweb="select"] *{color:#14213D !important}
  .stMainBlockContainer, .block-container{padding-top:112px !important;padding-left:16px !important;padding-right:16px !important}
  .pe-h1{font-size:27px}
  .pe-grid{grid-template-columns:1fr 1fr;gap:10px}
  .pe-card{padding:12px}
  .pe-card .val{font-size:21px}
  .pe-card .pie svg{display:none}
}
@media (max-width: 380px){.pe-grid{grid-template-columns:1fr}}

/* Fuente debajo de cada serie */
.pe-fuente{font-size:12px;color:#5B6576;margin-top:6px;line-height:1.4;font-weight:400}
.pe-fuente b{color:#2B3445;font-weight:600}
.pe-fuente.grande{font-size:13px;margin:-4px 0 8px;padding-top:8px;border-top:1px solid #EEF0F3}
.pe-card .pe-fuente{margin-top:2px;padding-top:8px;border-top:1px solid #EEF0F3}

/* Controles */
div[data-testid="stSegmentedControl"] button, div[data-testid="stPills"] button{font-family:'IBM Plex Sans',sans-serif}
</style>
"""


def estilos():
    st.html(CSS)


def encabezado(region: str, estado_txt: str):
    ar = "on" if region == "ar" else ""
    intl = "on" if region == "intl" else ""
    st.html(f"""
<div id="pe-header">
  <a class="logo" href="/" target="_self">colter económico<span class="pto"></span></a>
  <nav aria-label="Región">
    <a class="{ar}" href="/" target="_self">Argentina</a>
    <a class="{intl}" href="/internacional" target="_self">Internacional <span class="badge">Próximamente</span></a>
  </nav>
  <div class="estado">{html.escape(estado_txt)}</div>
</div>""")


# ---------------------------------------------------------------- formato
def num(v: float, dec: int | None = None) -> str:
    if v is None or pd.isna(v):
        return "–"
    if dec is None:
        dec = 0 if abs(v) >= 1000 else (2 if abs(v) >= 1 else 4)
    s = f"{v:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def valor_fmt(v: float, unidad: str) -> tuple[str, str]:
    """Devuelve (número, sufijo de unidad) para mostrar."""
    u = unidad.lower()
    if u.startswith("%"):
        return num(v, 2), unidad
    if "proporción" in u:
        return num(v * 100, 1), "%"
    if "millones de ars" in u and abs(v) >= 1e6:
        return num(v / 1e6, 1), "billones de $"
    if "millones de usd" in u:
        return num(v, 0), "US$ M"
    if "ars por usd" in u:
        return num(v, 2), "$/US$"
    if u == "ars":
        return num(v, 2), "$"
    if "puntos básicos" in u:
        return num(v, 0), "pb"
    return num(v), ""


def var_fmt(v: float, unidad: str) -> str:
    """Variación formateada: % para niveles, pp para tasas, pb para riesgo país."""
    if v is None or pd.isna(v):
        return "–"
    u = unidad.lower()
    if "puntos básicos" in u:
        txt, suf = num(abs(v), 0), "pb"
    elif "proporción" in u:
        txt, suf = num(abs(v) * 100, 1), "pp"
    else:
        txt = num(abs(v), 1 if abs(v) >= 0.1 or v == 0 else 2)
        suf = "pp" if (u.startswith("%")) else "%"
    signo = "+" if v > 0 else ("−" if v < 0 else "")
    return f"{signo}{txt} {suf}"


def fecha_fmt(f, frecuencia: str) -> str:
    if f is None or pd.isna(f):
        return "–"
    f = pd.Timestamp(f)
    meses = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
    if frecuencia == "M":
        return f"{meses[f.month - 1]} {f.year}"
    if frecuencia == "T":
        return f"{['I', 'II', 'III', 'IV'][(f.month - 1) // 3]} trim {f.year}"
    return f"{f:%d/%m/%Y}"


# ---------------------------------------------------------------- piezas HTML
def sparkline(s: pd.Series, frecuencia: str, color: str = ACENTO, w: int = 120, h: int = 32) -> str:
    s = s.dropna()
    if frecuencia == "D":
        s = s[s.index >= s.index.max() - pd.Timedelta(days=120)]
    else:
        s = s.tail(13 if frecuencia == "M" else 8)
    if len(s) < 2:
        return ""
    lo, hi = s.min(), s.max()
    rango = (hi - lo) or 1
    n = len(s)
    pts = " ".join(f"{i * w / (n - 1):.1f},{h - 2 - (v - lo) / rango * (h - 4):.1f}" for i, v in enumerate(s.values))
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" aria-hidden="true">'
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.6"></polyline></svg>')


def tarjeta_kpi(href: str, label: str, fecha: str, valor: str, unidad: str, pie: str, spark: str, ayuda: str,
                fuente: str = "") -> str:
    return (f'<a class="pe-card" href="{href}" target="_self" title="{html.escape(ayuda)}">'
            f'<div class="lab"><span>{html.escape(label)}</span><span>{html.escape(fecha)}</span></div>'
            f'<div class="val num">{valor} <small>{html.escape(unidad)}</small></div>'
            f'<div class="pie"><span class="num">{html.escape(pie)}</span>{spark}</div>'
            f'{linea_fuente(fuente)}</a>')


def linea_fuente(fuente: str, grande: bool = False) -> str:
    if not fuente:
        return ""
    clase = "pe-fuente grande" if grande else "pe-fuente"
    return f'<div class="{clase}"><b>Fuente:</b> {html.escape(fuente)}</div>'


def tabla(encabezados: list[tuple[str, str, bool]], filas: list[list[str]]) -> str:
    """encabezados: (texto, ancho %, alineado a la derecha). filas: celdas ya en HTML;
    la primera celda de cada fila es el nombre (th scope=row)."""
    th = "".join(f'<th scope="col" class="{"r" if der else ""}" style="width:{w}">{t}</th>'
                 for t, w, der in encabezados)
    cuerpo = ""
    for f in filas:
        celdas = f[0] + "".join(
            f'<td class="num {"r" if encabezados[i + 1][2] else ""}">{c}</td>' for i, c in enumerate(f[1:]))
        cuerpo += f"<tr>{celdas}</tr>"
    return f'<div class="pe-tabla-wrap"><table class="pe-t"><thead><tr>{th}</tr></thead><tbody>{cuerpo}</tbody></table></div>'


def ficha_que_es(nombre: str, descripcion: str, meta: str, fuente: str = "", detalle: str = "") -> str:
    extra = f'<div class="meta">{html.escape(detalle)}</div>' if detalle else ""
    return (f'<div class="pe-que"><div class="pe-h2" style="margin:0 0 4px">¿QUÉ ES?</div>'
            f'<h3>{html.escape(nombre)}</h3>'
            f'<p>{html.escape(descripcion)}</p><div class="meta">{html.escape(meta)}</div>'
            f'{linea_fuente(fuente)}{extra}</div>')


# ---------------------------------------------------------------- gráficos
def grafico(series: dict[str, pd.Series], unidades: dict[str, str], altura: int = 420) -> go.Figure:
    """series: nombre -> datos; unidades: nombre -> unidad (define ejes)."""
    unid = list(dict.fromkeys(unidades.values()))
    fig = go.Figure()
    for i, (nombre, s) in enumerate(series.items()):
        eje = "y2" if len(unid) == 2 and unidades[nombre] == unid[1] else "y"
        fig.add_trace(go.Scatter(x=s.index, y=s.values, mode="lines", name=nombre, yaxis=eje,
                                 line=dict(color=PALETA[i % len(PALETA)], width=2.2),
                                 hovertemplate="%{y:,.2f}"))
    fig.update_layout(
        height=altura, margin=dict(l=8, r=8, t=8, b=8), hovermode="x unified",
        paper_bgcolor="white", plot_bgcolor="white", separators=",.",
        font=dict(family="IBM Plex Sans, sans-serif", color=TINTA, size=12),
        legend=dict(orientation="h", y=1.08, x=0, font=dict(size=13)),
        xaxis=dict(showgrid=False, linecolor=BORDE, ticks="outside", tickcolor=BORDE,
                   tickformat="%m/%Y", hoverformat="%d/%m/%Y"),
        yaxis=dict(title=dict(text=unid[0] if unid else "", font=dict(color=GRIS, size=12)),
                   gridcolor="#EEF0F3", zeroline=False),
    )
    if len(unid) == 2:
        fig.update_layout(yaxis2=dict(title=dict(text=unid[1], font=dict(color=GRIS, size=12)),
                                      overlaying="y", side="right", showgrid=False))
    return fig
