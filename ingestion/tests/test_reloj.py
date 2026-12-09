from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from ingestion.domain.replay_clock import RelojReplay, tramo_a_publicar

UTC = timezone.utc
ZONA = ZoneInfo("America/Bogota")
INICIO = datetime(2026, 3, 19, 5, 0, tzinfo=ZONA).astimezone(UTC)
FIN = datetime(2026, 3, 19, 23, 0, tzinfo=ZONA).astimezone(UTC)


def test_alineado_conserva_la_hora_del_dia():
    ahora = datetime(2026, 12, 9, 7, 30, tzinfo=ZONA).astimezone(UTC)
    r = RelojReplay.alineado(INICIO, FIN, ahora, ZONA)
    # A las 07:30 de hoy se debe haber publicado hasta las 07:30 del 19 de marzo.
    assert r.cursor_objetivo(ahora) == datetime(2026, 3, 19, 7, 30, tzinfo=ZONA)
    # Un registro de las 07:10 del 19 de marzo se publica como de las 07:10 de hoy.
    assert r.a_simulado(datetime(2026, 3, 19, 7, 10, tzinfo=ZONA)) == datetime(2026, 12, 9, 7, 10,
                                                                               tzinfo=ZONA)


def test_alineado_antes_de_la_ventana_no_publica_nada():
    ahora = datetime(2026, 12, 9, 4, 0, tzinfo=ZONA).astimezone(UTC)
    r = RelojReplay.alineado(INICIO, FIN, ahora, ZONA)
    assert r.cursor_objetivo(ahora) == INICIO


def test_acelerado_avanza_n_veces_mas_rapido():
    ancla = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
    r = RelojReplay.acelerado(INICIO, FIN, ancla, velocidad=10)
    assert r.cursor_objetivo(ancla + timedelta(minutes=6)) == INICIO + timedelta(hours=1)
    assert r.a_simulado(INICIO + timedelta(hours=1)) == ancla + timedelta(minutes=6)
    with pytest.raises(ValueError):
        RelojReplay.acelerado(INICIO, FIN, ancla, velocidad=0)


def test_tramo_salta_si_el_atraso_supera_el_maximo():
    cursor = INICIO
    objetivo = INICIO + timedelta(hours=3)
    desde, hasta, salto = tramo_a_publicar(cursor, objetivo, timedelta(minutes=10))
    assert salto and hasta == objetivo and desde == objetivo - timedelta(minutes=10)
    desde, hasta, salto = tramo_a_publicar(cursor, INICIO + timedelta(minutes=1), timedelta(minutes=10))
    assert not salto and desde == cursor
