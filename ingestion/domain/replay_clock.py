"""
Reloj de reproduccion: traduce entre el tiempo de la fuente (historico) y el tiempo simulado.

La seccion 6.3 pide simular el paso del tiempo y no publicar todo el archivo de una vez como
si fueran posiciones actuales. Dos modos:

- ALINEADO (velocidad 1): el historico se corre un numero entero de dias para que caiga en la
  fecha de hoy a la misma hora. Un bus que paso a las 07:10 del 19 de marzo aparece a las
  07:10 de hoy. Mantiene la coherencia con el horario del GTFS (frecuencias por hora del dia).
- ACELERADO (velocidad != 1): el inicio de la ventana se ancla al instante del primer tick y
  el historico avanza `velocidad` veces mas rapido. Util para demostraciones; la hora del dia
  ya no coincide con el GTFS.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo


@dataclass(frozen=True)
class RelojReplay:
    inicio_fuente: datetime      # inicio de la ventana del historico (UTC)
    fin_fuente: datetime         # fin de la ventana del historico (UTC)
    ancla_simulada: datetime     # instante simulado que corresponde a inicio_fuente (UTC)
    velocidad: float = 1.0

    @classmethod
    def alineado(cls, inicio_fuente: datetime, fin_fuente: datetime, ahora: datetime,
                 zona: tzinfo) -> RelojReplay:
        """Corre el historico a la fecha local de `ahora`, conservando la hora del dia."""
        dias = (ahora.astimezone(zona).date() - inicio_fuente.astimezone(zona).date()).days
        return cls(inicio_fuente, fin_fuente, inicio_fuente + timedelta(days=dias), 1.0)

    @classmethod
    def acelerado(cls, inicio_fuente: datetime, fin_fuente: datetime, ancla: datetime,
                  velocidad: float) -> RelojReplay:
        if velocidad <= 0:
            raise ValueError("La velocidad debe ser positiva")
        return cls(inicio_fuente, fin_fuente, ancla, velocidad)

    def a_fuente(self, simulado: datetime) -> datetime:
        """Instante de la fuente que corresponde a un instante simulado."""
        return self.inicio_fuente + (simulado - self.ancla_simulada) * self.velocidad

    def a_simulado(self, fuente: datetime) -> datetime:
        """Instante simulado en que se publica un registro de la fuente."""
        return self.ancla_simulada + (fuente - self.inicio_fuente) / self.velocidad

    def cursor_objetivo(self, ahora: datetime) -> datetime:
        """Hasta donde de la fuente se debe haber publicado en `ahora` (acotado a la ventana)."""
        return max(self.inicio_fuente, min(self.fin_fuente, self.a_fuente(ahora)))


def tramo_a_publicar(cursor: datetime, objetivo: datetime, max_atraso: timedelta
                     ) -> tuple[datetime, datetime, bool]:
    """Ventana (desde, hasta] de la fuente a publicar en este tick.

    Si el atraso supera `max_atraso` (p. ej. el laboratorio estuvo apagado), se salta hacia
    adelante: publicar horas de posiciones viejas de golpe falsearia el estado actual.
    Devuelve (desde, hasta, salto).
    """
    if objetivo - cursor > max_atraso:
        return objetivo - max_atraso, objetivo, True
    return cursor, objetivo, False
