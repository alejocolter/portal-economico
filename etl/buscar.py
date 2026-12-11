"""Buscador de series para sumar al catálogo.

    python -m etl.buscar "salario real"          # busca en datos.gob.ar y en el BCRA
    python -m etl.buscar "plazo fijo" --bcra      # solo BCRA
"""
from __future__ import annotations

import argparse

from .common import Http
from .sources.bcra import BCRA, _norm


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("texto")
    ap.add_argument("--bcra", action="store_true", help="buscar solo en el BCRA")
    ap.add_argument("--n", type=int, default=15)
    a = ap.parse_args(argv)
    http = Http()

    print(f"\n== BCRA (estadísticas monetarias v4) — '{a.texto}'")
    q = _norm(a.texto)
    hits = [r for r in BCRA(http).listado().values() if q in _norm(r["descripcion"])]
    for r in hits[: a.n]:
        print(f"  fuente_id: {r['idVariable']:<6} | {r['descripcion'][:80]} | {r['periodicidad']} | "
              f"{r['unidadExpresion']} | último: {r['ultFechaInformada']}")

    if a.bcra:
        return
    print(f"\n== datos.gob.ar (series de tiempo) — '{a.texto}'")
    d = http.get_json("https://apis.datos.gob.ar/series/api/search/", {"q": a.texto, "limit": a.n})
    for r in d.get("data", []):
        f = r["field"]
        print(f"  fuente_id: {f['id']:<32} | {f['description'][:70]} | {f['frequency']} | "
              f"hasta: {f.get('time_index_end')}")


if __name__ == "__main__":
    main()
