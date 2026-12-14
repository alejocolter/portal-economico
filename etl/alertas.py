"""Alertas y resumen semanal por Telegram.

Lee las reglas de catalog/alertas.yaml, compara con lo que ya avisó (tabla alertas_estado en la
base) y manda los mensajes con un bot de Telegram. Necesita dos secretos del repositorio:
TELEGRAM_TOKEN (el token que da @BotFather) y TELEGRAM_CHAT (uno o más destinos separados por
comas: el id de un chat o el @nombre de un canal donde el bot sea administrador).
Sin esos secretos no manda nada y sólo muestra en el registro lo que habría enviado.

Uso:  python -m etl.alertas            (evalúa y envía)
      python -m etl.alertas --prueba   (muestra los mensajes sin enviar ni guardar estado)
"""
from __future__ import annotations

import argparse
import os
from datetime import date, datetime, timedelta, timezone

import duckdb
import requests
import yaml

from .common import DB_PATH, ROOT, cargar_catalogo, log

AR = timezone(timedelta(hours=-3))
SITIO = "https://alejocolter.github.io/portal-economico/"
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def fmt(v: float, d: int = 2) -> str:
    return f"{v:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fecha_txt(f: date, frec: str) -> str:
    if frec == "M":
        return f"{MESES[f.month - 1]} de {f.year}"
    if frec == "T":
        return f"{['primer', 'segundo', 'tercer', 'cuarto'][(f.month - 1) // 3]} trimestre de {f.year}"
    return f.strftime("%d/%m/%Y")


def unidad_corta(u: str) -> str:
    if u.startswith("ARS por USD"):
        return "$"
    return {"Puntos básicos": "pb", "Millones de USD": "M US$", "USD por tonelada": "US$/tn", "USD por barril": "US$/barril"}.get(u, u)


def valor_txt(v: float, u: str) -> str:
    uc = unidad_corta(u)
    if uc == "$":
        return f"${fmt(v)}"
    if u.startswith("%"):
        return f"{fmt(v, 1)}%"
    if uc == "pb":
        return f"{fmt(v, 0)} pb"
    return f"{fmt(v, 0 if abs(v) >= 1000 else 2)} {uc}"


def ultimos(con, sid: str, n: int = 2):
    return con.execute("SELECT fecha, valor FROM observaciones WHERE serie_id = ? ORDER BY fecha DESC LIMIT ?", [sid, n]).fetchall()


def evaluar(con, reglas: list, cat: dict, estado: dict) -> tuple[list[str], dict]:
    msgs, nuevo = [], {}
    for r in reglas:
        sid, tipo = r["serie"], r["tipo"]
        s = cat.get(sid)
        obs = ultimos(con, sid)
        if not s or not obs:
            continue
        (f1, v1), prev = obs[0], (obs[1] if len(obs) > 1 else None)
        url = f"{SITIO}serie.html?id={sid}"
        clave = f"{tipo}:{sid}"
        if tipo == "nuevo_dato":
            if estado.get(clave) != str(f1):
                if clave in estado:  # la primera vez sólo registra, para no mandar todo de golpe
                    var = ""
                    if prev:
                        d = v1 - prev[1]
                        var = f" ({'+' if d >= 0 else ''}{fmt(d, 1)} pp contra el dato anterior)" if s.unidad.startswith("%") else \
                              f" ({'+' if v1 >= prev[1] else ''}{fmt((v1 / prev[1] - 1) * 100, 1)}% contra el dato anterior)"
                    msgs.append(f"🆕 <b>{s.nombre}</b>: {valor_txt(v1, s.unidad)} en {fecha_txt(f1, s.frecuencia)}{var}.\n<a href=\"{url}\">Ver la serie</a>")
                nuevo[clave] = str(f1)
        elif tipo == "cruce" and prev:
            niveles = sorted(r["niveles"])
            lado = sum(1 for n in niveles if v1 >= n)
            ant = estado.get(clave)
            if ant is not None and int(ant) != lado:
                sube = lado > int(ant)
                nivel = niveles[lado - 1] if sube else niveles[lado]
                msgs.append(f"{'📈' if sube else '📉'} <b>{s.nombre}</b> {'superó' if sube else 'perforó'} {valor_txt(nivel, s.unidad)}: "
                            f"está en {valor_txt(v1, s.unidad)} ({fecha_txt(f1, s.frecuencia)}).\n<a href=\"{url}\">Ver la serie</a>")
            nuevo[clave] = str(lado)
        elif tipo == "salto" and prev and prev[1]:
            cambio = (v1 / prev[1] - 1) * 100
            if abs(cambio) >= r["umbral"] and estado.get(clave) != str(f1):
                msgs.append(f"⚡ <b>{s.nombre}</b> {'subió' if cambio > 0 else 'bajó'} {fmt(abs(cambio), 1)}% "
                            f"({valor_txt(prev[1], s.unidad)} → {valor_txt(v1, s.unidad)}, {fecha_txt(f1, s.frecuencia)}).\n<a href=\"{url}\">Ver la serie</a>")
                nuevo[clave] = str(f1)
    return msgs, nuevo


def resumen(con, series: list, cat: dict) -> str:
    hoy = datetime.now(AR).date()
    filas = []
    for sid in series:
        s = cat.get(sid)
        if not s:
            continue
        obs = con.execute("SELECT fecha, valor FROM observaciones WHERE serie_id = ? AND fecha >= ? ORDER BY fecha",
                          [sid, hoy - timedelta(days=12)]).fetchall()
        if not obs:
            continue
        ult = obs[-1]
        base = [o for o in obs if o[0] <= ult[0] - timedelta(days=7)]
        var = ""
        if base:
            b = base[-1][1]
            var = f" ({'+' if ult[1] - b >= 0 else ''}{fmt(ult[1] - b, 0)} pb)" if s.unidad == "Puntos básicos" else \
                  (f" ({'+' if ult[1] - b >= 0 else ''}{fmt(ult[1] - b, 2)} pp)" if s.unidad.startswith("%") else
                   f" ({'+' if ult[1] >= b else ''}{fmt((ult[1] / b - 1) * 100, 1)}%)")
        filas.append(f"• {s.nombre}: <b>{valor_txt(ult[1], s.unidad)}</b>{var}")
    limite = (hoy - timedelta(days=7)).isoformat()
    nuevos = []
    for clave, valor in con.execute("SELECT clave, valor FROM alertas_estado WHERE clave LIKE 'visto:%'").fetchall():
        sid = clave[6:]
        f, visto = valor.split("|")
        if visto >= limite and visto != "inicial" and sid in cat:
            nuevos.append(f"• {cat[sid].nombre}: {fecha_txt(date.fromisoformat(f), cat[sid].frecuencia)}")
    txt = f"📊 <b>La semana en datos</b> · {hoy.strftime('%d/%m/%Y')}\n\nVariación en los últimos 7 días:\n" + "\n".join(filas)
    if nuevos:
        txt += "\n\nDatos nuevos de la semana:\n" + "\n".join(nuevos)
    return txt + f"\n\n<a href=\"{SITIO}\">Abrir Colter Económico</a>"


def _tiene(con, tabla: str, col: str) -> bool:
    try:
        return col in [c[0] for c in con.execute(f"DESCRIBE {tabla}").fetchall()]
    except Exception:  # noqa: BLE001
        return False


def enviar(token: str, chats: list[str], texto: str) -> None:
    for chat in chats:
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          json={"chat_id": chat, "text": texto, "parse_mode": "HTML", "disable_web_page_preview": True}, timeout=30)
        if not r.ok:
            log.error("Telegram rechazó el mensaje para %s: %s", chat, r.text[:200])


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prueba", action="store_true", help="mostrar los mensajes sin enviar ni guardar estado")
    ap.add_argument("--resumen", action="store_true", help="forzar el resumen semanal")
    args = ap.parse_args(argv)
    import logging
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    conf = yaml.safe_load((ROOT / "catalog" / "alertas.yaml").read_text(encoding="utf-8"))
    cat = {s.id: s for s in cargar_catalogo()}
    con = duckdb.connect(str(DB_PATH))
    con.execute("CREATE TABLE IF NOT EXISTS alertas_estado (clave VARCHAR PRIMARY KEY, valor VARCHAR)")
    estado = dict(con.execute("SELECT clave, valor FROM alertas_estado").fetchall())
    msgs, nuevo = evaluar(con, conf["alertas"], cat, estado)
    # Registro de cuándo apareció el último dato de cada serie mensual o trimestral (para el resumen)
    hoy_txt = datetime.now(AR).date().isoformat()
    for sid, f in con.execute("SELECT serie_id, max(fecha) FROM observaciones GROUP BY 1").fetchall():
        if sid in cat and cat[sid].frecuencia in ("M", "T"):
            previo = estado.get(f"visto:{sid}")
            if previo is None:
                nuevo[f"visto:{sid}"] = f"{f}|inicial"
            elif previo.split("|")[0] != str(f):
                nuevo[f"visto:{sid}"] = f"{f}|{hoy_txt}"
    for k, v in nuevo.items():
        if k.startswith("visto:"):
            con.execute("INSERT OR REPLACE INTO alertas_estado VALUES (?, ?)", [k, v]) if not args.prueba else None
    ahora = datetime.now(AR)
    semana = ahora.strftime("%G-%V")
    if args.resumen or (ahora.weekday() == 0 and estado.get("resumen") != semana and ahora.hour >= 7):
        msgs.append(resumen(con, conf["resumen_semanal"]["series"], cat))
        nuevo["resumen"] = semana
    token, chats = os.environ.get("TELEGRAM_TOKEN", ""), [c.strip() for c in os.environ.get("TELEGRAM_CHAT", "").split(",") if c.strip()]
    for m in msgs:
        log.info("ALERTA: %s", m.replace("\n", " "))
    if args.prueba:
        print("\n\n".join(msgs) or "(sin alertas)")
        con.close()
        return
    if token and chats:
        for m in msgs:
            enviar(token, chats, m)
    elif msgs:
        log.info("Sin TELEGRAM_TOKEN/TELEGRAM_CHAT: no se envió nada.")
    for k, v in nuevo.items():
        con.execute("INSERT OR REPLACE INTO alertas_estado VALUES (?, ?)", [k, v])
    con.execute("CHECKPOINT")
    con.close()


if __name__ == "__main__":
    main()
