"""Blocco 2: regressioni della data, scenario, isolamento e sicurezza delle integrazioni."""
from datetime import date, datetime, timedelta
from unittest.mock import Mock
import pytest
from models import db, Spazio, Camera, Prenotazione, ChiusuraGiornataLab, Utente
from spazi import nello_spazio
from piattaforma import crea_spazio
from conftest import accedi
import hotel as h

INIZIO = date(2027, 6, 22)

@pytest.fixture
def academy(app):
    sp = crea_spazio('Academy test', 'formazione', dati='academy_tenuta',
                     admin=('Allievo', 'academy-test', 'password-test'))
    return sp.id

def test_data_spazi(app, academy):
    from academy import oggi_lavoro, academy_attiva
    assert oggi_lavoro() == date.today()
    assert not academy_attiva()
    with nello_spazio(academy):
        assert academy_attiva()
        assert oggi_lavoro() == INIZIO
        assert Camera.query.count() == 10
        assert not __import__('corso').attivo()
    assert oggi_lavoro() == date.today()

def test_scenario_rossi(app, academy):
    from academy import oggi_lavoro
    with nello_spazio(academy):
        p = Prenotazione.query.filter_by(rif_canale='ACADEMY-ROSSI').one()
        c = h.conto(p)
        assert p.arrivo == INIZIO and p.partenza == INIZIO + timedelta(days=3)
        assert (p.adulti, p.bambini, len(p.alloggiati)) == (2, 1, 3)
        assert p.importo == 900
        assert c['tassa']['totale'] == 24
        assert c['totale'] == 1024 and c['pagato'] == 300 and c['saldo'] == 724
        assert p.creato_il.date() == datetime.utcnow().date()
        assert p.pagamenti[0].data == oggi_lavoro()
        assert p.addebiti[0].data == oggi_lavoro()

def test_data_operativa_e_chiusura_una_volta(app, academy):
    from academy import oggi_lavoro
    with nello_spazio(academy):
        p = Prenotazione.query.filter_by(rif_canale='ACADEMY-ROSSI').one()
        p.camera.stato = 'pulita'
        h.check_in(p)
        assert p.checkin_il.date() == INIZIO
        db.session.commit()
    c = accedi(app.test_client(), 'academy-test')
    assert c.get('/api/planner').json['oggi'] == str(INIZIO)
    page = c.get('/oggi')
    assert page.status_code == 200 and b'2027-06-22' in page.data
    with c.session_transaction() as s:
        token = s['_csrf']
    form = {'_csrf': token, 'conferma': '1', 'giorno': str(INIZIO)}
    c.post('/oggi/chiusura', data=form)
    c.post('/oggi/chiusura', data=form)
    c.post('/oggi/chiusura', data={'_csrf': token, 'conferma': '1'})
    with nello_spazio(academy):
        assert oggi_lavoro() == INIZIO + timedelta(days=1)
        assert ChiusuraGiornataLab.query.count() == 1
        p = Prenotazione.query.filter_by(rif_canale='ACADEMY-ROSSI').one()
        h.registra_pagamento(p, 50)
        h.aggiungi_addebito(p, 'Test', 10)
        assert p.pagamenti[-1].data == oggi_lavoro()
        assert p.addebiti[-1].data == oggi_lavoro()

def test_blocco_esterno(app, academy, monkeypatch):
    import ai, modelli_ai, abbonamento, avviso_crm, requests, smtplib
    rete = Mock(side_effect=AssertionError('chiamata esterna tentata'))
    for obj, nome in [(requests, 'post'), (requests, 'get'), (requests, 'request'),
                      (smtplib, 'SMTP'), (smtplib, 'SMTP_SSL'),
                      (avviso_crm.urllib.request, 'urlopen'), (avviso_crm.threading, 'Thread')]:
        monkeypatch.setattr(obj, nome, rete)
    app.config.update(GEMINI_API_KEY='fake', SMTP_HOST='fake', SMTP_PASSWORD='fake', STRIPE_SECRET_KEY='fake')
    monkeypatch.setenv('CRM_WEBHOOK_URL', 'https://example.invalid')
    with nello_spazio(academy):
        assert ai.chiedi('test')[0] is None
        assert modelli_ai.scopri_rest('fake') == []
        assert not abbonamento.invia_email('test@example.invalid', 'x', 'y')
        with pytest.raises(RuntimeError, match='SIMULAZIONE'):
            abbonamento._stripe('GET', '/test')
        avviso_crm.avvisa('Fake', 'test@example.invalid', 'x', 'test', sincrono=True)
        avviso_crm.avvisa('Fake', 'test@example.invalid', 'x', 'test')
    rete.assert_not_called()
    c = accedi(app.test_client(), 'academy-test')
    assert c.get('/abbonati').status_code == 403
    assert c.post('/abbonati', data={}).status_code == 403
    assert c.get('/adempimenti').status_code == 200
    assert b'https://alloggiatiweb.poliziadistato.it/' not in c.get('/adempimenti').data
    rete.assert_not_called()

def test_cassa_e_front_condividono_data(app, academy):
    from academy import oggi_lavoro
    from models import TurnoCassaLab
    from decimal import Decimal
    import json
    with nello_spazio(academy):
        p = Prenotazione.query.filter_by(rif_canale='ACADEMY-ROSSI').one()
        h.check_in(p)
        db.session.commit()
    c = accedi(app.test_client(), 'academy-test')
    url = '/laboratorio-avanzato/cassa'
    assert c.get(url).status_code == 200
    with c.session_transaction() as s:
        token = s['_csrf']
    def post(**d):
        return c.post(url, data=dict(_csrf=token, giorno=str(INIZIO), **d))
    assert post(azione='apri', fondo='100').status_code == 302
    c.post('/oggi/chiusura', data={'_csrf': token, 'giorno': str(INIZIO), 'conferma': '1'})
    with nello_spazio(academy):
        assert oggi_lavoro() == INIZIO
    assert post(azione='chiudi', contato='100').status_code == 302
    assert post(azione='chiudi', contato='100').status_code == 302
    c.post('/oggi/chiusura', data={'_csrf': token, 'giorno': str(INIZIO), 'conferma': '1'})
    with nello_spazio(academy):
        assert oggi_lavoro() == INIZIO + timedelta(days=1)
        assert ChiusuraGiornataLab.query.count() == 1
        assert TurnoCassaLab.query.one().chiuso_il.date() == INIZIO
        assert Decimal(json.loads(ChiusuraGiornataLab.query.one().snapshot)['incassi_per_metodo']['carta']) == 300

def test_logge_nuovo_spazio_e_senza_utenti_demo(app, academy):
    from academy import oggi_lavoro
    app.config['DEMO_PASSWORD'] = 'fake-password'
    sp = crea_spazio('Academy città', 'formazione', dati='academy_logge',
                     admin=('Allievo città', 'academy-city', 'password-test'))
    with nello_spazio(sp.id):
        assert Camera.query.count() == 24
        assert Prenotazione.query.count() > 0
        assert oggi_lavoro() == INIZIO
        assert not __import__('corso').attivo()
        assert not Utente.query.filter_by(spazio_id=sp.id).filter(Utente.username.like('%.demo')).first()
    with nello_spazio(academy):
        assert Camera.query.count() == 10
        assert Prenotazione.query.count() == 1
    assert Camera.query.count() == 0

def test_data_opzioni_no_show_e_checkout(app, academy):
    from academy import oggi_lavoro, avanza_giornata
    from models import Ospite, PianoTariffario, Canale
    with nello_spazio(academy):
        p = Prenotazione.query.filter_by(rif_canale='ACADEMY-ROSSI').one()
        h.check_in(p)
        h.registra_pagamento(p, 724)
        cam = Camera.query.filter_by(numero='C01').one()
        pian = PianoTariffario.query.filter_by(codice='RO').one()
        can = Canale.query.filter_by(tipo='diretto').first()
        o = Ospite(nome='Test', cognome='Opzione')
        db.session.add(o)
        q = h.crea_prenotazione(o, cam.tipo_id, pian.id, can.id, INIZIO + timedelta(days=1),
                                 INIZIO + timedelta(days=2), adulti=1, stato='opzione')
        assert q.opzione_fino == INIZIO + timedelta(days=h.par('giorni_opzione'))
        r = h.crea_prenotazione(o, cam.tipo_id, pian.id, can.id, INIZIO + timedelta(days=1),
                                 INIZIO + timedelta(days=2), adulti=1)
        with pytest.raises(h.Errore):
            h.no_show(r)
        avanza_giornata(INIZIO)
        h.no_show(r)
        assert r.cancellata_il.date() == oggi_lavoro()
        for i in (1, 2):
            avanza_giornata(INIZIO + timedelta(days=i))
        h.check_out(p)
        assert p.checkout_il.date() == INIZIO + timedelta(days=3)
        db.session.rollback()

def test_storico_non_attivabile_in_academy(app, academy):
    c = accedi(app.test_client(), 'academy-test')
    assert c.post('/api/tutor/attiva', json={}).status_code == 403
    assert c.get('/utenti').status_code == 200
    with c.session_transaction() as s:
        token = s['_csrf']
    assert c.post('/utenti', data={'_csrf': token, 'azione': 'elimina_demo', 'conferma': 'ELIMINA'}).status_code == 403
    with nello_spazio(academy):
        assert Prenotazione.query.count() == 1
        assert not __import__('corso').attivo()

def test_interruttore_disattivato_ma_rete_bloccata(app, academy):
    from academy import configurazione, oggi_lavoro, esterno_consentito
    with nello_spazio(academy):
        configurazione().attivo = False
        db.session.commit()
        assert oggi_lavoro() == date.today()
        assert not esterno_consentito()
    assert esterno_consentito()

def test_rifiuta_azienda_e_email_reale(app):
    with pytest.raises(ValueError):
        crea_spazio('No', 'azienda', dati='academy_tenuta')
    with pytest.raises(ValueError):
        crea_spazio('No', 'formazione', email='someone@example.invalid', dati='academy_tenuta')
    assert Spazio.query.count() == 1

def test_pickup_usa_acquisizione_simulata_e_non_timestamp_reale(app, academy):
    import dynaprice
    with nello_spazio(academy):
        p = Prenotazione.query.filter_by(rif_canale='ACADEMY-ROSSI').one()
        # Il timestamp tecnico di creazione è reale, indipendente dal calendario didattico.
        assert p.creato_il.date() == datetime.utcnow().date()
        assert dynaprice.griglia(INIZIO, 3)['righe'][0]['pickup'] == 1
        assert not any('anticipo' in m for m in dynaprice.rischio(p)[1])
