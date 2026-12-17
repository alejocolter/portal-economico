"""Fotos diarias de listas de instrumentos que cambian seguido (no son series fijas).

Las letras del Tesoro (LECAP, BONCAP y similares) se emiten y vencen todos los meses, así
que no tiene sentido darlas de alta una por una en el catálogo. En cada corrida se guarda
la lista completa del día, con precio y tasas, tal como la publica ArgentinaDatos
(api.argentinadatos.com/v1/finanzas/letras, que toma los precios de BYMA). Queda una foto
por día, así que con el tiempo también se arma la historia de la curva.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

from .common import Http, log

AR = timezone(timedelta(hours=-3))
def _letras(http: Http):
    d = http.get_json("https://api.argentinadatos.com/v1/finanzas/letras")
    filas = d.get("letras", d) if isinstance(d, dict) else d
    return filas, (d.get("fechaActualizacion", "") if isinstance(d, dict) else "")


def _futuros_dolar(http: Http):
    """Precios de ajuste de todos los contratos de futuro de dólar de la última rueda (A3)."""
    from .sources.a3 import cierres, vencimiento_dlr
    hoy = datetime.now(AR).date()
    filas = [f for f in cierres(http, "Monedas", hoy - timedelta(days=10), hoy, "DLR") if len(f["symbol"]) == 9]
    if not filas:
        return [], ""
    ult = max(f["dateTime"][:10] for f in filas)
    out = [{"t": f["symbol"], "vto": vencimiento_dlr(f["symbol"]).isoformat(), "precio": f["settlement"], "var": f.get("changePercent"),
            "tna": f.get("impliedRate"), "vol": f.get("volume"), "oi": f.get("openInterest")}
           for f in filas if f["dateTime"][:10] == ult and f["settlement"]]
    return sorted(out, key=lambda x: x["vto"]), ult


def actualizar(con, http: Http, rem=None) -> None:
    con.execute("""CREATE TABLE IF NOT EXISTS instantaneas (
        clave VARCHAR, fecha DATE, actualizado VARCHAR, contenido VARCHAR, PRIMARY KEY (clave, fecha))""")
    from . import noticias
    fuentes = {"letras": lambda: _letras(http), "futuros_dolar": lambda: _futuros_dolar(http),
               "noticias": lambda: (noticias.armar(http)[0], datetime.now(AR).strftime("%Y-%m-%d %H:%M"))}
    if rem is not None:
        fuentes["rem_sendero"] = lambda: (rem.sendero(), "")
    for clave, fn in fuentes.items():
        try:
            filas, act = fn()
            if not filas:
                raise RuntimeError("lista vacía")
            hoy = datetime.now(AR).date()
            con.execute("DELETE FROM instantaneas WHERE clave = ? AND fecha = ?", [clave, hoy])
            con.execute("INSERT INTO instantaneas VALUES (?, ?, ?, ?)", [clave, hoy, act, json.dumps(filas, ensure_ascii=False)])
            log.info("instantánea %-13s ok   %d elementos", clave, len(filas))
        except Exception as e:  # noqa: BLE001
            log.error("instantánea %-13s ERROR %s", clave, e)


def ultima(con, clave: str) -> tuple[date | None, str, list]:
    try:
        r = con.execute("SELECT fecha, actualizado, contenido FROM instantaneas WHERE clave = ? ORDER BY fecha DESC LIMIT 1",
                        [clave]).fetchone()
    except Exception:  # noqa: BLE001 - base sin la tabla todavía
        return None, "", []
    return (r[0], r[1], json.loads(r[2])) if r else (None, "", [])
