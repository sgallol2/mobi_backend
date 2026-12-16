"""
Festivos nacionales de Colombia (Ley 51 de 1983, "ley Emiliani").

- Fijos, se celebran el dia que caen: 1 ene, 1 may, 20 jul, 7 ago, 8 dic, 25 dic, y Jueves y
  Viernes Santo.
- Trasladables al lunes siguiente si no caen en lunes: 6 ene, 19 mar, 29 jun, 15 ago, 12 oct,
  1 nov, 11 nov, y los moviles de Pascua: Ascension (Pascua + 39), Corpus Christi (Pascua + 60) y
  Sagrado Corazon (Pascua + 68).

Dos festivos pueden caer el mismo dia (p. ej. 2025-06-30); se devuelve un conjunto de fechas.
"""

from __future__ import annotations

from datetime import date, timedelta


def pascua(anio: int) -> date:
    """Domingo de Pascua (algoritmo anonimo gregoriano)."""
    a = anio % 19
    b, c = divmod(anio, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes, dia = divmod(h + l - 7 * m + 114, 31)
    return date(anio, mes, dia + 1)


def _lunes_siguiente(d: date) -> date:
    return d + timedelta(days=(7 - d.weekday()) % 7)


def festivos(anio: int) -> dict[date, list[str]]:
    p = pascua(anio)
    fijos = {
        date(anio, 1, 1): "Ano Nuevo",
        date(anio, 5, 1): "Dia del Trabajo",
        date(anio, 7, 20): "Independencia",
        date(anio, 8, 7): "Batalla de Boyaca",
        date(anio, 12, 8): "Inmaculada Concepcion",
        date(anio, 12, 25): "Navidad",
        p - timedelta(days=3): "Jueves Santo",
        p - timedelta(days=2): "Viernes Santo",
    }
    trasladables = {
        date(anio, 1, 6): "Reyes Magos",
        date(anio, 3, 19): "San Jose",
        date(anio, 6, 29): "San Pedro y San Pablo",
        date(anio, 8, 15): "Asuncion",
        date(anio, 10, 12): "Dia de la Raza",
        date(anio, 11, 1): "Todos los Santos",
        date(anio, 11, 11): "Independencia de Cartagena",
        p + timedelta(days=39): "Ascension",
        p + timedelta(days=60): "Corpus Christi",
        p + timedelta(days=68): "Sagrado Corazon",
    }
    resultado: dict[date, list[str]] = {}
    for d, nombre in fijos.items():
        resultado.setdefault(d, []).append(nombre)
    for d, nombre in trasladables.items():
        resultado.setdefault(_lunes_siguiente(d), []).append(nombre)
    return dict(sorted(resultado.items()))
