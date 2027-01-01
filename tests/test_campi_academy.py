"""Le luci di Virgilio: la pagina riceve le operazioni mancanti, nell'ordine giusto e solo per l'allievo Academy."""
import json
import re

import academy_campi
from conftest import accedi
from models import Prenotazione
from spazi import nello_spazio
from test_settimana import Allievo


def _campi(c, url):
    m = re.search(r'<script type="application/json" id="campi-academy">(.*?)</script>', c.get(url).data.decode(), re.S)
    return json.loads(m.group(1)) if m else None


def test_luci_seguono_il_lavoro_a01(app):
    from academy_parte_a import caso
    a = Allievo(app, 'academy_tenuta', 'luce-a', parte_a=False)
    assert _campi(a.c, '/academy/parte-a') == []
    a.bene('/academy/parte-a/prepara')
    primo = _campi(a.c, '/academy/parte-a')
    assert primo[0]['p'] == '/prenotazioni/nuova' and primo == _campi(a.c, '/prenotazioni/nuova')
    assert {v['s'].split('name="')[-1][:-2] for v in primo[0]['v'] if 'name=' in v['s']} >= {'arrivo', 'partenza', 'cognome', 'rif_canale'}
    with nello_spazio(a.sid):
        f = caso()['a01']
    a.bene('/prenotazioni/nuova', **{k: v for k, v in f.items() if k != 'rif'}, rif_canale=f['rif'], stato='preventivo')
    with nello_spazio(a.sid):
        pid = Prenotazione.query.filter_by(rif_canale=f['rif']).one().id
    (g,) = _campi(a.c, f'/prenotazioni/{pid}')
    assert g['p'] == f'/prenotazioni/{pid}' and 'Conferma' in g['v'][0]['t']
    a.scheda(pid, azione='conferma')
    assert _campi(a.c, '/academy/parte-a') == []          # niente più da fare: si accende Verifica


def test_luci_settimana_e_risposte_non_svelate(app):
    a = Allievo(app, 'academy_tenuta', 'luce-s')
    a.bene('/academy/settimana/prepara')
    gruppi = _campi(a.c, '/oggi')
    assert gruppi[0]['p'] == academy_campi.CASSA and len(gruppi) >= 4
    assert all(v.get('a') != '' or v.get('k') for g in gruppi for v in g['v'])


def test_luci_spente_fuori_dall_academy(app, client):
    assert _campi(client, '/oggi') is None
    Allievo(app, 'academy_tenuta', 'luce-d')
    assert _campi(accedi(app.test_client()), '/docente') is None


def test_calcoli_della_parte_c_non_suggeriti():
    """Nei documenti C04 e C05 gli importi da calcolare si illuminano senza dire il risultato."""
    sorgente = open(academy_campi.__file__, encoding='utf-8').read()
    for frase in ('Calcola l’IVA.', 'Imponibile più IVA.'):
        assert f"'{frase}')" in sorgente
    assert '3.96' not in sorgente and '21.96' not in sorgente
