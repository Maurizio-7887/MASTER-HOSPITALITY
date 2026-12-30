"""Rifiniture dopo la revisione del Blocco 2: pagine, cambio camera, capienza, aiuto dei colleghi, dicitura."""
from datetime import date, timedelta
import re

import pytest

import hotel as h
from conftest import accedi
from models import Camera, Impostazione, Ospite, Prenotazione, Restrizione, TipoCamera, db
from piattaforma import crea_spazio
from spazi import nello_spazio
from test_hotel import OGGI, hotel_base, nuova  # noqa: F401

INIZIO = date(2027, 6, 22)
DICITURA = 'SIMULAZIONE – NESSUN VALORE FISCALE'


def allievo(app, scenario):
    sp = crea_spazio('Rifiniture', 'formazione', dati=scenario, admin=('Allievo', 'allievo-rif', 'password-test'))
    return sp.id, accedi(app.test_client(), 'allievo-rif')


def _token(c):
    with c.session_transaction() as s:
        return s['_csrf']


@pytest.mark.parametrize('scenario', ['academy_tenuta', 'academy_logge'])
def test_tutte_le_pagine_si_aprono(app, scenario):
    sid, c = allievo(app, scenario)
    app.testing = False
    app.config['PROPAGATE_EXCEPTIONS'] = False
    errori = []
    for r in app.url_map.iter_rules():
        if 'GET' in r.methods and not r.arguments and not r.rule.startswith(('/static', '/logout')):
            x = c.get(r.rule)
            if x.status_code >= 500:
                errori.append(r.rule)
            if x.status_code == 200 and x.mimetype == 'text/html' and r.rule != '/login':
                assert DICITURA in x.data.decode(), r.rule
    assert not errori
    with nello_spazio(sid):
        pid = Prenotazione.query.first().id
    for u in (f'/prenotazioni/{pid}', f'/prenotazioni/{pid}/conto', f'/prenotazioni/{pid}/conferma-email'):
        x = c.get(u)
        assert x.status_code == 200 and DICITURA in x.data.decode(), u


def test_ospite_in_casa_cambia_tipologia_con_restrizioni(hotel_base):
    b, d = hotel_base, OGGI - timedelta(days=1)
    lux = TipoCamera(codice='LUX', nome='Lux', posti_base=2, posti_max=2, prezzo_base=200)
    db.session.add(lux)
    db.session.flush()
    cam = Camera(numero='301', tipo_id=lux.id)
    db.session.add(cam)
    p = nuova(b, d, 3, adulti=1)
    p.alloggiati.append(h.alloggiato_da_ospite(p, p.ospite))
    h.check_in(p)
    db.session.add_all([Restrizione(data=d, chiuso_arrivo=True, min_notti=9), Restrizione(data=OGGI, chiuso=True)])
    db.session.commit()
    h.sposta(p, cam.id)
    assert p.camera.numero == '301'
    # chi deve ancora arrivare resta soggetto alle regole
    db.session.add(Restrizione(data=OGGI + timedelta(days=9), chiuso_arrivo=True))
    q = nuova(b, OGGI + timedelta(days=5), 1, cognome='Futuro')
    with pytest.raises(h.Errore, match='arrivi chiusi'):
        h.sposta(q, None, OGGI + timedelta(days=9))


def test_capienza_anche_a_date_invariate(hotel_base):
    p = nuova(hotel_base, OGGI + timedelta(days=9), 2, adulti=3)
    singola = Camera.query.filter_by(numero='201').one()
    with pytest.raises(h.Errore, match='massimo 1'):
        h.sposta(p, singola.id)
    assert p.camera.numero != '201'


def test_colleghi_academy(app):
    sid, c = allievo(app, 'academy_logge')
    c.get('/oggi')

    def chiama():
        return c.post('/oggi/colleghi', data={'_csrf': _token(c), 'conferma': '1'}, follow_redirects=True).data.decode()

    assert 'Fai completare ai colleghi' not in c.get('/oggi').data.decode()
    assert 'Prima registra tu' in chiama()
    from vita_hotel import in_sospeso
    with nello_spazio(sid):
        prima = [len(x) for x in in_sospeso(INIZIO, True)]
        assert min(prima) > 0
        # pratica dell'allievo, con l'email che nei vecchi spazi indica i dati dimostrativi
        for cam in h.camere_libere(None, INIZIO, INIZIO + timedelta(days=1)):
            if cam.stato not in ('sporca', 'fuori_servizio') and h.disponibili_per_notte(cam.tipo_id, INIZIO, INIZIO + timedelta(days=1))[INIZIO] > 0:
                break
        seme = Prenotazione.query.first()
        o = Ospite(cognome='Allievo', nome='Mio', email='mio@example.com')
        db.session.add(o)
        mia = h.crea_prenotazione(o, cam.tipo_id, seme.piano_id, seme.canale_id, INIZIO, INIZIO + timedelta(days=1), adulti=1,
                                  camera_id=cam.id, forza=True)
        # primo check-out e primo check-in fatti dall'allievo
        p = in_sospeso(INIZIO, True)[1][0]
        saldo = h.conto(p)['saldo']
        if saldo:
            h.registra_pagamento(p, saldo, nota='saldo')
        h.check_out(p)
        a = next(x for x in in_sospeso(INIZIO, True)[0] if x.id != mia.id)
        while len(a.alloggiati) < a.persone:
            a.alloggiati.append(h.alloggiato_da_ospite(a, a.ospite))
        if not a.camera_id:
            h.assegna_camera(a)
        a.camera.stato = 'pulita'
        h.check_in(a)
        db.session.commit()
        mia_id = mia.id
    assert 'Fai completare ai colleghi' in c.get('/oggi').data.decode()
    chiama()
    with nello_spazio(sid):
        db.session.expire_all()
        arrivi, partenze = in_sospeso(INIZIO, True)
        assert [x.id for x in arrivi] == [mia_id] and not partenze
        assert db.session.get(Prenotazione, mia_id).stato == 'confermata'
        assert not Impostazione.leggi('vita_aggiornata')
    assert c.post('/oggi/aggiorna-hotel', data={'_csrf': _token(c)}).status_code == 403


def test_tenuta_senza_aiuto(app):
    sid, c = allievo(app, 'academy_tenuta')
    assert 'colleghi' not in c.get('/oggi').data.decode()
    from academy import aiuto_colleghi
    with nello_spazio(sid):
        assert aiuto_colleghi() is None
