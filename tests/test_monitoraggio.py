"""Avanzamento per il pannello docente centrale: chiave, contenuto, nessun altro spazio."""
import time

from models import Impostazione, db
from spazi import nello_spazio

K = 'chiave-di-prova-monitoraggio-1'


def test_chiave_e_avanzamento(app, monkeypatch):
    from piattaforma import crea_spazio
    crea_spazio('Classe Ada', 'formazione', None, '', 'corso', ('Ada Rossi', 'ada01', 'password1'))
    crea_spazio('Cliente vero', 'azienda', None, '', 'vuoto', ('Titolare', 'titolare1', 'password1'))
    from models import Spazio
    sp = Spazio.query.filter_by(nome='Classe Ada').one()
    with nello_spazio(sp.id):
        for k, v in (('tutor_passo', 7), ('tutor_max', 9), ('tutor_secondi', 120), ('tutor_ultimo_contatto', int(time.time()))):
            Impostazione.scrivi(k, v)
        db.session.commit()
    c = app.test_client()
    monkeypatch.delenv('MONITOR_API_KEY', raising=False)
    assert c.get('/api/monitoraggio-docente').status_code == 403
    monkeypatch.setenv('MONITOR_API_KEY', K)
    assert c.get('/api/monitoraggio-docente', headers={'X-Api-Key': 'x'}).status_code == 403
    righe = c.get('/api/monitoraggio-docente', headers={'X-Api-Key': K}).json['allievi']
    assert [r['username'] for r in righe] == ['ada01']            # i clienti veri non escono mai
    p = righe[0]['percorsi'][0]
    assert p['posizione'] == 7 and p['fatti'] == 9 and righe[0]['secondi'] == 120
    d = c.get(f"/api/monitoraggio-docente?allievo={righe[0]['chiave']}", headers={'X-Api-Key': K}).json['allievi'][0]
    assert sum(f['stato'] == 'auto' for f in d['percorsi'][0]['fasi']) == 9


def test_segna_contatto_e_tempo(app, monkeypatch):
    from tests.conftest import accedi
    from piattaforma import crea_spazio
    crea_spazio('Classe Ada', 'formazione', None, '', 'corso', ('Ada Rossi', 'ada01', 'password1'))
    monkeypatch.setenv('MONITOR_API_KEY', K)
    c = accedi(app.test_client(), 'ada01', 'password1')
    c.get('/', follow_redirects=True)
    r = app.test_client().get('/api/monitoraggio-docente', headers={'X-Api-Key': K}).json['allievi'][0]
    assert r['ultima_attivita'] and r['secondi'] == 0
    import monitoraggio
    vero = time.time()
    monkeypatch.setattr(monitoraggio.time, 'time', lambda: vero + 90)
    c.get('/', follow_redirects=True)
    r = app.test_client().get('/api/monitoraggio-docente', headers={'X-Api-Key': K}).json['allievi'][0]
    assert 85 <= r['secondi'] <= 95
