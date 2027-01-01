"""La ricerca veloce delle camere per i casi Academy deve dare lo stesso elenco del controllo camera per camera."""
from datetime import timedelta

import pytest

import academy_parte_a as A
import hotel as h
from academy import oggi_lavoro
from piattaforma import crea_spazio
from spazi import nello_spazio


@pytest.mark.parametrize('scenario', ['academy_tenuta', 'academy_logge'])
def test_stesse_camere(app, scenario):
    sp = crea_spazio('Prova', 'formazione', dati=scenario)
    with nello_spazio(sp.id):
        g = oggi_lavoro()
        for inizio, notti, persone in ((0, 1, 1), (0, 3, 3), (-1, 1, 2), (90, 3, 1), (100, 1, 4)):
            dal = g + timedelta(days=inizio)
            al = dal + timedelta(days=notti)
            attese = [c.id for c in h.camere_libere(None, dal, al) if c.tipo.posti_max >= persone
                      and min(h.disponibili_per_notte(c.tipo_id, dal, al).values()) > 0 and not h.restrizioni(c.tipo_id, dal, al)]
            assert [c.id for c in A._camere(dal, al, persone)] == attese
