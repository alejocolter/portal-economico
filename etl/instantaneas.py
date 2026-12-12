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
FUENTES = {"letras": "https://api.argentinadatos.com/v1/finanzas/letras"}


def actualizar(con, http: Http) -> None:
    con.execute("""CREATE TABLE IF NOT EXISTS instantaneas (
        clave VARCHAR, fecha DATE, actualizado VARCHAR, contenido VARCHAR, PRIMARY KEY (clave, fecha))""")
    for clave, url in FUENTES.items():
        try:
            d = http.get_json(url)
            filas = d.get("letras", d) if isinstance(d, dict) else d
            if not filas:
                raise RuntimeError("lista vacía")
            act = d.get("fechaActualizacion", "") if isinstance(d, dict) else ""
            hoy = datetime.now(AR).date()
            con.execute("DELETE FROM instantaneas WHERE clave = ? AND fecha = ?", [clave, hoy])
            con.execute("INSERT INTO instantaneas VALUES (?, ?, ?, ?)", [clave, hoy, act, json.dumps(filas, ensure_ascii=False)])
            log.info("instantánea %-10s ok   %d instrumentos", clave, len(filas))
        except Exception as e:  # noqa: BLE001
            log.error("instantánea %-10s ERROR %s", clave, e)


def ultima(con, clave: str) -> tuple[date | None, str, list]:
    try:
        r = con.execute("SELECT fecha, actualizado, contenido FROM instantaneas WHERE clave = ? ORDER BY fecha DESC LIMIT 1",
                        [clave]).fetchone()
    except Exception:  # noqa: BLE001 - base sin la tabla todavía
        return None, "", []
    return (r[0], r[1], json.loads(r[2])) if r else (None, "", [])
