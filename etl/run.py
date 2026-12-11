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
from datetime import datetime, timedelta, timezone

from . import db
from .common import Http, cargar_catalogo
from .sources.argentinadatos import ArgentinaDatos
from .sources.bcra import BCRA
from .sources.datos_gob import DatosGob

# Cuántos días hacia atrás se vuelve a pedir en cada corrida incremental,
# para capturar datos revisados o cargados con demora por la fuente.
RELECTURA_DIAS = {"D": 45, "M": 400, "T": 800}

log = logging.getLogger("portal")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--completo", action="store_true", help="recargar toda la historia")
    ap.add_argument("--solo", nargs="*", help="ids de series a actualizar")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    series = cargar_catalogo()
    if args.solo:
        series_run = [s for s in series if s.id in set(args.solo)]
    else:
        series_run = series

    http = Http()
    conectores = {"bcra": BCRA(http), "datos_gob": DatosGob(http), "argentinadatos": ArgentinaDatos(http)}

    con = db.conectar()
    db.sincronizar_meta(con, series)
    run_ts = datetime.now(timezone.utc).replace(tzinfo=None)
    errores = 0

    for s in series_run:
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
            nuevas = db.upsert(con, s.id, df)
            ultima = db.ultima_fecha(con, s.id)
            db.registrar(con, run_ts, s.id, "ok", len(df), nuevas, ultima)
            log.info("%-24s ok   recibidas=%5d nuevas=%5d última=%s", s.id, len(df), nuevas, ultima)
        except Exception as e:  # noqa: BLE001 - queremos seguir con las demás
            errores += 1
            db.registrar(con, run_ts, s.id, "error", mensaje=str(e))
            log.error("%-24s ERROR %s", s.id, e)

    con.execute("CHECKPOINT")
    con.close()
    log.info("Corrida terminada: %d series, %d con error", len(series_run), errores)
    # Solo se considera fallida la corrida si no se pudo actualizar nada
    return 2 if errores == len(series_run) else 0


if __name__ == "__main__":
    sys.exit(main())
