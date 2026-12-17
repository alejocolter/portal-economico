"""Noticias para la portada: lee RSS de medios y organismos, filtra, agrupa y puntúa.

Las reglas (medios, temas, palabras, exclusiones) están en catalog/noticias.yaml.
Se guarda el resultado como instantánea "noticias" (solo títulos, medio, hora y enlace).

    python -m etl.noticias          # prueba: imprime el ranking sin tocar la base
"""
from __future__ import annotations

import html
import logging
import math
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import yaml

from .common import ROOT, Http

log = logging.getLogger("noticias")
AR = timezone(timedelta(hours=-3))
MESES = {m: i + 1 for i, m in enumerate(["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
                                         "septiembre", "octubre", "noviembre", "diciembre"])}
VACIAS = set("""a al ante con contra de del desde el en entre hacia hasta la las lo los para por que se sin sobre tras un una unos unas
y o e u es son fue ser sera esta este estos estas ese esa eso como mas pero ya hoy tras ante cual cuales cuando donde quien
the of to in and for on with at by from is are as its an""".split())


def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "")
    return "".join(c for c in s if unicodedata.category(c) != "Mn").lower()


def cfg() -> dict:
    return yaml.safe_load((ROOT / "catalog" / "noticias.yaml").read_text(encoding="utf-8"))


def _patron(palabras: list[str], prefijo: bool = False):
    """Devuelve una función que dice si un título contiene alguna palabra.
    Las siglas en mayúsculas (ON, IPC, FMI) se buscan respetando mayúsculas."""
    palabras = [str(p) for p in palabras]
    fin = "" if prefijo else r"(?![\w])"
    sens = [p for p in palabras if p.isupper() and len(p) <= 5]
    insens = [norm(p) for p in palabras if p not in sens]
    r1 = re.compile(r"(?<![\w])(" + "|".join(map(re.escape, sens)) + r")" + fin) if sens else None
    r2 = re.compile(r"(?<![\w])(" + "|".join(map(re.escape, insens)) + r")" + fin) if insens else None
    return lambda t: bool((r1 and r1.search(t)) or (r2 and r2.search(norm(t))))


def _fecha(txt: str | None):
    if not txt:
        return None
    txt = txt.strip()
    try:
        return parsedate_to_datetime(txt).astimezone(AR)
    except (TypeError, ValueError):
        pass
    try:
        d = datetime.fromisoformat(txt.replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=AR)).astimezone(AR)
    except ValueError:
        return None


def _texto(el, *nombres):
    for n in nombres:
        x = el.find(n)
        if x is not None and (x.text or "").strip():
            return x.text.strip()
        if x is not None and x.get("href"):
            return x.get("href")
    return ""


def leer_rss(http: Http, f: dict) -> list[dict]:
    r = http.s.get(f["url"], timeout=25, headers={"User-Agent": "Mozilla/5.0 (portal-economico)"})
    r.raise_for_status()
    raiz = ET.fromstring(r.content.strip())
    ns = {"a": "http://www.w3.org/2005/Atom"}
    items = raiz.findall(".//item") or raiz.findall(".//a:entry", ns)
    out = []
    for it in items:
        titulo = html.unescape(_texto(it, "title", "a:title") if it.tag == "item" else (it.findtext("a:title", "", ns)))
        link = _texto(it, "link") if it.tag == "item" else (it.find("a:link", ns).get("href") if it.find("a:link", ns) is not None else "")
        fecha = _fecha(_texto(it, "pubDate", "{http://purl.org/dc/elements/1.1/}date") if it.tag == "item"
                       else it.findtext("a:updated", "", ns) or it.findtext("a:published", "", ns))
        medio = f["medio"]
        if f.get("solo_fuente"):  # Google Noticias: quedarse solo con el medio pedido
            fuente = (it.findtext("source") or "").strip()
            if f["solo_fuente"].lower() not in fuente.lower():
                continue
            titulo = re.sub(r"\s+-\s+[^-]+$", "", titulo)
        titulo = re.sub(r"\s+", " ", titulo).strip()
        if titulo and link:
            out.append({"titulo": titulo, "link": link.strip(), "fecha": fecha, "medio": medio})
    return out


def leer_bcra(http: Http, f: dict) -> list[dict]:
    r = http.s.get(f["url"], timeout=25, headers={"User-Agent": "Mozilla/5.0 (portal-economico)"})
    r.raise_for_status()
    out = []
    for art in re.findall(r"<article.*?</article>", r.text, flags=re.S):
        m = re.search(r'class="published">([^<]+)<', art)
        a = re.search(r'<h2 class="entry-title">\s*<a href="([^"]+)">([^<]+)</a>', art)
        if not a:
            continue
        fecha = None
        if m:
            p = norm(m.group(1)).split(" de ")
            try:
                fecha = datetime(int(p[2]), MESES[p[1].strip()], int(p[0]), 12, tzinfo=AR)
            except (KeyError, ValueError, IndexError):
                fecha = None
        out.append({"titulo": html.unescape(a.group(2)).strip(), "link": a.group(1), "fecha": fecha, "medio": f["medio"]})
    return out


def _tokens(t: str) -> set[str]:
    # se recorta a 6 letras para que "inflación"/"inflacionario" o "bonos"/"bono" cuenten igual
    return {w[:6] for w in re.findall(r"[a-z0-9]+", norm(t)) if len(w) > 3 and w not in VACIAS}


def _parecidas(a: set, b: set, idf: dict) -> bool:
    """Dos títulos cuentan lo mismo si comparten palabras poco comunes en el día (peso IDF)."""
    if not a or not b:
        return False
    comun = a & b
    if len(comun) >= 4:
        return True
    pc = sum(idf[t] for t in comun)
    r = pc / min(sum(idf[t] for t in a), sum(idf[t] for t in b))
    return (len(comun) >= 2 and r >= 0.42) or (len(comun) >= 3 and r >= 0.28)


def armar(http: Http, ahora: datetime | None = None, c: dict | None = None) -> tuple[list[dict], dict]:
    c = c or cfg()
    ahora = ahora or datetime.now(AR)
    desde = ahora - timedelta(hours=c["ventana_horas"])
    temas = {k: (v, _patron(v["palabras"])) for k, v in c["temas"].items()}
    excluir = _patron(c["excluir"], prefijo=True)
    req = set(c.get("grupos_internacionales_requieren", []))
    estado, todas = {}, []
    for f in c["fuentes"]:
        try:
            items = leer_bcra(http, f) if f.get("formato") == "bcra" else leer_rss(http, f)
            estado[f["url"]] = len(items)
        except Exception as e:  # noqa: BLE001 - un medio caído no frena al resto
            log.warning("noticias: %s falló: %s", f["medio"], e)
            estado[f["url"]] = f"error: {e}"[:120]
            continue
        for it in items:
            if it["fecha"] is None or it["fecha"] < desde or it["fecha"] > ahora + timedelta(hours=2):
                continue
            if excluir(it["titulo"]):
                continue
            toca = [k for k, (_, ok) in temas.items() if ok(it["titulo"])]
            if f["grupo"] == "internacionales" and not (set(toca) & req):
                continue
            base = sum(temas[k][0]["peso"] for k in toca)
            if base == 0 and f["grupo"] != "oficiales":
                continue
            todas.append({**it, "peso_medio": f["peso"], "grupo": f["grupo"], "temas": [k for k in toca if temas[k][0]["peso"] > 0],
                          "base": max(base, 2.0 if f["grupo"] == "oficiales" else 0), "tok": _tokens(it["titulo"]),
                          "idioma": f.get("idioma", "es")})
    # sacar repetidos exactos (mismo enlace en dos feeds del mismo medio)
    vistos, unicas = set(), []
    for n in sorted(todas, key=lambda x: x["fecha"]):
        clave = n["link"].split("?")[0]
        if clave not in vistos:
            vistos.add(clave)
            unicas.append(n)
    # agrupar: misma noticia contada por varios medios
    df: dict[str, int] = {}
    for n in unicas:
        for t in n["tok"]:
            df[t] = df.get(t, 0) + 1
    idf = {t: math.log((len(unicas) + 1) / d) for t, d in df.items()}
    grupos: list[list[dict]] = []
    for n in sorted(unicas, key=lambda x: -x["base"] * x["peso_medio"]):
        for g in grupos:
            if any(_parecidas(x["tok"], n["tok"], idf) for x in g):
                g.append(n)
                break
        else:
            grupos.append([n])
    salida = []
    for g in grupos:
        cab = max(g, key=lambda x: (x["base"] * x["peso_medio"], -x["fecha"].timestamp()))
        medios = {x["medio"] for x in g}
        reciente = max(x["fecha"] for x in g)
        horas = max((ahora - reciente).total_seconds() / 3600, 0)
        puntaje = (cab["base"] * cab["peso_medio"] + c["bonus_por_medio"] * (len(medios) - 1)) * 0.5 ** (horas / c["vida_media_horas"])
        temas_g = sorted({k for x in g for k in x["temas"]}, key=lambda k: -c["temas"][k]["peso"])
        otros, ya = [], {cab["medio"]}
        for x in sorted(g, key=lambda x: -x["peso_medio"]):
            if x["medio"] not in ya:
                ya.add(x["medio"])
                otros.append({"medio": x["medio"], "link": x["link"]})
        salida.append({"titulo": cab["titulo"], "link": cab["link"], "medio": cab["medio"], "grupo": cab["grupo"],
                       "fecha": cab["fecha"].isoformat(timespec="minutes"), "tema": temas_g[0] if temas_g else "oficial",
                       "temas": temas_g, "otros": otros[:6], "n_medios": len(medios), "idioma": cab["idioma"],
                       "puntaje": round(puntaje, 2)})
    salida.sort(key=lambda x: -x["puntaje"])
    return salida[: c["max_total"]], estado


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    filas, est = armar(Http())
    for u, n in est.items():
        print(f"{str(n):>4}  {u[:90]}")
    print()
    for i, n in enumerate(filas, 1):
        print(f"{i:2} {n['puntaje']:5.2f} [{n['tema'][:5]}] {n['medio'][:14]:14} +{n['n_medios'] - 1} {n['fecha'][11:16]} {n['titulo'][:110]}")
