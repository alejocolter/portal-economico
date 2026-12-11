"""Reporte de salud de los datos.

    python -m etl.estado            # imprime el reporte
    python -m etl.estado --md out.md  # además lo guarda en markdown

Sale con código 1 si hay series con error o atrasadas (el workflow lo usa
para abrir un issue de alerta en GitHub).
"""
from __future__ import annotations

import argparse
import sys

from .db import conectar


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", help="ruta donde guardar el reporte en markdown")
    args = ap.parse_args(argv)

    con = conectar(read_only=True)
    df = con.execute("""
        SELECT id, nombre, fuente, ultima_fecha, dias_sin_dato, tolerancia_dias, estado, mensaje
        FROM estado ORDER BY estado <> 'ok' DESC, categoria, id
    """).df()
    con.close()

    problemas = df[df["estado"] != "ok"]
    lineas = [f"# Estado de los datos\n",
              f"Series: {len(df)} · OK: {(df['estado'] == 'ok').sum()} · Con problemas: {len(problemas)}\n"]
    if len(problemas):
        lineas.append("| Serie | Fuente | Último dato | Días sin dato | Estado | Detalle |")
        lineas.append("|---|---|---|---|---|---|")
        for _, r in problemas.iterrows():
            r = r.copy()
            r["ultima_fecha"] = "sin datos" if r["ultima_fecha"] is None or str(r["ultima_fecha"]) == "NaT" \
                else str(r["ultima_fecha"])[:10]
            lineas.append(f"| {r['nombre']} (`{r['id']}`) | {r['fuente']} | {r['ultima_fecha']} | "
                          f"{r['dias_sin_dato']} (tolerancia {r['tolerancia_dias']}) | "
                          f"**{r['estado']}** | {(r['mensaje'] or '').replace('|', '/')} |")
    texto = "\n".join(lineas)
    print(texto)
    if args.md:
        with open(args.md, "w", encoding="utf-8") as f:
            f.write(texto)
    return 1 if len(problemas) else 0


if __name__ == "__main__":
    sys.exit(main())
