"""Flujos de fondos y rendimientos de los bonos soberanos en dólares (canje 2020).

Los bonos Globales (GD, ley Nueva York) y Bonares (AL/AE, ley argentina) emitidos en la
reestructuración de septiembre de 2020 pagan cupones semestrales el 9 de enero y el 9 de
julio, con tasas que suben por tramos (step-up) y amortizaciones semestrales iguales. Las
condiciones están en los prospectos de canje (Decreto 676/2020 y Resolución conjunta 2020).

Precios: BYMA cotiza estos bonos por cada 100 de valor nominal original, en precio limpio
(sin intereses corridos). Para el rendimiento se suma el interés corrido a la fecha de
liquidación (24 hs hábiles) y se calcula la TIR efectiva anual de los flujos remanentes.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

# Tramos de cupón: (desde el pago de, tasa anual). La tasa vale para el período que empieza
# en esa fecha. Amortización: (primer pago, cantidad de cuotas semestrales iguales, % por cuota).
CONDICIONES = {
    "29": {"vto": date(2029, 7, 9), "cupon": [(date(2020, 9, 4), 1.0)],
           "amort": [(date(2025, 1, 9), 10, 10.0)]},
    "30": {"vto": date(2030, 7, 9),
           "cupon": [(date(2020, 9, 4), 0.125), (date(2021, 7, 9), 0.5), (date(2023, 7, 9), 0.75), (date(2027, 7, 9), 1.75)],
           "amort": [(date(2024, 7, 9), 1, 4.0), (date(2025, 1, 9), 12, 8.0)]},
    "35": {"vto": date(2035, 7, 9),
           "cupon": [(date(2020, 9, 4), 0.125), (date(2021, 7, 9), 1.125), (date(2022, 7, 9), 1.5), (date(2023, 7, 9), 3.625),
                     (date(2024, 7, 9), 4.125), (date(2027, 7, 9), 4.75), (date(2028, 7, 9), 5.0)],
           "amort": [(date(2031, 1, 9), 10, 10.0)]},
    "38": {"vto": date(2038, 1, 9),
           "cupon": [(date(2020, 9, 4), 0.125), (date(2021, 7, 9), 2.0), (date(2022, 7, 9), 3.875), (date(2023, 7, 9), 4.25),
                     (date(2024, 7, 9), 5.0)],
           "amort": [(date(2027, 7, 9), 22, 100 / 22)]},
    "41": {"vto": date(2041, 7, 9),
           "cupon": [(date(2020, 9, 4), 0.125), (date(2021, 7, 9), 2.5), (date(2022, 7, 9), 3.5), (date(2029, 7, 9), 4.875)],
           "amort": [(date(2028, 1, 9), 28, 100 / 28)]},
    "46": {"vto": date(2046, 7, 9),
           "cupon": [(date(2020, 9, 4), 0.125), (date(2021, 7, 9), 1.125), (date(2022, 7, 9), 1.5), (date(2023, 7, 9), 3.625),
                     (date(2024, 7, 9), 4.125), (date(2027, 7, 9), 4.375), (date(2028, 7, 9), 5.0)],
           "amort": [(date(2025, 1, 9), 44, 100 / 44)]},
}


def plazo(ticker: str) -> str | None:
    """'GD30D' -> '30', 'AE38D' -> '38'."""
    t = ticker.rstrip("DC") if len(ticker) > 4 else ticker
    return t[2:4] if t[:2] in ("GD", "AL", "AE") and t[2:4] in CONDICIONES else None


@dataclass
class Flujo:
    fecha: date
    interes: float
    amort: float

    @property
    def total(self) -> float:
        return self.interes + self.amort


def _sumar_meses(d: date, meses: int) -> date:
    m = d.month - 1 + meses
    return date(d.year + m // 12, m % 12 + 1, d.day)


def _tasa(cond, inicio: date) -> float:
    t = 0.0
    for desde, tasa in cond["cupon"]:
        if inicio >= desde:
            t = tasa
    return t


def cronograma(p: str) -> list[tuple[date, date, float, float, float]]:
    """(inicio, fin, tasa, residual al inicio, amortización en el fin) para cada período, por 100 VN."""
    cond = CONDICIONES[p]
    amort = {}
    for primera, n, pct in cond["amort"]:
        for k in range(n):
            amort[_sumar_meses(primera, 6 * k)] = pct
    fechas = [date(2021, 7, 9)]
    while fechas[-1] < cond["vto"]:
        fechas.append(_sumar_meses(fechas[-1], 6))
    out, residual, ini = [], 100.0, date(2020, 9, 4)
    for fin in fechas:
        a = min(amort.get(fin, 0.0), residual)
        out.append((ini, fin, _tasa(cond, ini), residual, a))
        residual -= a
        ini = fin
    return out


def _dias30360(a: date, b: date) -> int:
    d1, d2 = min(a.day, 30), b.day
    if d1 == 30 and d2 == 31:
        d2 = 30
    return (b.year - a.year) * 360 + (b.month - a.month) * 30 + (d2 - d1)


def liquidacion(fecha: date) -> date:
    d = fecha + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def analizar(p: str, precio: float, fecha: date) -> dict | None:
    """TIR efectiva anual (%), duration modificada (años), residual, interés corrido y paridad."""
    liq = liquidacion(fecha)
    crono = cronograma(p)
    flujos, corrido, residual = [], 0.0, None
    for ini, fin, tasa, res, am in crono:
        if fin <= liq:
            continue
        interes = res * tasa / 100 * _dias30360(ini, fin) / 360
        flujos.append(Flujo(fin, interes, am))
        if ini <= liq < fin:
            corrido = res * tasa / 100 * _dias30360(ini, liq) / 360
            residual = res
    if not flujos or precio <= 0:
        return None
    sucio = precio + corrido
    t = [(f.fecha - liq).days / 365 for f in flujos]

    def vp(r):
        return sum(f.total / (1 + r) ** ti for f, ti in zip(flujos, t))

    lo, hi = -0.5, 3.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if vp(mid) > sucio:
            lo = mid
        else:
            hi = mid
    r = (lo + hi) / 2
    mac = sum(ti * f.total / (1 + r) ** ti for f, ti in zip(flujos, t)) / vp(r)
    valor_tecnico = residual + corrido
    return {"tir": r * 100, "dm": mac / (1 + r), "corrido": corrido, "residual": residual,
            "paridad": sucio / valor_tecnico * 100, "liquidacion": liq.isoformat(),
            "proximo_pago": flujos[0].fecha.isoformat(), "flujos": [(f.fecha.isoformat(), round(f.interes, 4), round(f.amort, 4)) for f in flujos]}


# ---------------------------------------------------------------- bonos bullet (tasa fija, amortización al vencimiento)
def _restar_meses(d: date, meses: int) -> date:
    import calendar
    m = d.month - 1 - meses
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def analizar_bullet(vto: date, tasa: float, frec_meses: int, precio: float, fecha: date) -> dict | None:
    """Rendimiento de un bono que paga cupón fijo cada `frec_meses` y devuelve el 100% al
    vencimiento. Las fechas de cupón se cuentan hacia atrás desde el vencimiento (aproximación
    usual cuando no se cargan las fechas exactas del prospecto). Precio limpio por 100 VN."""
    liq = liquidacion(fecha)
    if vto <= liq or precio <= 0:
        return None
    fechas = [vto]
    while fechas[-1] > liq:
        fechas.append(_restar_meses(vto, frec_meses * len(fechas)))
    anterior = fechas[-1]
    pagos = sorted(fechas[:-1])
    cupon = 100 * tasa / 100 * frec_meses / 12
    flujos = [Flujo(f, cupon, 100.0 if f == vto else 0.0) for f in pagos]
    corrido = cupon * _dias30360(anterior, liq) / _dias30360(anterior, pagos[0])
    sucio = precio + corrido
    t = [(f.fecha - liq).days / 365 for f in flujos]

    def vp(r):
        return sum(f.total / (1 + r) ** ti for f, ti in zip(flujos, t))

    lo, hi = -0.9, 5.0
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if vp(mid) > sucio else (lo, mid)
    r = (lo + hi) / 2
    mac = sum(ti * f.total / (1 + r) ** ti for f, ti in zip(flujos, t)) / vp(r)
    return {"tir": r * 100, "dm": mac / (1 + r), "corrido": corrido, "residual": 100.0,
            "paridad": sucio / (100 + corrido) * 100, "liquidacion": liq.isoformat(),
            "proximo_pago": pagos[0].isoformat(),
            "flujos": [(f.fecha.isoformat(), round(f.interes, 4), round(f.amort, 4)) for f in flujos]}


def rendimiento(extra: dict, precio: float, fecha: date) -> dict | None:
    """Despacha según el tipo de flujo declarado en el catálogo."""
    try:
        if extra.get("flujo") == "canje2020":
            return analizar(extra["ticker"][2:4], precio, fecha)
        if extra.get("flujo") == "bullet" and extra.get("tasa"):
            return analizar_bullet(date.fromisoformat(str(extra["vence"])), float(extra["tasa"]),
                                   int(extra.get("frec_meses", 6)), precio, fecha)
    except Exception:  # noqa: BLE001
        return None
    return None


def pagos_todos(extra: dict, desde: date = date(2016, 1, 1)) -> list[tuple[str, float, float]]:
    """Todos los pagos del bono (pasados y futuros) por cada 100 VN original: (fecha, interés, amortización).
    Sirve para calcular solos los cupones y amortizaciones que cobró cada usuario según cuándo compró."""
    try:
        if extra.get("flujo") == "canje2020":
            out = []
            for ini, fin, tasa, res, am in cronograma(extra["ticker"][2:4]):
                out.append((fin.isoformat(), round(res * tasa / 100 * _dias30360(ini, fin) / 360, 6), round(am, 6)))
            return out
        if extra.get("flujo") == "bullet" and extra.get("tasa") and extra.get("vence"):
            vto, fm = date.fromisoformat(str(extra["vence"])), int(extra.get("frec_meses", 6))
            cupon = 100 * float(extra["tasa"]) / 100 * fm / 12
            fechas, k = [], 0
            while True:
                f = _restar_meses(vto, fm * k)
                if f < desde:
                    break
                fechas.append(f); k += 1
            return [(f.isoformat(), round(cupon, 6), 100.0 if f == vto else 0.0) for f in sorted(fechas)]
    except Exception:  # noqa: BLE001
        return []
    return []
