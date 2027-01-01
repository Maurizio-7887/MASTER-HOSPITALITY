import base64
import hashlib
import hmac
import json
import time
from datetime import date, timedelta

import pytest

import ingresso_corso as ic
from models import AcademySpazio, Spazio, Utente, db

CHIAVE = 'c' * 40


def biglietto(chiave=CHIAVE, **k):
    d = {'id': 7, 'nome': 'Giulia Neri', 'fino': (date.today() + timedelta(days=90)).isoformat(), 't': int(time.time()), **k}
    corpo = base64.urlsafe_b64encode(json.dumps(d).encode()).decode()
    return corpo + '.' + hmac.new(chiave.encode(), corpo.encode(), hashlib.sha256).hexdigest()


@pytest.fixture
def cl(app):
    app.config['CORSO_CHIAVE'] = CHIAVE
    yield app.test_client()
    app.config['CORSO_CHIAVE'] = ''


def quanti():
    return Spazio.query.filter(Spazio.nome.startswith(ic.CORSO)).count()


def test_spento_senza_chiave(app):
    app.config['CORSO_CHIAVE'] = 'corta'
    assert app.test_client().post('/ingresso-corso', data={'biglietto': biglietto('corta')}).status_code == 404


def test_crea_una_volta_e_rientra(app, cl):
    r = cl.post('/ingresso-corso', data={'biglietto': biglietto()})
    assert r.status_code == 302 and cl.get('/oggi').status_code == 200
    u = Utente.query.filter_by(username='corso.online.7').one()
    sp = db.session.get(Spazio, u.spazio_id)
    assert sp.tipo == 'formazione' and not sp.email and not u.gestore and quanti() == 1
    assert AcademySpazio.query.execution_options(tutti_gli_spazi=True).filter_by(spazio_id=sp.id).one().scenario == 'academy_logge'
    nuova = date.today() + timedelta(days=200)
    assert app.test_client().post('/ingresso-corso', data={'biglietto': biglietto(fino=nuova.isoformat())}).status_code == 302
    db.session.expire_all()
    assert quanti() == 1 and db.session.get(Spazio, sp.id).scadenza == nuova
    u.attivo = False
    db.session.commit()
    assert app.test_client().post('/ingresso-corso', data={'biglietto': biglietto()}).status_code == 403


@pytest.mark.parametrize('dato', ['', 'x.y', 'è.è', biglietto('d' * 40), biglietto(t=int(time.time()) - 600), biglietto(t=int(time.time()) + 600),
                                  biglietto(fino='2020-01-01'), biglietto(id=0), biglietto(id='abc'), biglietto()[:-1] + 'z'])
def test_biglietti_rifiutati(cl, dato):
    r = cl.post('/ingresso-corso', data={'biglietto': dato})
    assert r.status_code == 403 and quanti() == 0
    assert cl.get('/oggi').status_code == 302


def test_get_non_entra(cl):
    assert cl.get('/ingresso-corso').status_code == 403
