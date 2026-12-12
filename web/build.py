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

from etl.bonos import rendimiento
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
}
ORDEN = ["tipo-de-cambio", "precios", "tasas", "sector-externo", "actividad-y-empleo",
         "dinero-y-credito", "fiscal", "indices-de-ajuste"]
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
    s = f"{v:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def mes_txt(f: pd.Timestamp, frec: str) -> str:
    if frec == "T":
        return f"{['primer', 'segundo', 'tercer', 'cuarto'][(f.month - 1) // 3]} trimestre de {f.year}"
    return f"{MESES[f.month - 1]} de {f.year}" if frec == "M" else f"{f:%d/%m/%Y}"


def redondear(v: float) -> float:
    if v == 0 or pd.isna(v):
        return v
    return round(v, max(0, 8 - int(math.floor(math.log10(abs(v)))) - 1))


# ---------------------------------------------------------------- armado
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
        if s.categoria == "Mercados":
            meta[sid].update({k: s.extra[k] for k in ("ticker", "ley", "vence", "tasa", "emisor", "amortizacion", "flujo", "frec_meses")
                              if s.extra.get(k) is not None})
    for bid, (nombre, a, b, desc) in BRECHAS.items():
        sa, sb = datos[a], datos[b].reindex(datos[a].index, method="ffill", tolerance=pd.Timedelta(days=5))
        datos[bid] = ((sa / sb - 1) * 100).dropna()
        meta[bid] = {"nombre": nombre, "unidad": "%", "frecuencia": "D", "descripcion": desc,
                     "fuente": "Cálculo propio sobre BCRA y BYMA / El Cronista y Ámbito",
                     "seccion": "Tipo de cambio", "subtema": "brechas"}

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

    # Acciones y CEDEARs en dólares (precio en pesos / CCL) y pares de moneda
    ccl = datos.get("dolar_ccl")
    for sid in [k for k, m in meta.items() if m["seccion"] == "Mercados" and m["subtema"] in ("acciones", "cedears")]:
        if ccl is None or datos[sid].empty:
            continue
        px = datos[sid]
        datos[f"{sid}_usd"] = (px / ccl.reindex(px.index, method="ffill", tolerance=pd.Timedelta(days=5))).dropna()
        meta[f"{sid}_usd"] = {**meta[sid], "unidad": "USD", "moneda": "USD", "par": sid,
                              "fuente": meta[sid]["fuente"] + "; convertido a dólares al CCL de cada día"}
        meta[sid].update(moneda="ARS", par=f"{sid}_usd", alt=True)
    for sid in [k for k, m in meta.items() if m["subtema"] == "soberanos"]:
        if f"{sid}_ars" in meta:
            meta[sid].update(moneda="USD", par=f"{sid}_ars")
            meta[f"{sid}_ars"].update(moneda="ARS", par=sid, alt=True, subtema="soberanos",
                                      descripcion=meta[sid]["descripcion"] + " Acá se muestra su precio en pesos (especie "
                                      + meta[sid].get("ticker", "") + "); dividido por el precio en dólares da el tipo de cambio implícito.")

    # Rendimiento de bonos soberanos y ONs: TIR del último precio y su historia
    for sid in [k for k, m in meta.items() if m.get("flujo") and m.get("moneda", "USD") == "USD"]:
        px = datos[sid].dropna()
        if px.empty:
            continue
        m = meta[sid]
        rf = rendimiento(m, float(px.iloc[-1]), px.index[-1].date())
        if not rf:
            continue
        m["rf"] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in rf.items() if k != "flujos"}
        m["flujos"] = rf["flujos"]
        hist = {f: rendimiento(m, float(v), f.date()) for f, v in px.items()}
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

    # Último dato y variaciones
    for sid, s in datos.items():
        m = meta[sid]
        s = s.dropna()
        if s.empty:
            m.update(ultimo=None, fecha=None, var_ant=None, var_ia=None)
            continue
        tasa = es_tasa(m["unidad"])
        m.update(ultimo=float(s.iloc[-1]), fecha=s.index[-1].strftime("%Y-%m-%d"),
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

    for sid, m in meta.items():
        if (m["seccion"] == "Mercados" or sid in DOLARES) and sid in datos:
            s_ = datos[sid]
            m["var"] = {"dia": m.get("var_ant"), "semana": var_desde(s_, 7), "mes": var_desde(s_, 30),
                        "ytd": var_desde(s_, ytd=True), "anio": var_desde(s_, 365)}

    # Archivos de datos por serie
    (salida / "data").mkdir(parents=True, exist_ok=True)
    for sid, s in datos.items():
        s = s.dropna()
        payload = {"f": [d.strftime("%Y-%m-%d") for d in s.index], "v": [redondear(v) for v in s.values]}
        (salida / "data" / f"{sid}.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")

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
        "tasas": (f"La TAMAR de bancos privados está en <b>{num(v('tamar'), 2)}%</b> anual, "
                  f"{num(abs(ia('tamar')))} puntos {mas_menos(ia('tamar'))} que hace un año. Un plazo fijo a 30 días "
                  f"paga en promedio <b>{num(v('tasa_plazo_fijo_30d'), 2)}%</b>."),
        "sector-externo": (f"Las reservas brutas suman <b>US$ {num(v('reservas'), 0)} millones</b>, "
                           f"{num(abs(ia('reservas')))}% {mas_menos(ia('reservas'))} que hace un año. "
                           f"El riesgo país está en <b>{num(v('riesgo_pais'), 0)} puntos básicos</b>."),
        "actividad-y-empleo": (f"La actividad (EMAE desestacionalizado) de {mes_txt(fecha('emae_desest'), 'M')} "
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
        ids = [sid for sid, m in meta.items() if m["seccion"] == s["nombre"] and sid in cat]
        orden_sub = [t["slug"] for t in s["subtemas"]]
        ids.sort(key=lambda x: orden_sub.index(meta[x]["subtema"]) if meta[x]["subtema"] in orden_sub else 99)
        if slug == "tipo-de-cambio":
            ids += list(BRECHAS)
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
            ("ons", "Obligaciones negociables", "Deuda en dólares de empresas argentinas: las más negociadas en BYMA.")):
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

    estado = con.execute("SELECT estado, count(*) FROM estado GROUP BY 1").fetchall()
    al_dia = sum(n for e, n in estado if e == "ok")
    total = sum(n for _, n in estado)
    ult = con.execute("SELECT max(run_ts) FROM corridas").fetchone()[0]
    ahora = datetime.now(AR)
    portal = {
        "generado": ahora.strftime("%Y-%m-%d %H:%M"),
        "fecha_txt": f"{DIAS[ahora.weekday()]} {ahora.day} de {MESES[ahora.month - 1]} de {ahora.year}",
        "actualizado": (ult.replace(tzinfo=timezone.utc).astimezone(AR).strftime("%d/%m/%Y %H:%M") if ult else ""),
        "estado": {"al_dia": al_dia, "total": total},
        "heroes": ["tc_mayorista", "inflacion_mensual", "riesgo_pais", "reservas"],
        "ticker": ["tc_mayorista", "dolar_mep", "dolar_ccl", "dolar_blue", "riesgo_pais", "tamar"],
        "secciones": secciones,
        "mercados": grupos_merc,
        "letras": letras,
        "series": meta,
    }
    datos_js = json.dumps(portal, ensure_ascii=False, separators=(",", ":"))
    for origen, destino in (("plantilla.html", "index.html"), ("serie.html", "serie.html"), ("mercados.html", "mercados.html")):
        html = (ROOT / "web" / origen).read_text(encoding="utf-8").replace("/*__PORTAL__*/null", datos_js)
        (salida / destino).write_text(html, encoding="utf-8")
    for estatico in ("estilos.css", "comun.js"):
        shutil.copy(ROOT / "web" / estatico, salida / estatico)
    (salida / ".nojekyll").write_text("")
    con.close()
    print(f"Sitio generado en {salida}: {len(datos)} series, {len(secciones)} temas")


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
