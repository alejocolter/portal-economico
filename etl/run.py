"""Corrida del ETL: actualiza todas las series del catálogo.

Uso:
    python -m etl.run                 # actualización incremental
    python -m etl.run --completo      # recarga toda la historia
    python -m etl.run --solo uva cer  # solo algunas series

Cada serie se procesa por separado: si una fuente falla, el resto sigue y el
error queda registrado en la tabla `corridas` (visible en el panel de estado).
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import datetime, timedelta, timezone

from . import db, instantaneas
from .common import Http, cargar_catalogo
from .sources.argentinadatos import ArgentinaDatos
from .sources.bcra import BCRA
from .sources.datos_gob import DatosGob
from .sources.byma import Byma, BymaEspecie
from .sources.medios import CronistaIndice, Medios
from .sources.a3 import A3
from .sources.rem import Rem
from .sources.yahoo import Yahoo
from .sources.bcra_itcrm import BcraItcrm
from .sources.csv_dist import CsvDist
from .sources.indec_eph import IndecEph
from .sources.indec_ipc import IndecEmae, IndecIpc, IndecSalarios
from .sources.internacional import BCB, Fred, NYFed, TesoroEEUU

# Cuántos días hacia atrás se vuelve a pedir en cada corrida incremental,
# para capturar datos revisados o cargados con demora por la fuente.
RELECTURA_DIAS = {"D": 45, "M": 400, "T": 800, "A": 3000}

log = logging.getLogger("portal")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--completo", action="store_true", help="recargar toda la historia")
    ap.add_argument("--solo", nargs="*", help="ids de series a actualizar")
    ap.add_argument("--categoria", nargs="*", help="actualizar también todas las series de estas categorías")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    series = cargar_catalogo()
    if args.solo or args.categoria:
        series_run = [s for s in series if s.id in set(args.solo or []) or s.categoria in set(args.categoria or [])]
    else:
        series_run = series

    http = Http()
    conectores = {"bcra": BCRA(http), "datos_gob": DatosGob(http), "argentinadatos": ArgentinaDatos(http),
                  "medios": Medios(Http()), "byma": Byma(Http()),
                  "byma_especie": BymaEspecie(Http()), "cronista_indice": CronistaIndice(Http()),
                  "a3": A3(Http()), "rem": Rem(Http()), "yahoo": Yahoo(Http()),
                  "bcra_itcrm": BcraItcrm(Http()), "csv_dist": CsvDist(Http()), "indec_eph": IndecEph(Http()), "indec_ipc": IndecIpc(Http()), "indec_salarios": IndecSalarios(Http()), "indec_emae": IndecEmae(Http()),
                  "tesoro_eeuu": TesoroEEUU(Http()), "nyfed": NYFed(Http()), "fred": Fred(Http()), "bcb": BCB(Http())}

    con = db.conectar()
    # Limpieza: ningún dato diario puede tener fecha posterior a hoy en Argentina
    # (antes, una corrida nocturna fechaba el cierre en el día siguiente por usar la hora UTC)
    from .common import hoy_ar, rueda_abierta
    borradas = con.execute("""DELETE FROM observaciones WHERE fecha > ? AND serie_id IN
        (SELECT id FROM series_meta WHERE frecuencia = 'D') AND serie_id NOT LIKE 'fut_%'""", [hoy_ar()]).fetchall()
    # Antes de que abra la rueda no puede haber precio de BYMA fechado hoy (sería el cierre anterior repetido)
    if not rueda_abierta():
        con.execute("""DELETE FROM observaciones WHERE fecha = ? AND serie_id IN
            (SELECT id FROM series_meta WHERE fuente IN ('byma', 'byma_especie'))""", [hoy_ar()])
    # Si una serie cambió de fuente, se borra su historia para recargarla entera
    # (también si se sube el número `recarga` de una serie en el catálogo)
    previas = dict(con.execute("SELECT id, fuente || ':' || fuente_id FROM series_meta").fetchall())
    for s in series_run:
        antes = previas.get(s.id)
        if antes and antes != s.clave_fuente:
            log.info("%s cambió de fuente (%s -> %s): se recarga toda la historia", s.id, antes, s.clave_fuente)
            con.execute("DELETE FROM observaciones WHERE serie_id = ? OR serie_id LIKE ?", [s.id, f"{s.id}__%"])
    db.sincronizar_meta(con, series, solo={s.id for s in series_run} if (args.solo or args.categoria) else None)
    run_ts = datetime.now(timezone.utc).replace(tzinfo=None)
    errores = 0

    for s in series_run:
        t0 = time.monotonic()
        try:
            fuente = conectores[s.fuente]
            problema = fuente.verificar(s)
            if problema:
                raise RuntimeError(problema)
            previa = None if args.completo else db.ultima_fecha(con, s.id)
            desde = previa - timedelta(days=RELECTURA_DIAS[s.frecuencia]) if previa else None
            df = fuente.datos(s, desde)
            if df.empty and previa is None:
                raise RuntimeError("la fuente no devolvió datos")
            # Columnas extra (p. ej. cada medio en los dólares paralelos) -> series auxiliares
            for col in [c for c in df.columns if c not in ("fecha", "valor")]:
                db.upsert(con, f"{s.id}__{col}", df[["fecha", col]].rename(columns={col: "valor"}).dropna())
            nuevas = db.upsert(con, s.id, df[["fecha", "valor"]].dropna())
            ultima = db.ultima_fecha(con, s.id)
            aviso = df.attrs.get("advertencia", "")
            demora = time.monotonic() - t0
            nota = (aviso + " " if aviso else "") + (f"(tardó {demora:.0f} s)" if demora > 20 else "")
            db.registrar(con, run_ts, s.id, "parcial" if aviso else "ok", len(df), nuevas, ultima, nota.strip())
            log.info("%-24s %s recibidas=%5d nuevas=%5d última=%s %s", s.id, "PARCIAL" if aviso else "ok  ",
                     len(df), nuevas, ultima, aviso)
        except Exception as e:  # noqa: BLE001 - queremos seguir con las demás
            errores += 1
            db.registrar(con, run_ts, s.id, "error", mensaje=str(e))
            log.error("%-24s ERROR %s", s.id, e)

    if not args.solo or "Mercados" in (args.categoria or []):
        instantaneas.actualizar(con, http, rem=conectores["rem"] if not args.solo and not args.categoria else None)
    con.execute("CHECKPOINT")
    con.close()
    log.info("Corrida terminada: %d series, %d con error", len(series_run), errores)
    # Solo se considera fallida la corrida si no se pudo actualizar nada
    return 2 if errores == len(series_run) else 0


if __name__ == "__main__":
    sys.exit(main())
