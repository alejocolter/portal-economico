"""Genera el sitio estático del Portal Económico a partir de la base DuckDB.

    python -m web.build                  # usa data/portal.duckdb y escribe en site/

Produce:
  site/index.html        la página de inicio (web/plantilla.html + datos de resumen embebidos)
  site/serie.html        la página de cada serie (serie.html?id=...), con gráfico y tabla histórica
  site/estilos.css, site/comun.js  estilos y funciones compartidas
  site/data/<serie>.json la historia de cada serie, que la página carga cuando la grafica
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import duckdb
import pandas as pd
import yaml

from etl.bonos import pagos_todos, rendimiento
from etl.common import DB_PATH, ROOT, cargar_catalogo
from etl.instantaneas import ultima as ultima_instantanea

AR = timezone(timedelta(hours=-3))
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

# Serie(s) protagonistas del gráfico de cada tema, y tipo de gráfico
GRAFICOS = {
    "tipo-de-cambio": (["tc_mayorista", "dolar_mep"], "linea"),
    "precios": (["inflacion_mensual"], "barras"),
    "tasas": (["tamar", "badlar", "tasa_plazo_fijo_30d"], "linea"),
    "sector-externo": (["reservas"], "linea"),
    "actividad-y-empleo": (["emae_desest"], "linea"),
    "dinero-y-credito": (["prestamos_privados", "depositos_totales"], "linea"),
    "fiscal": (["recaudacion"], "barras"),
    "indices-de-ajuste": (["uva"], "linea"),
    "expectativas": (["rem_inflacion_12m", "rem_nucleo_12m"], "linea"),
}
ORDEN = ["tipo-de-cambio", "precios", "expectativas", "tasas", "sector-externo", "actividad-y-empleo",
         "dinero-y-credito", "fiscal", "indices-de-ajuste"]
DERIVADAS: list = []
URL_SITIO = "https://alejocolter.github.io/portal-economico/"
BRECHAS = {
    "brecha_mep": ("Brecha MEP vs. mayorista", "dolar_mep", "tc_mayorista",
                   "Diferencia porcentual entre el dólar MEP y el mayorista oficial: cuánto más caro es "
                   "dolarizarse vía bonos que al tipo de cambio oficial."),
    "brecha_ccl": ("Brecha CCL vs. mayorista", "dolar_ccl", "tc_mayorista",
                   "Diferencia porcentual entre el contado con liquidación y el mayorista. Es la brecha "
                   "relevante para quienes giran fondos al exterior."),
    "brecha_blue": ("Brecha blue vs. minorista", "dolar_blue", "tc_minorista",
                    "Diferencia porcentual entre el dólar informal y el oficial minorista de los bancos."),
}


# ---------------------------------------------------------------- utilidades
def es_tasa(unidad: str) -> bool:
    u = unidad.lower()
    return u.startswith("%") or "puntos básicos" in u


def hace_un_año(s: pd.Series, frec: str) -> float:
    if frec == "M":
        return s.iloc[-13] if len(s) > 12 else math.nan
    if frec == "T":
        return s.iloc[-5] if len(s) > 4 else math.nan
    objetivo = s.index[-1] - pd.Timedelta(days=365)
    previos = s[(s.index <= objetivo) & (s.index >= objetivo - pd.Timedelta(days=10))]
    return previos.iloc[-1] if len(previos) else math.nan


def variacion(a: float, b: float, tasa: bool) -> float | None:
    if b is None or pd.isna(b) or (b == 0 and not tasa):
        return None
    return float(a - b) if tasa else float((a / b - 1) * 100)


def num(v: float, dec: int = 1) -> str:
    if v is None or pd.isna(v):
        return "–"
    s = f"{v:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def mes_txt(f: pd.Timestamp, frec: str) -> str:
    if f is None or pd.isna(f):
        return "el último dato"
    if frec == "T":
        return f"{['primer', 'segundo', 'tercer', 'cuarto'][(f.month - 1) // 3]} trimestre de {f.year}"
    return f"{MESES[f.month - 1]} de {f.year}" if frec == "M" else f"{f:%d/%m/%Y}"


def redondear(v: float) -> float:
    if v == 0 or pd.isna(v):
        return v
    return round(v, max(0, 8 - int(math.floor(math.log10(abs(v)))) - 1))


# ---------------------------------------------------------------- armado
# Secciones de la página Internacional: (subtema, nombre, intro, series del gráfico inicial, series de otras categorías)
SECCIONES_INT = [
    ("us_tasas", "Tasas de Estados Unidos", "La tasa de la Reserva Federal y lo que rinden los bonos del Tesoro: el costo del dólar en el mundo.",
     ["us_fed_techo", "us_t2a", "us_t10a"], []),
    ("us_economia", "Economía de Estados Unidos", "Inflación, desempleo y creación de empleo: los datos que mira la Fed para decidir la tasa.",
     ["us_ipc_ia", "us_ipc_nucleo_ia"], []),
    ("bolsas", "Bolsas del mundo", "Wall Street, Europa, Japón y emergentes, con el Merval en dólares para comparar.",
     ["int_sp500", "int_nasdaq", "idx_merval_usd"], ["br_ibovespa", "idx_merval_usd"]),
    ("us_acciones", "Las 50 empresas más grandes de EE.UU.", "Las acciones de mayor capitalización del S&P 500, con precio en vivo durante la rueda de Nueva York.",
     ["us_acc_aapl", "us_acc_nvda", "us_acc_msft"], []),
    ("monedas", "Monedas y bitcoin", "El dólar frente al mundo, las monedas de la región y bitcoin, que cotiza todos los días.",
     ["int_dxy"], []),
    ("commodities", "Materias primas", "Petróleo, metales y granos: los precios que definen buena parte de lo que exporta Argentina.",
     ["com_oro"], ["com_wti", "com_brent", "com_soja_cbot", "com_maiz_cbot", "com_trigo_cbot"]),
    ("brasil", "Brasil", "El principal socio comercial de Argentina: tasa, inflación, bolsa y real.",
     ["br_selic", "br_ipca_ia"], ["int_brl"]),
]
CURVA_EEUU = [("us_t1m", "1 mes", 1 / 12), ("us_t3m", "3 meses", 0.25), ("us_t6m", "6 meses", 0.5), ("us_t1a", "1 año", 1),
              ("us_t2a", "2 años", 2), ("us_t3a", "3 años", 3), ("us_t5a", "5 años", 5), ("us_t7a", "7 años", 7),
              ("us_t10a", "10 años", 10), ("us_t20a", "20 años", 20), ("us_t30a", "30 años", 30)]


def frase_int(slug: str, meta: dict) -> str:
    """Frase de resumen de cada sección Internacional; vacía si falta algún dato."""
    m = lambda i: meta.get(i) or {}  # noqa: E731
    u = lambda i: m(i).get("ultimo")  # noqa: E731
    vv = lambda i, h: (m(i).get("var") or {}).get(h)  # noqa: E731
    sg = lambda x: ("+" if x > 0 else "−" if x < 0 else "") + num(abs(x))  # noqa: E731
    try:
        if slug == "us_tasas":
            pend = u("us_pendiente")
            return (f"La Fed tiene la tasa en el rango de <b>{num(meta['us_fed_techo']['ultimo'] - 0.25, 2)}% a "
                    f"{num(u('us_fed_techo'), 2)}%</b>. El bono del Tesoro a 10 años rinde <b>{num(u('us_t10a'), 2)}%</b>, "
                    f"{num(abs(m('us_t10a')['var_ia']), 2)} puntos {'más' if m('us_t10a')['var_ia'] >= 0 else 'menos'} que hace un año"
                    + (f", y la curva está {'invertida' if pend < 0 else 'con pendiente positiva'} "
                       f"({sg(pend * 100).split(',')[0]} puntos básicos entre 2 y 10 años)." if pend is not None else "."))
        if slug == "us_economia":
            return (f"La inflación de Estados Unidos fue <b>{num(u('us_ipc_ia'))}%</b> interanual en "
                    f"{mes_txt(pd.Timestamp(m('us_ipc_ia')['fecha']), 'M')} (núcleo: <b>{num(u('us_ipc_nucleo_ia'))}%</b>) "
                    f"y el desempleo está en <b>{num(u('us_desempleo'))}%</b>.")
        if slug == "bolsas":
            return (f"El S&P 500 está en <b>{num(u('int_sp500'), 0)} puntos</b>: <b>{sg(vv('int_sp500', 'ytd'))}%</b> en el año "
                    f"y {sg(vv('int_sp500', 'anio'))}% en doce meses. El Merval en dólares lleva {sg(vv('idx_merval_usd', 'ytd'))}% en el año.")
        if slug == "us_acciones":
            return ""   # la frase se arma en la página con los precios en vivo
        if slug == "monedas":
            return (f"El índice dólar (DXY) está en <b>{num(u('int_dxy'))}</b>, {sg(vv('int_dxy', 'anio'))}% en doce meses. "
                    f"Un dólar vale <b>{num(u('int_brl'), 2)} reales</b> y un euro, <b>US$ {num(u('int_eurusd'), 3)}</b>.")
        if slug == "commodities":
            return (f"El petróleo Brent cotiza a <b>US$ {num(u('com_brent'))}</b> el barril, el oro a <b>US$ {num(u('com_oro'), 0)}</b> "
                    f"la onza ({sg(vv('com_oro', 'anio'))}% en un año) y la soja en Chicago a <b>US$ {num(u('com_soja_cbot'), 0)}</b> la tonelada.")
        if slug == "brasil":
            return (f"La Selic está en <b>{num(u('br_selic'), 2)}%</b> y la inflación de Brasil fue <b>{num(u('br_ipca_ia'), 2)}%</b> "
                    f"interanual en {mes_txt(pd.Timestamp(m('br_ipca_ia')['fecha']), 'M')}. El real cotiza a {num(u('int_brl'), 2)} por dólar.")
    except (KeyError, TypeError, ValueError):
        return ""
    return ""


def construir(db: Path, salida: Path) -> None:
    con = duckdb.connect(str(db), read_only=True)
    cat = {s.id: s for s in cargar_catalogo()}
    secs = yaml.safe_load((ROOT / "catalog" / "secciones.yaml").read_text(encoding="utf-8"))["secciones"]
    secs = {s["slug"]: s for s in secs}

    def leer(sid: str) -> pd.Series:
        df = con.execute("SELECT fecha, valor FROM observaciones WHERE serie_id = ? ORDER BY fecha", [sid]).df()
        return pd.Series(df["valor"].values, index=pd.to_datetime(df["fecha"]), dtype=float)

    datos, meta = {}, {}
    for sid, s in cat.items():
        serie, unidad = leer(sid), s.unidad
        if unidad.lower().startswith("proporción"):
            serie, unidad = serie * 100, "% de la PEA"
        datos[sid] = serie
        meta[sid] = {"nombre": s.nombre, "unidad": unidad, "frecuencia": s.frecuencia,
                     "fuente": s.fuente_nombre or s.fuente, "descripcion": s.descripcion,
                     "seccion": s.categoria, "subtema": s.subtema}
        if s.categoria == "Internacional" and s.extra.get("ticker"):
            meta[sid]["ticker"] = s.extra["ticker"]
        if s.categoria in ("Mercados", "Provincias"):
            meta[sid].update({k: s.extra[k] for k in ("provincia", "region") if s.extra.get(k)})
            meta[sid].update({k: s.extra[k] for k in ("ticker", "ley", "vence", "emisor", "amortizacion", "flujo", "frec_meses")
                              if s.extra.get(k) is not None})
            if s.extra.get("tasa") is not None:   # cupón de bonos y ONs: va como "cupon" porque "tasa" marca las series que son tasas
                meta[sid]["cupon"] = s.extra["tasa"]
    for bid, (nombre, a, b, desc) in BRECHAS.items():
        sa, sb = datos[a], datos[b].reindex(datos[a].index, method="ffill", tolerance=pd.Timedelta(days=5))
        datos[bid] = ((sa / sb - 1) * 100).dropna()
        meta[bid] = {"nombre": nombre, "unidad": "%", "frecuencia": "D", "descripcion": desc,
                     "fuente": "Cálculo propio sobre BCRA y BYMA / El Cronista y Ámbito",
                     "seccion": "Tipo de cambio", "subtema": "brechas"}

    # Indicadores derivados de Economía (se calculan acá; no se guardan en la base)
    def mensual(sid):
        x = datos.get(sid)
        if x is None or x.empty:
            return None
        x = x.copy(); x.index = pd.to_datetime(x.index)
        return x.groupby(x.index.to_period("M")).mean().to_timestamp()
    def agregar(did, serie, **m):
        serie = serie.replace([math.inf, -math.inf], math.nan).dropna()
        if not serie.empty:
            datos[did] = serie
            meta[did] = {"frecuencia": "M", "fuente": "Cálculo propio", **m}
            DERIVADAS.append(did)
    DERIVADAS.clear()
    nuc = mensual("ipc_nucleo")
    if nuc is not None:
        agregar("nucleo_mensual", nuc.pct_change() * 100, nombre="Inflación núcleo mensual", unidad="%",
                seccion="Precios e inflación", subtema="inflacion", fuente="Cálculo propio sobre IPC núcleo (INDEC)",
                descripcion="Variación mensual del IPC núcleo, que excluye estacionales y regulados. Es la mejor "
                            "aproximación a la tendencia de la inflación mes a mes.")
        agregar("nucleo_3m_anual", ((nuc / nuc.shift(3)) ** 4 - 1) * 100, nombre="Inflación núcleo de 3 meses anualizada",
                unidad="%", seccion="Precios e inflación", subtema="inflacion", fuente="Cálculo propio sobre IPC núcleo (INDEC)",
                descripcion="Inflación núcleo de los últimos tres meses llevada a un año: muestra hacia dónde va la "
                            "inflación de fondo antes de que se vea en la interanual. No está desestacionalizada.")
    sal, ipc = mensual("salarios"), mensual("ipc_nivel")
    if sal is not None and ipc is not None:
        comun = sal.index.intersection(ipc.index)
        if len(comun):
            b = comun.min()
            agregar("salario_real", (sal / sal[b]) / (ipc / ipc[b]) * 100, nombre="Salario real",
                    unidad=f"Índice {MESES[b.month - 1]}-{b.year}=100", seccion="Actividad y empleo", subtema="empleo",
                    fuente="Cálculo propio sobre Índice de salarios e IPC (INDEC)",
                    descripcion="Poder de compra de los salarios: el índice de salarios del INDEC (registrados y no "
                                "registrados) dividido por el IPC. Si sube, los salarios le ganan a la inflación.")
    rem = mensual("rem_inflacion_12m")
    for tid, nom_t, base in (("tasa_real_plazo_fijo", "Tasa real de plazo fijo (ex ante)", "tasa_plazo_fijo_30d"),
                             ("tasa_real_badlar", "Tasa real BADLAR (ex ante)", "badlar")):
        t = mensual(base)
        if t is not None and rem is not None:
            tea = (1 + t / 100 * 30 / 365) ** (365 / 30) - 1
            agregar(tid, ((1 + tea) / (1 + rem.reindex(tea.index) / 100) - 1) * 100, nombre=nom_t, unidad="% anual",
                    seccion="Tasas de interés", subtema="referencia" if base == "badlar" else "depositos",
                    fuente=f"Cálculo propio sobre {meta[base]['nombre']} (BCRA) y REM (BCRA)",
                    descripcion=f"Rendimiento real esperado a un año de {meta[base]['nombre'].lower()}: la tasa efectiva "
                                "anual (capitalizando cada 30 días) descontada por la inflación que espera el mercado para "
                                "los próximos 12 meses (REM). Positiva: la tasa le gana a la inflación esperada.")

    # Merval en dólares (CCL)
    if "idx_msci_merval" in datos and "dolar_ccl" in datos:
        idx = datos["idx_msci_merval"]
        ccl = datos["dolar_ccl"].reindex(idx.index, method="ffill", tolerance=pd.Timedelta(days=5))
        datos["idx_merval_usd"] = (idx / ccl).dropna()
        meta["idx_merval_usd"] = {"nombre": "MSCI Merval en dólares", "unidad": "Puntos en USD", "frecuencia": "D",
                                  "fuente": "Cálculo propio: MSCI Merval (El Cronista) / dólar CCL (BYMA)",
                                  "descripcion": "El MSCI Merval convertido a dólares al tipo de cambio contado con "
                                                 "liquidación. Elimina el efecto de la devaluación y muestra cuánto "
                                                 "valen las acciones argentinas medidas en moneda dura.",
                                  "seccion": "Mercados", "subtema": "indices"}

    # Acciones y CEDEARs en dólares (precio en pesos / MEP, como la especie D del broker) y pares de moneda
    mep = datos.get("dolar_mep")
    for sid in [k for k, m in meta.items() if m["seccion"] == "Mercados" and m["subtema"] in ("acciones", "cedears")]:
        if mep is None or datos[sid].empty:
            continue
        px = datos[sid]
        datos[f"{sid}_usd"] = (px / mep.reindex(px.index, method="ffill", tolerance=pd.Timedelta(days=5))).dropna()
        meta[f"{sid}_usd"] = {**meta[sid], "unidad": "USD", "moneda": "USD", "par": sid,
                              "fuente": meta[sid]["fuente"] + "; convertido a dólares al MEP de cada día"}
        meta[sid].update(moneda="ARS", par=f"{sid}_usd", alt=True)
    for sid in [k for k, m in meta.items() if m["subtema"] == "soberanos"]:
        if f"{sid}_ars" in meta:
            meta[sid].update(moneda="USD", par=f"{sid}_ars")
            meta[f"{sid}_ars"].update(moneda="ARS", par=sid, alt=True, subtema="soberanos",
                                      descripcion=meta[sid]["descripcion"] + " Acá se muestra su precio en pesos (especie "
                                      + meta[sid].get("ticker", "") + "); dividido por el precio en dólares da el tipo de cambio implícito.")

    # Rendimiento de bonos soberanos y ONs: TIR del último precio y su historia
    for sid in [k for k, m in meta.items() if m.get("flujo") and (m.get("moneda") or "USD") == "USD"]:
        px = datos[sid].dropna()
        if px.empty:
            continue
        m = meta[sid]
        ext = {**m, "tasa": m.get("cupon")}   # el cupón de las ONs bullet viaja como "cupon" (ver arriba)
        rf = rendimiento(ext, float(px.iloc[-1]), px.index[-1].date())
        if not rf:
            continue
        m["rf"] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in rf.items() if k != "flujos"}
        m["flujos"] = rf["flujos"]
        m["pagos"] = pagos_todos(ext)   # cronograma completo: cupones y amortizaciones automáticos en el portfolio
        hist = {f: rendimiento(ext, float(v), f.date()) for f, v in px.items()}
        tir = pd.Series({f: r["tir"] for f, r in hist.items() if r}, dtype=float)
        tid = f"tir_{sid}"
        datos[tid] = tir
        meta[tid] = {"nombre": f"TIR {m['nombre']}", "unidad": "% anual", "frecuencia": "D", "seccion": "Mercados",
                     "subtema": "tir", "bono": sid,
                     "fuente": f"Cálculo propio sobre los precios de BYMA de la especie {m.get('ticker', '')}D",
                     "descripcion": "Tasa interna de retorno efectiva anual que se obtiene comprando el bono al precio de "
                                    "cada día y cobrando todos sus pagos futuros de interés y capital. Se calcula sobre el "
                                    "precio en dólares más los intereses corridos a la fecha de liquidación (24 hs)."
                                    + (" Para las obligaciones negociables es una estimación: supone cupones de igual "
                                       "frecuencia contados desde el vencimiento." if m["subtema"] == "ons" else "")}
        m["tir_id"] = tid

    # Internacional: pendiente de la curva de Estados Unidos (10 años menos 2 años)
    if not datos.get("us_t10a", pd.Series(dtype=float)).empty and not datos.get("us_t2a", pd.Series(dtype=float)).empty:
        datos["us_pendiente"] = (datos["us_t10a"] - datos["us_t2a"]).dropna()
        meta["us_pendiente"] = {"nombre": "Pendiente de la curva (10 años menos 2 años)", "unidad": "puntos porcentuales",
                                "frecuencia": "D", "seccion": "Internacional", "subtema": "us_tasas",
                                "fuente": "Cálculo propio sobre la curva del Tesoro de Estados Unidos",
                                "descripcion": "Diferencia entre la tasa del bono del Tesoro a 10 años y la del bono a 2 años. "
                                               "Normalmente es positiva: prestar a más plazo paga más. Cuando se vuelve "
                                               "negativa (curva invertida) el mercado espera bajas de tasa, y en el pasado "
                                               "eso anticipó varias recesiones en Estados Unidos."}

    # Último dato y variaciones
    for sid, s in datos.items():
        m = meta[sid]
        s = s.dropna()
        if s.empty:
            m.update(ultimo=None, fecha=None, var_ant=None, var_ia=None)
            continue
        tasa = es_tasa(m["unidad"]) or m["unidad"] == "puntos porcentuales"
        m.update(ultimo=float(s.iloc[-1]), fecha=s.index[-1].strftime("%Y-%m-%d"), desde=s.index[0].strftime("%Y-%m-%d"),
                 var_ant=variacion(s.iloc[-1], s.iloc[-2], tasa) if len(s) > 1 else None,
                 var_ia=variacion(s.iloc[-1], hace_un_año(s, m["frecuencia"]), tasa), tasa=tasa)

    # Variaciones por horizonte (sección Mercados y dólares, que también se muestran allí)
    DOLARES = ["tc_mayorista", "tc_minorista", "dolar_mep", "dolar_ccl", "dolar_blue"]
    def var_desde(s: pd.Series, dias: int | None = None, ytd: bool = False):
        s = s.dropna()
        if len(s) < 2:
            return None
        if ytd:
            base = s[s.index < pd.Timestamp(s.index[-1].year, 1, 1)]
        else:
            base = s[s.index <= s.index[-1] - pd.Timedelta(days=dias)]
        if base.empty:
            return None
        return float((s.iloc[-1] / base.iloc[-1] - 1) * 100)

    def dif_desde(s: pd.Series, dias: int | None = None, ytd: bool = False):
        s = s.dropna()
        base = s[s.index < pd.Timestamp(s.index[-1].year, 1, 1)] if ytd else s[s.index <= s.index[-1] - pd.Timedelta(days=dias)]
        return None if len(s) < 2 or base.empty else float(s.iloc[-1] - base.iloc[-1])

    for sid, m in meta.items():
        if (m["seccion"] in ("Mercados", "Internacional") or sid in DOLARES) and sid in datos:
            s_ = datos[sid]
            m["var"] = {"dia": m.get("var_ant"), "semana": var_desde(s_, 7), "mes": var_desde(s_, 30),
                        "ytd": var_desde(s_, ytd=True), "anio": var_desde(s_, 365)}
            if m["seccion"] == "Internacional" and m.get("tasa"):   # en las tasas, la variación es en puntos porcentuales
                m["var"] = {"dia": m.get("var_ant"), "semana": dif_desde(s_, 7), "mes": dif_desde(s_, 30),
                            "ytd": dif_desde(s_, ytd=True), "anio": dif_desde(s_, 365)}

    # Archivos de datos por serie
    (salida / "data").mkdir(parents=True, exist_ok=True)
    for sid, s in datos.items():
        s = s.dropna()
        payload = {"f": [d.strftime("%Y-%m-%d") for d in s.index], "v": [redondear(v) for v in s.values]}
        (salida / "data" / f"{sid}.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        # CSV estable por serie, para leer desde Python, R o Stata (punto decimal, coma separadora)
        (salida / "data" / "csv").mkdir(exist_ok=True)
        (salida / "data" / "csv" / f"{sid}.csv").write_text(
            "fecha,valor\n" + "".join(f"{d:%Y-%m-%d},{redondear(x)}\n" for d, x in s.items()), encoding="utf-8")
    pd.DataFrame([{"id": sid, "nombre": m["nombre"], "unidad": m["unidad"], "frecuencia": m.get("frecuencia"),
                   "seccion": m.get("seccion"), "fuente": m.get("fuente"),
                   "csv": f"{URL_SITIO}data/csv/{sid}.csv"} for sid, m in meta.items() if sid in datos]
                 ).to_csv(salida / "data" / "catalogo.csv", index=False, encoding="utf-8")

    v = lambda sid: meta[sid]["ultimo"]  # noqa: E731
    ia = lambda sid: meta[sid]["var_ia"]  # noqa: E731
    fecha = lambda sid: pd.Timestamp(meta[sid]["fecha"])  # noqa: E731

    def mas_menos(x):
        return "más" if x >= 0 else "menos"

    # Frases de resumen de cada tema
    frases = {
        "tipo-de-cambio": (f"El MEP está en <b>${num(v('dolar_mep'), 0)}</b>, un <b>{num(v('brecha_mep'))}%</b> "
                           f"por encima del mayorista. En el último año el oficial subió <b>{num(ia('tc_mayorista'))}%</b> "
                           f"y el MEP <b>{num(ia('dolar_mep'))}%</b>."),
        "precios": (f"La inflación de {MESES[fecha('inflacion_mensual').month - 1]} fue <b>{num(v('inflacion_mensual'))}%</b> "
                    f"mensual y <b>{num(v('inflacion_interanual'))}%</b> interanual. El mercado espera "
                    f"<b>{num(v('rem_inflacion_12m'))}%</b> para los próximos 12 meses."),
        "expectativas": (f"En el REM de {mes_txt(fecha('rem_inflacion_12m'), 'M')} el mercado espera una inflación de "
                         f"<b>{num(v('rem_ipc_mes'))}%</b> para ese mes y de <b>{num(v('rem_inflacion_12m'))}%</b> para los "
                         f"próximos 12 meses, un dólar mayorista de <b>${num(v('rem_tc_12m'), 0)}</b> dentro de un año y que "
                         f"el PBI crezca <b>{num(v('rem_pbi_anio'))}%</b> en {fecha('rem_pbi_anio').year} y "
                         f"<b>{num(v('rem_pbi_prox'))}%</b> en {fecha('rem_pbi_prox').year + 1}."),
        "tasas": (f"La TAMAR de bancos privados está en <b>{num(v('tamar'), 2)}%</b> anual, "
                  f"{num(abs(ia('tamar')))} puntos {mas_menos(ia('tamar'))} que hace un año. Un plazo fijo a 30 días "
                  f"paga en promedio <b>{num(v('tasa_plazo_fijo_30d'), 2)}%</b>."),
        "sector-externo": (f"Las reservas brutas suman <b>US$ {num(v('reservas'), 0)} millones</b>, "
                           f"{num(abs(ia('reservas')))}% {mas_menos(ia('reservas'))} que hace un año. "
                           f"El riesgo país está en <b>{num(v('riesgo_pais'), 0)} puntos básicos</b>."),
        "actividad-y-empleo": (f"El PBI del {mes_txt(fecha('pbi_real'), 'T')} varió <b>{num(ia('pbi_real'))}%</b> interanual "
                               f"y <b>{num(meta['pbi_desest'].get('var_ant') or 0)}%</b> contra el trimestre anterior "
                               f"(desestacionalizado). La actividad (EMAE desestacionalizado) de {mes_txt(fecha('emae_desest'), 'M')} "
                               f"varió <b>{num(ia('emae_desest'))}%</b> interanual. La desocupación del "
                               f"{mes_txt(fecha('desempleo'), 'T')} fue <b>{num(v('desempleo'))}%</b>."),
        "dinero-y-credito": (f"En el último año los préstamos al sector privado crecieron <b>{num(ia('prestamos_privados'))}%</b> "
                             f"y los depósitos <b>{num(ia('depositos_totales'))}%</b>, en pesos corrientes, contra una "
                             f"inflación de {num(v('inflacion_interanual'))}%."),
        "fiscal": (f"En {mes_txt(fecha('resultado_primario'), 'M')} el Sector Público Nacional tuvo un "
                   f"{'superávit' if v('resultado_primario') >= 0 else 'déficit'} primario de "
                   f"<b>${num(abs(v('resultado_primario')) / 1e6, 2)} billones</b>. La recaudación de "
                   f"{MESES[fecha('recaudacion').month - 1]} creció <b>{num(ia('recaudacion'))}%</b> interanual."),
        "indices-de-ajuste": (f"La UVA vale <b>${num(v('uva'), 2)}</b>, un <b>{num(ia('uva'))}%</b> más que hace un año. "
                              f"El ICL de alquileres subió <b>{num(ia('icl'))}%</b> en el mismo período."),
    }

    secciones = []
    for i, slug in enumerate(ORDEN, 1):
        s = secs[slug]
        ids = [sid for sid, m in meta.items() if m["seccion"] == s["nombre"] and (sid in cat or sid in DERIVADAS)]
        if slug == "tipo-de-cambio":
            ids += list(BRECHAS)
        orden_sub = [t["slug"] for t in s["subtemas"]]
        ids.sort(key=lambda x: orden_sub.index(meta[x]["subtema"]) if meta[x]["subtema"] in orden_sub else 99)
        graf, tipo = GRAFICOS[slug]
        secciones.append({"slug": slug, "num": f"{i:02d}", "nombre": s["nombre"], "intro": " ".join(s["intro"].split()),
                          "frase": frases[slug], "series": ids, "grafico": graf, "tipo": tipo})

    grupos_merc = []
    for slug, nombre, intro in (
            ("indices", "Índice", "La evolución de la bolsa argentina, en pesos y en dólares."),
            ("acciones", "Acciones del panel líder", "Las acciones argentinas más negociadas en BYMA."),
            ("cedears", "CEDEARs", "Certificados que se negocian en BYMA y representan acciones y fondos del exterior."),
            ("soberanos", "Bonos soberanos en dólares", "Globales (ley Nueva York), Bonares (ley argentina) y bonos del Tesoro en dólares."),
            ("cer", "Bonos en pesos ajustados por CER", "Bonos del Tesoro que ajustan su capital por inflación."),
            ("ons", "Obligaciones negociables", "Deuda en dólares de empresas argentinas: las más negociadas en BYMA."),
            ("commodities", "Granos y commodities", "Soja, maíz y trigo en Rosario y en Chicago, y el petróleo WTI y Brent."),
            ("futuros", "Futuros de dólar", "Contratos de A3 Mercados: el dólar que el mercado pacta hoy para cada fin de mes.")):
        ids = [sid for sid, m in meta.items() if m["seccion"] == "Mercados" and m["subtema"] == slug
               and not m.get("alt") and sid in datos and not datos[sid].empty]
        ids = [f"{i}_usd" if f"{i}_usd" in meta else i for i in ids] if slug in ("acciones", "cedears") else ids
        if slug == "soberanos":
            ids.sort(key=lambda i: (0 if meta[i]["ticker"].startswith("GD") else 1 if meta[i].get("flujo") == "canje2020" else 2,
                                    str(meta[i].get("vence", "")) or meta[i]["ticker"][2:4]))
        elif slug in ("cer", "ons"):
            ids = [i for i in ids if str(meta[i].get("vence", "9999")) >= date.today().isoformat()]
            ids.sort(key=lambda i: str(meta[i].get("vence", "")))
        grupos_merc.append({"slug": slug, "nombre": nombre, "intro": intro, "series": ids})

    # Letras del Tesoro: última foto diaria
    f_let, act_let, filas_let = ultima_instantanea(con, "letras")
    def tipo_letra(t):
        return ("LECAP" if t.startswith("S") else "BONTE" if t.startswith("TY") else "Dual" if t.startswith("TT")
                else "BONCAP" if t.startswith("T") else "Otra")
    letras = {"fecha": f_let.isoformat() if f_let else None, "actualizado": act_let,
              "filas": sorted([{"t": l["ticker"], "tipo": tipo_letra(l["ticker"]), "vto": l["fechaVencimiento"][:10],
                                "dias": l.get("diasAlVencimiento"), "precio": l.get("precioArs"), "var": l.get("variacionPorcentaje"),
                                "tna": l.get("tnaPorcentaje"), "tea": l.get("teaPorcentaje"), "tem": l.get("temPorcentaje"),
                                "vol": l.get("volumenEfectivoArs")} for l in filas_let], key=lambda x: x["vto"])}

    # Futuros de dólar (curva de la última rueda) y senderos del REM
    f_fut, act_fut, filas_fut = ultima_instantanea(con, "futuros_dolar")
    futuros = {"fecha": act_fut or (f_fut.isoformat() if f_fut else None), "filas": filas_fut}
    _, _, sendero = ultima_instantanea(con, "rem_sendero")
    _, act_not, filas_not = ultima_instantanea(con, "noticias")
    temas_not = {k: v["nombre"] for k, v in yaml.safe_load((ROOT / "catalog" / "noticias.yaml").read_text(encoding="utf-8"))["temas"].items()}

    # Internacional: secciones, curva del Tesoro y frase de resumen
    hay = lambda i: i in meta and i in datos and not datos[i].empty  # noqa: E731
    internacional = {"secciones": [], "curva": None}
    for slug, nombre, intro, graf, extra in SECCIONES_INT:
        ids = [i for i in [k for k, m in meta.items() if m["seccion"] == "Internacional" and m["subtema"] == slug] + extra if hay(i)]
        if ids:
            internacional["secciones"].append({"slug": slug, "nombre": nombre, "intro": intro, "series": ids,
                                               "grafico": [g for g in graf if hay(g)] or ids[:1]})
    if hay("us_t10a"):
        fc = datos["us_t10a"].index[-1]
        def en(i, f):
            x = datos[i][datos[i].index <= f]
            return round(float(x.iloc[-1]), 3) if len(x) else None
        internacional["curva"] = {"fecha": fc.strftime("%Y-%m-%d"), "puntos": [
            {"id": i, "plazo": pl, "anios": a, "hoy": en(i, fc), "mes": en(i, fc - pd.Timedelta(days=30)),
             "anio": en(i, fc - pd.Timedelta(days=365))} for i, pl, a in CURVA_EEUU if hay(i)]}
    for sec in internacional["secciones"]:
        sec["frase"] = frase_int(sec["slug"], meta)

    # Archivos para descargar (Excel y CSV por sección y completos)
    descargas = escribir_descargas(salida, datos, meta, secciones, grupos_merc, letras, futuros)
    completo_int, todas_int = {}, []
    for sec in internacional["secciones"]:
        completo_int[sec["nombre"][:31]] = (_hoja(sec["series"], datos, meta), True)
        todas_int += [i for i in sec["series"] if i not in todas_int]
    if completo_int:
        completo_int["Series"] = (_ficha(todas_int, meta), False)
        _xlsx(completo_int, salida / "descargas" / "internacional-completa.xlsx")

    estado = con.execute("SELECT estado, count(*) FROM estado GROUP BY 1").fetchall()
    al_dia = sum(n for e, n in estado if e == "ok")
    total = sum(n for _, n in estado)
    ult = con.execute("SELECT max(run_ts) FROM corridas").fetchone()[0]
    ahora = datetime.now(AR)
    portal = {
        "generado": ahora.strftime("%Y-%m-%d %H:%M"),
        "fecha_txt": f"{DIAS[ahora.weekday()].capitalize()} {ahora.day} de {MESES[ahora.month - 1]} de {ahora.year}",
        "actualizado": (ult.replace(tzinfo=timezone.utc).astimezone(AR).strftime("%d/%m/%Y %H:%M") if ult else ""),
        "estado": {"al_dia": al_dia, "total": total},
        "heroes": ["tc_mayorista", "inflacion_mensual", "riesgo_pais", "reservas"],
        "ticker": ["tc_mayorista", "dolar_mep", "dolar_ccl", "dolar_blue", "riesgo_pais", "tamar"],
        "secciones": secciones,
        "mercados": grupos_merc,
        "letras": letras,
        "provincias": json.loads((ROOT / "web" / "provincias.json").read_text(encoding="utf-8")),
        "hitos": [{"f": str(h["fecha"]), "t": h["titulo"], "k": h.get("tipo", "")}
                  for h in yaml.safe_load((ROOT / "catalog" / "hitos.yaml").read_text(encoding="utf-8"))["hitos"]],
        "futuros": futuros,
        "calendario": calendario(meta, ahora.date()),
        "glosario": [dict(t, ver=[v for v in t.get("ver", []) if v in meta])
                     for t in yaml.safe_load((ROOT / "catalog" / "glosario.yaml").read_text(encoding="utf-8"))["terminos"]],
        "rem_sendero": sendero or None,
        "internacional": internacional,
        "noticias": {"act": act_not, "items": filas_not, "temas": temas_not},
        "descargas": descargas,
        "series": meta,
    }
    datos_js = json.dumps(portal, ensure_ascii=False, separators=(",", ":"))
    # Los datos del portal van en un archivo aparte con el hash en el nombre: todas las páginas lo comparten y el
    # navegador (y la app sin conexión) lo guarda una vez, en lugar de bajar 400 KB en cada página.
    import hashlib
    nombre_p = f"portal-{hashlib.sha1(datos_js.encode()).hexdigest()[:10]}.js"
    for viejo in salida.glob("portal-*.js"):
        viejo.unlink()
    (salida / nombre_p).write_text("const P = " + datos_js + ";\n", encoding="utf-8")
    for origen, destino in (("portada.html", "index.html"), ("plantilla.html", "economia.html"), ("serie.html", "serie.html"),
                            ("mercados.html", "finanzas.html"), ("laboratorio.html", "laboratorio.html"),
                            ("calendario.html", "calendario.html"), ("glosario.html", "glosario.html"), ("cuenta.html", "cuenta.html"), ("privacidad.html", "privacidad.html"), ("admin.html", "admin.html"),
                            ("internacional.html", "internacional.html"), ("lista.html", "lista.html")):
        html = (ROOT / "web" / origen).read_text(encoding="utf-8").replace(
            "<script>const P = /*__PORTAL__*/null;</script>", f'<script src="{nombre_p}"></script>')
        assert "__PORTAL__" not in html, origen
        html = html.replace("</head>", '<link rel="manifest" href="manifest.webmanifest">\n<link rel="apple-touch-icon" href="iconos/icono-180.png">\n'
                            '<meta name="apple-mobile-web-app-capable" content="yes">\n<meta name="mobile-web-app-capable" content="yes">\n'
                            '<meta name="apple-mobile-web-app-title" content="Colter">\n<meta name="apple-mobile-web-app-status-bar-style" content="black">\n'
                            '<script>try{document.documentElement.dataset.estilo=localStorage.getItem("colter_estilo")||"calido"}catch(e){document.documentElement.dataset.estilo="calido"}</script>\n'
                            '<script>try{var q=new URLSearchParams(location.search).get("app");if(q==="1")localStorage.setItem("colter_app","1");if(q==="0")localStorage.removeItem("colter_app");'
                            'if(matchMedia("(display-mode: standalone)").matches||navigator.standalone||localStorage.getItem("colter_app")==="1")document.documentElement.classList.add("es-app")}catch(e){}</script>\n'
                            '<script>try{var t=localStorage.getItem("colter_tema")||(matchMedia("(prefers-color-scheme: dark)").matches?"oscuro":"claro");document.documentElement.dataset.tema=t}catch(e){}</script>\n</head>', 1)
        (salida / destino).write_text(html, encoding="utf-8")
    for estatico in ("estilos.css", "comun.js"):
        shutil.copy(ROOT / "web" / estatico, salida / estatico)
    (salida / ".nojekyll").write_text("")
    # Web instalable: manifiesto, service worker (con versión por publicación) e íconos
    shutil.copy(ROOT / "web" / "manifest.webmanifest", salida / "manifest.webmanifest")
    (salida / "sw.js").write_text((ROOT / "web" / "sw.js").read_text(encoding="utf-8").replace("__VERSION__", datetime.now(AR).strftime("%Y%m%d%H%M")), encoding="utf-8")
    shutil.copytree(ROOT / "web" / "iconos", salida / "iconos", dirs_exist_ok=True)
    # La vieja página de Mercados ahora es Finanzas: redirige conservando la sección (#...)
    (salida / "provincias.html").write_text('<!doctype html><meta charset="utf-8"><title>Provincias</title>'
        '<script>var s=location.hash.slice(1);location.replace("economia.html"+(s?"?prov="+s:"")+"#provincias")</script>'
        '<a href="economia.html#provincias">Ir a Provincias</a>', encoding="utf-8")
    (salida / "mercados.html").write_text('<!doctype html><meta charset="utf-8"><title>Finanzas</title>'
        '<script>location.replace("finanzas.html" + location.hash)</script><a href="finanzas.html">Finanzas</a>', encoding="utf-8")
    con.close()
    print(f"Sitio generado en {salida}: {len(datos)} series, {len(secciones)} temas")


def _hoja(ids, datos, meta, nombres=None) -> pd.DataFrame:
    """Tabla ancha: una columna por serie, una fila por fecha."""
    cols = {}
    for sid in ids:
        if sid not in datos or datos[sid] is None or datos[sid].empty:
            continue
        m = meta[sid]
        etiqueta = (nombres or {}).get(sid) or f"{m['nombre']} [{m['unidad']}]"
        while etiqueta in cols:
            etiqueta += " "
        s_ = datos[sid].copy()
        s_.index = pd.to_datetime(s_.index)
        cols[etiqueta] = s_.groupby(level=0).last()
    if not cols:
        return pd.DataFrame()
    df = pd.DataFrame(cols).sort_index()
    df.index = df.index.date
    df.index.name = "fecha"
    return df


def _ficha(ids, meta) -> pd.DataFrame:
    filas = [{"id": sid, "nombre": meta[sid]["nombre"], "unidad": meta[sid]["unidad"],
              "frecuencia": {"D": "Diaria", "M": "Mensual", "T": "Trimestral"}.get(meta[sid].get("frecuencia"), meta[sid].get("frecuencia")),
              "fuente": meta[sid].get("fuente", ""), "descripción": meta[sid].get("descripcion", ""),
              "primer dato": meta[sid].get("desde"), "último dato": meta[sid].get("fecha")} for sid in ids if sid in meta]
    return pd.DataFrame(filas)


def _csv(df: pd.DataFrame, ruta: Path, indice=True) -> None:
    df.to_csv(ruta, sep=";", decimal=",", encoding="utf-8-sig", index=indice, float_format="%.10g")


def _xlsx(hojas: dict, ruta: Path) -> None:
    with pd.ExcelWriter(ruta, engine="openpyxl") as xw:
        for nombre, (df, indice) in hojas.items():
            if df is None or df.empty:
                continue
            df.to_excel(xw, sheet_name=nombre[:31], index=indice)
            ws = xw.sheets[nombre[:31]]
            ws.freeze_panes = "B2" if indice else "A2"
            ws.column_dimensions["A"].width = 12 if indice else 22
            for col in list(ws.columns)[1:]:
                ws.column_dimensions[col[0].column_letter].width = 18


def calendario(meta, hoy):
    """Próximas publicaciones estimadas a partir de reglas por organismo (catalog/calendario.yaml)."""
    from datetime import date as D, timedelta as TD
    cfg = yaml.safe_load((ROOT / "catalog" / "calendario.yaml").read_text(encoding="utf-8"))
    feriados = set(cfg.get("feriados_fijos", []))
    habil = lambda d: d.weekday() < 5 and d.strftime("%m-%d") not in feriados

    def fecha_pub(anio, mes, r):
        mes += r["rezago"]; anio += (mes - 1) // 12; mes = (mes - 1) % 12 + 1
        if "habil" in r:
            d, n = D(anio, mes, 1), 0
            while True:
                if habil(d):
                    n += 1
                    if n == r["habil"]:
                        return d
                d += TD(days=1)
        d = D(anio, mes, min(r["dia"], 28))
        while not habil(d):
            d += TD(days=1)
        return d

    out = []
    for r in cfg["publicaciones"]:
        m = meta.get(r["serie"])
        if not m or not m.get("fecha"):
            continue
        anio, mes = int(m["fecha"][:4]), int(m["fecha"][5:7])
        paso = 3 if r["frecuencia"] == "T" else 1
        pendientes = []
        for _ in range(12):
            mes += paso; anio += (mes - 1) // 12; mes = (mes - 1) % 12 + 1
            fin = mes + (paso - 1)
            pub = fecha_pub(anio + (fin - 1) // 12, (fin - 1) % 12 + 1, r)
            per = (f"{(mes - 1) // 3 + 1}º trimestre {anio}" if paso == 3 else f"{MESES[mes - 1]} {anio}")
            if pub < hoy:
                pendientes.append(per)
                continue
            out.append({"id": r["serie"], "nombre": r["nombre"], "org": r["organismo"], "incluye": r.get("incluye", ""),
                        "periodo": per, "fecha": pub.isoformat(), "pendientes": pendientes})
            break
    return sorted(out, key=lambda x: x["fecha"])


def escribir_descargas(salida, datos, meta, secciones, grupos_merc, letras, futuros) -> dict:
    """Genera site/descargas/: un Excel y un CSV por sección, y un Excel completo por página."""
    carpeta = salida / "descargas"
    carpeta.mkdir(exist_ok=True)
    out = {"economia": {}, "mercados": {}}
    leeme = pd.DataFrame({"Colter Económico": [
        f"Descarga generada el {datetime.now(AR):%d/%m/%Y %H:%M}.",
        "Cada hoja de datos tiene una fila por fecha y una columna por serie, con su unidad entre corchetes.",
        "Las series mensuales y trimestrales se fechan el primer día del período. Las celdas vacías son fechas sin dato para esa serie.",
        "La hoja Series describe cada serie: fuente, frecuencia, definición y rango de fechas.",
        "Fuentes: BCRA, INDEC, Ministerio de Economía, BYMA, A3 Mercados, ArgentinaDatos, El Cronista, Ámbito y Yahoo Finance."]})
    # Economía
    completo = {"Léame": (leeme, False)}
    todas = []
    for sec in secciones:
        df = _hoja(sec["series"], datos, meta)
        base = f"economia-{sec['slug']}"
        _csv(df, carpeta / f"{base}.csv")
        _xlsx({"Datos": (df, True), "Series": (_ficha(sec["series"], meta), False)}, carpeta / f"{base}.xlsx")
        out["economia"][sec["slug"]] = base
        completo[sec["nombre"]] = (df, True)
        todas += sec["series"]
    completo["Series"] = (_ficha(todas, meta), False)
    _xlsx(completo, carpeta / "economia-completa.xlsx")
    # Mercados: cada grupo con sus monedas alternativas y la TIR de los bonos
    completo = {"Léame": (leeme, False)}
    todas = []
    for g in grupos_merc:
        ids = []
        for sid in g["series"]:
            ids.append(sid)
            par = meta[sid].get("par")
            if par:
                ids.append(par)
            if meta[sid].get("tir_id"):
                ids.append(meta[sid]["tir_id"])
        nombres = {i: f"{meta[i]['nombre']} [{meta[i]['unidad']}]" for i in ids}
        df = _hoja(ids, datos, meta, nombres)
        base = f"mercados-{g['slug']}"
        _csv(df, carpeta / f"{base}.csv")
        _xlsx({"Datos": (df, True), "Series": (_ficha(ids, meta), False)}, carpeta / f"{base}.xlsx")
        out["mercados"][g["slug"]] = base
        completo[g["nombre"]] = (df, True)
        todas += ids
    dol = ["tc_mayorista", "tc_minorista", "dolar_mep", "dolar_ccl", "dolar_blue", "brecha_mep", "brecha_ccl", "brecha_blue"]
    df = _hoja(dol, datos, meta)
    _csv(df, carpeta / "mercados-dolar.csv")
    _xlsx({"Datos": (df, True), "Series": (_ficha(dol, meta), False)}, carpeta / "mercados-dolar.xlsx")
    out["mercados"]["dolar"] = "mercados-dolar"
    completo["Dólar"] = (df, True)
    todas += dol
    if letras.get("filas"):
        dl = pd.DataFrame(letras["filas"]).rename(columns={"t": "letra", "vto": "vencimiento", "dias": "días al vencimiento",
            "precio": "precio ($ c/100 VN)", "var": "variación del día (%)", "tna": "TNA (%)", "tea": "TEA (%)", "tem": "TEM (%)", "vol": "volumen ($)"})
        _csv(dl, carpeta / "mercados-letras.csv", indice=False)
        _xlsx({"Letras": (dl, False)}, carpeta / "mercados-letras.xlsx")
        out["mercados"]["letras"] = "mercados-letras"
        completo[f"Letras {letras.get('fecha') or ''}".strip()] = (dl, False)
    if futuros.get("filas"):
        dfu = pd.DataFrame(futuros["filas"]).rename(columns={"t": "contrato", "vto": "vencimiento", "precio": "ajuste ($ por US$)",
            "var": "variación del día (%)", "tna": "tasa implícita (% TNA)", "vol": "volumen (contratos)", "oi": "interés abierto"})
        completo[f"Curva futuros {futuros.get('fecha') or ''}".strip()] = (dfu, False)
        hoja_fut = _hoja(["fut_dlr_1"], datos, meta)
        _csv(dfu, carpeta / "mercados-futuros-curva.csv", indice=False)
        _xlsx({"Curva": (dfu, False), "Más cercano (historia)": (hoja_fut, True)}, carpeta / "mercados-futuros.xlsx")
    completo["Series"] = (_ficha(todas, meta), False)
    _xlsx(completo, carpeta / "mercados-completa.xlsx")
    # Provincias: una hoja por indicador, una columna por provincia
    provs = json.loads((ROOT / "web" / "provincias.json").read_text(encoding="utf-8"))["provincias"]
    hojas = {"Léame": (leeme, False)}
    todas = []
    for clave, titulo in (("prov_empleo_{}", "Empleo s-estac (miles)"), ("prov_empleo_orig_{}", "Empleo original (miles)"),
                          ("prov_expo_total_{}", "Expo total (US$ M)"), ("prov_expo_pp_{}", "Expo primarios"), ("prov_expo_moa_{}", "Expo MOA"),
                          ("prov_expo_moi_{}", "Expo MOI"), ("prov_expo_cye_{}", "Expo combustibles")):
        ids = [clave.format(p["slug"]) for p in provs]
        hojas[titulo] = (_hoja(ids, datos, meta, {i: p["nombre"] for i, p in zip(ids, provs)}), True)
        todas += ids
    reg = [k for k, m in meta.items() if k.startswith("ipc_reg_")]
    hojas["IPC por región"] = (_hoja(reg, datos, meta), True)
    hojas["Series"] = (_ficha(todas + reg, meta), False)
    _xlsx(hojas, carpeta / "provincias.xlsx")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--salida", default=str(ROOT / "site"))
    a = ap.parse_args(argv)
    salida = Path(a.salida)
    if salida.exists():
        shutil.rmtree(salida)
    salida.mkdir(parents=True)
    construir(Path(a.db), salida)


if __name__ == "__main__":
    main()
