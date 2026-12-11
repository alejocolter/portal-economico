"""Esquema y operaciones sobre la base DuckDB."""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from .common import DB_PATH, Serie

ESQUEMA = """
CREATE TABLE IF NOT EXISTS series_meta (
    id VARCHAR PRIMARY KEY,
    nombre VARCHAR, categoria VARCHAR, fuente VARCHAR, fuente_id VARCHAR,
    frecuencia VARCHAR, unidad VARCHAR, descripcion VARCHAR, tolerancia_dias INTEGER
);
CREATE TABLE IF NOT EXISTS observaciones (
    serie_id VARCHAR, fecha DATE, valor DOUBLE,
    PRIMARY KEY (serie_id, fecha)
);
CREATE TABLE IF NOT EXISTS corridas (
    run_ts TIMESTAMP, serie_id VARCHAR, estado VARCHAR,
    filas_recibidas INTEGER, filas_nuevas INTEGER, ultima_fecha DATE, mensaje VARCHAR
);
CREATE OR REPLACE VIEW estado AS
WITH ult AS (
    SELECT serie_id, MAX(fecha) AS ultima_fecha, COUNT(*) AS n_obs, MIN(fecha) AS primera_fecha
    FROM observaciones GROUP BY serie_id
),
ultima_corrida AS (
    SELECT * FROM corridas
    QUALIFY ROW_NUMBER() OVER (PARTITION BY serie_id ORDER BY run_ts DESC) = 1
)
SELECT m.id, m.nombre, m.categoria, m.fuente, m.frecuencia,
       u.primera_fecha, u.ultima_fecha, u.n_obs,
       (current_date - u.ultima_fecha) AS dias_sin_dato,
       m.tolerancia_dias,
       c.run_ts AS ultima_corrida, c.estado AS estado_corrida, c.mensaje,
       CASE
         WHEN c.estado = 'error' THEN 'error'
         WHEN c.estado = 'parcial' THEN 'parcial'
         WHEN u.ultima_fecha IS NULL THEN 'sin datos'
         WHEN (current_date - u.ultima_fecha) > m.tolerancia_dias THEN 'atrasada'
         ELSE 'ok'
       END AS estado
FROM series_meta m
LEFT JOIN ult u ON u.serie_id = m.id
LEFT JOIN ultima_corrida c ON c.serie_id = m.id;
"""


def conectar(path: Path = DB_PATH, read_only: bool = False) -> duckdb.DuckDBPyConnection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path), read_only=read_only)
    if not read_only:
        con.execute(ESQUEMA)
    return con


def sincronizar_meta(con, series: list[Serie], solo: set | None = None) -> None:
    """Actualiza los metadatos. Con `solo`, las demás series conservan su registro previo
    (así un cambio de fuente pendiente se detecta en la próxima corrida completa)."""
    if solo is not None:
        previas = {r[0]: r for r in con.execute("SELECT * FROM series_meta").fetchall()}
    df = pd.DataFrame([{
        "id": s.id, "nombre": s.nombre, "categoria": s.categoria, "fuente": s.fuente,
        "fuente_id": s.fuente_id + (f"#r{s.extra['recarga']}" if s.extra.get("recarga") else ""), "frecuencia": s.frecuencia, "unidad": s.unidad,
        "descripcion": s.descripcion, "tolerancia_dias": s.tolerancia_dias,
    } for s in series])
    if solo is not None:
        for i, sid in enumerate(df["id"]):
            if sid not in solo and sid in previas:
                df.iloc[i] = list(previas[sid])
    con.execute("DELETE FROM series_meta")
    con.execute("INSERT INTO series_meta SELECT * FROM df")


def ultima_fecha(con, serie_id: str):
    r = con.execute("SELECT MAX(fecha) FROM observaciones WHERE serie_id = ?", [serie_id]).fetchone()
    return r[0] if r else None


def upsert(con, serie_id: str, df: pd.DataFrame) -> int:
    """Inserta o reemplaza observaciones. Devuelve cuántas fechas son nuevas."""
    if df.empty:
        return 0
    previa = ultima_fecha(con, serie_id)
    carga = df.assign(serie_id=serie_id)[["serie_id", "fecha", "valor"]]
    con.execute("INSERT OR REPLACE INTO observaciones SELECT * FROM carga")
    if previa is None:
        return len(carga)
    return int((carga["fecha"] > previa).sum())


def registrar(con, run_ts, serie_id, estado, recibidas=0, nuevas=0, ultima=None, mensaje=""):
    con.execute("INSERT INTO corridas VALUES (?, ?, ?, ?, ?, ?, ?)",
                [run_ts, serie_id, estado, recibidas, nuevas, ultima, mensaje[:500]])
