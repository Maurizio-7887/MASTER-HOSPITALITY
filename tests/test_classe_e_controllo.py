"""Classe Academy creata in un colpo solo e controllo completo del docente."""
from datetime import datetime, timedelta

import pytest

from academy_registro import ora_italiana, presenza
from conftest import accedi
from models import AcademySpazio, AttivitaAcademy, Spazio, TentativoAcademy, Utente, db
from piattaforma import nome_utente
from spazi import nello_spazio
from test_settimana import Allievo


def _crea(c, **d):
    return c.post('/api/classe/allievo', json={'corso': 'Firenze 2027', 'dati': 'academy_tenuta', **d})


def _tok(c):
    c.get('/password')
    with c.session_transaction() as s:
        return s['_csrf']


def test_classe_academy(app, client):
    r = _crea(client, nome='Maria  Rossì', scadenza='2027-06-30').json
    assert r['ok'] and r['username'] == 'maria.rossi' and r['spazio'] == 'Firenze 2027 · Maria Rossì'
    assert _crea(client, nome='Maria Rossi').json['username'] == 'maria.rossi2'
    assert _crea(client, nome='').json['username'] == 'allievo01' and _crea(client, nome='').json['username'] == 'allievo02'
    u = Utente.query.filter_by(username='maria.rossi').one()
    sp = db.session.get(Spazio, u.spazio_id)
    assert str(sp.scadenza) == '2027-06-30' and not u.gestore
    with nello_spazio(sp.id):
        assert AcademySpazio.query.one().scenario == 'academy_tenuta'
    allieva = accedi(app.test_client(), 'maria.rossi', r['password'])
    assert allieva.get('/academy/parte-a').status_code == 200
    # errori senza spazi a metà; solo il gestore può creare
    prima = Spazio.query.count()
    assert _crea(client, nome='X Y', dati='corso').status_code == 400
    assert _crea(client, nome='X Y', scadenza='domani').status_code == 400
    assert _crea(allieva, nome='X Y').status_code == 403
    assert client.post('/api/classe/allievo', data={'nome': 'X'}).status_code == 400
    assert Spazio.query.count() == prima
    assert nome_utente('') == 'allievo03'
    assert 'Nuova classe Academy' in client.get('/spazi').data.decode()


def test_controllo_docente(app, client):
    a = Allievo(app, 'academy_tenuta', 'zoe', parte_a=False)
    sp = db.session.get(Spazio, a.sid); sp.nome = 'Firenze · Zoe'; db.session.commit()
    a.bene('/academy/parte-a/prepara')
    for _ in range(3):
        assert a.post('/academy/parte-a/verifica', codice='A01').status_code == 422
    elenco = client.get('/docente').data.decode()
    assert 'collegato ora' in elenco and '3 verifiche sbagliate' in elenco and 'in-difficolta' in elenco
    scheda = f'/docente/allievo/{a.uid}'
    pagina = client.get(scheda).data.decode()
    assert 'Non trovo nessuna prenotazione' in pagina and 'A01 non si sblocca' in pagina
    assert a.c.get(scheda).status_code == 403 and a.c.get('/docente/academy.csv').status_code == 403
    assert client.get('/docente/allievo/1').status_code == 404
    csv = client.get('/docente/academy.csv?classe=Firenze').data.decode('utf-8-sig')
    assert 'Firenze;Anna;zoe' in csv and ';A01;Preventivo e prenotazione;;3;' in csv
    assert len(client.get('/docente/academy.csv?classe=Altra').data.decode().splitlines()) == 1
    # nuova password: la vecchia smette di funzionare; sospensione e riapertura
    t = _tok(client)
    assert client.post(scheda + '/azione', data={'azione': 'password'}).status_code == 403
    html = client.post(scheda + '/azione', data={'_csrf': t, 'azione': 'password'}).data.decode()
    nuova = html.split('<code>')[1].split('</code>')[0]
    with pytest.raises(AssertionError):
        accedi(app.test_client(), 'zoe')
    accedi(app.test_client(), 'zoe', nuova)
    client.post(scheda + '/azione', data={'_csrf': t, 'azione': 'attivo'})
    db.session.expire_all()
    assert not db.session.get(Utente, a.uid).attivo and 'accesso sospeso' in client.get('/docente').data.decode()
    client.post(scheda + '/azione', data={'_csrf': t, 'azione': 'attivo'})
    db.session.expire_all()
    assert db.session.get(Utente, a.uid).attivo


def test_tempo_di_lavoro_e_settimana(app, client):
    a = Allievo(app, 'academy_tenuta', 'tea')
    a.bene('/academy/settimana/prepara')
    with nello_spazio(a.sid):
        u = db.session.get(Utente, a.uid)
        r = AttivitaAcademy.query.filter_by(utente_id=a.uid).one()
        r.secondi, r.ultimo = 0, datetime.utcnow() - timedelta(seconds=120); db.session.commit()
        presenza(u)
        assert 119 <= r.secondi <= 125
        r.ultimo = datetime.utcnow() - timedelta(hours=3); db.session.commit()
        presenza(u)
        assert r.secondi <= 125                     # una pausa lunga non è lavoro
    assert a.post('/academy/settimana/rapporto', turno=1, camere=1, contanti=1).status_code == 422
    pagina = client.get(f'/docente/allievo/{a.uid}').data.decode()
    assert 'che cosa gli manca adesso' in pagina and 'Carlo Ferri parte' in pagina and 'Sblocca giorno 1' in pagina
    with nello_spazio(a.sid):
        assert TentativoAcademy.query.filter_by(codice='S01', riuscito=False).count() == 1
    assert ora_italiana(datetime(2027, 1, 1, 12)).hour == 13 and ora_italiana(datetime(2027, 7, 1, 12)).hour == 14
    assert ora_italiana(datetime(2027, 3, 28, 1)).hour == 3 and ora_italiana(datetime(2027, 10, 31, 1)).hour == 2
