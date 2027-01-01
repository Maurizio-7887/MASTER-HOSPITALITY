"""Relazione professionale: una scheda per operazione, fotografata al superamento, visibile a docente e allievo."""
import json

import pytest

import academy_parte_a as a
import academy_relazione as r
import hotel as h
from academy_docente import _lezioni
from conftest import accedi
from models import ProgressoAcademy, RelazioneAcademy, Utente, db
from piattaforma import crea_spazio
from spazi import nello_spazio
from test_ospite_online import csrf


def post(c, url, **d):
    return c.post(url, data={'_csrf': csrf(c), **d})


@pytest.fixture(params=['academy_tenuta', 'academy_logge'])
def allievo(app, request):
    sid = crea_spazio('Firenze · Maria', 'formazione', dati=request.param, admin=('Maria', 'maria', 'password-test')).id
    uid = Utente.query.filter_by(username='maria').one().id
    with nello_spazio(sid):
        yield accedi(app.test_client(), 'maria'), uid, sid


def fai_a01(c):
    f = a.caso()['a01']
    dati = {k: v for k, v in f.items() if k != 'rif'}
    post(c, '/prenotazioni/nuova', **dati, rif_canale=f['rif'], stato='confermata', camere=1)


def test_testi_per_tutte_le_operazioni():
    codici = [l.codice for _, l in _lezioni()]
    assert len(codici) == 48 and set(codici) == set(r.TESTI) and all(x and y for x, y in r.TESTI.values())


def test_scheda_fotografata(app, allievo):
    c, uid, sid = allievo
    assert post(c, '/academy/parte-a/prepara').status_code == 302
    assert post(c, '/academy/parte-a/verifica', codice='A01').status_code == 422
    fai_a01(c)
    assert post(c, '/academy/parte-a/verifica', codice='A01').status_code == 302
    x = r.relazione(uid)[0]
    assert x['stato'] == 'superata' and len(x['sbagli']) == 1 and not x['nota']
    d = x['d']
    assert d['passi'] and d['documenti'] and d['frasi'] and d['controlli'] and all(k['ok'] for k in d['controlli']), d['controlli']
    nuova = [z for z in d['cambi']['cambiati'] if z[2] == 'non c’era']
    assert len(nuova) == 1 and 'Corsi' in nuova[0][0]
    p = a._a01(a.caso())                      # il lavoro successivo non cambia la scheda
    h.cancella(p, 0)
    db.session.commit()
    assert r.relazione(uid)[0]['d'] == d
    assert post(c, '/academy/parte-a/verifica', codice='A01').status_code == 302
    assert RelazioneAcademy.query.filter_by(utente_id=uid, codice='A01').count() == 1


def test_allievo_non_vede_la_soluzione_ma_il_docente_si(app, allievo):
    c, uid, sid = allievo
    post(c, '/academy/parte-a/prepara')
    assert r.relazione(uid)[0]['stato'] == 'in corso' and not r.relazione(uid)[0]['d']
    controlli = r.relazione(uid, docente=True)[0]['d']['controlli']
    assert controlli and not any(k['ok'] for k in controlli)
    pagina = c.get('/academy/relazione')
    assert pagina.status_code == 200 and 'Confronto: atteso' not in pagina.get_data(as_text=True)
    doc = accedi(app.test_client())
    assert doc.get('/academy/relazione').status_code in (302, 403)
    t = doc.get(f'/docente/allievo/{uid}/relazione').get_data(as_text=True)
    assert 'Confronto: atteso' in t and t.count('rel-op') == 48 and 'Finalità e significato aziendale' in t
    assert doc.get(f'/docente/allievo/{uid}/relazione?op=A01').get_data(as_text=True).count('rel-op') == 1
    assert doc.get(f'/docente/allievo/{uid}/relazione?op=Z99').status_code == 404
    assert c.get(f'/docente/allievo/{uid}/relazione').status_code == 403


def test_un_errore_nella_relazione_non_ferma_l_allievo(app, allievo, monkeypatch):
    c, uid, sid = allievo
    post(c, '/academy/parte-a/prepara')
    fai_a01(c)
    monkeypatch.setattr(r, 'scheda', lambda *x, **k: 1 / 0)
    assert post(c, '/academy/parte-a/verifica', codice='A01').status_code == 302
    assert ProgressoAcademy.query.filter_by(utente_id=uid, codice='A01').count() == 1 and not RelazioneAcademy.query.filter_by(codice='A01').count()
    monkeypatch.undo()
    assert 'ricostruita' in r.relazione(uid)[0]['nota']


def test_lezione_sbloccata(app, allievo):
    c, uid, sid = allievo
    post(c, '/academy/parte-a/prepara')
    db.session.add(ProgressoAcademy(utente_id=uid, codice='A01', giorno=a.oggi_lavoro(), evidenza=json.dumps({'sblocco_docente': 'pratica rovinata'})))
    db.session.commit()
    x = r.relazione(uid, docente=True)[0]
    assert x['stato'] == 'sbloccata' and 'pratica rovinata' in x['esito']
