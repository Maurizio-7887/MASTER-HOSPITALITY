from datetime import date, timedelta
import json
import re

import pytest

import hotel as h
import ospite_online as oo
from conftest import accedi
from models import (Alloggiato, Canale, CheckinOnline, LinkOspite, MessaggioOspite, Ospite, PianoTariffario, Prenotazione, SitoPrenotazioni,
                    Spazio, TipoCamera, Utente, db)


def csrf(c):
    with c.session_transaction() as s:
        s.setdefault('_csrf', 'tok')
        return s['_csrf']


@pytest.fixture
def hotel(demo):
    """Un hotel cliente vero (non corso), con la pagina accesa."""
    db.session.get(Spazio, 1).tipo = 'azienda'
    s = oo.sito(crea=True)
    s.attivo, s.email, s.url_privacy = True, 'hotel@example.invalid', 'https://example.invalid/p'
    db.session.commit()
    return demo


def scelta(caparra=False):
    """Prima combinazione vendibile, lontano nel tempo."""
    for g in range(40, 200, 3):
        a = date.today() + timedelta(days=g)
        for r in oo.offerte(a, a + timedelta(days=3), 2, 0):
            for x in r['tariffe']:
                if bool(x['q']['caparra']) == caparra:
                    return dict(tipo_id=r['tipo'].id, piano_id=x['piano'].id, arrivo=a.isoformat(), partenza=(a + timedelta(days=3)).isoformat(),
                                adulti=2, bambini=0), x['q']['totale']
    raise AssertionError('nessuna offerta')


def invia(c, tok, s, totale, **kw):
    d = {**s, 'totale': totale, '_csrf': csrf(c), 'nome': 'Anna', 'cognome': 'Prova', 'email': 'anna@example.invalid', 'condizioni': '1', **kw}
    return c.post(f'/prenota/{tok}/dati', data=d)


def test_sito_spento_o_sconosciuto_non_si_apre(hotel):
    c, s = hotel.test_client(), oo.sito()
    assert c.get(f'/prenota/{s.token}').status_code == 200
    assert c.get('/prenota/1').status_code == 404
    s.attivo = False
    db.session.commit()
    assert c.get(f'/prenota/{s.token}').status_code == 404


def test_prenotazione_dal_sito_entra_nel_gestionale(hotel, monkeypatch):
    monkeypatch.setattr('smtplib.SMTP_SSL', lambda *a, **k: pytest.fail('nessun invio senza configurazione'))
    c, tok = hotel.test_client(), oo.sito().token
    s, tot = scelta()
    r = c.get(f'/prenota/{tok}', query_string={k: s[k] for k in ('arrivo', 'partenza', 'adulti', 'bambini')})
    assert b'tariffa' in r.data
    libere = min(h.disponibili_per_notte(s['tipo_id'], date.fromisoformat(s['arrivo']), date.fromisoformat(s['partenza'])).values())
    assert invia(c, tok, s, tot).status_code == 302
    p = Prenotazione.query.filter_by(rif_canale='SITO').one()
    assert p.stato == 'confermata' and p.importo == tot and p.camera_id and p.canale.tipo == 'diretto'
    assert min(h.disponibili_per_notte(s['tipo_id'], p.arrivo, p.partenza).values()) == libere - 1
    assert p.codice.encode() in c.get(f'/prenota/{tok}/fatto').data
    assert MessaggioOspite.query.one().stato == 'pronto'
    assert hotel.test_client().get(f'/prenota/{tok}/fatto').status_code == 404     # un altro visitatore non la vede


def test_prezzo_cambiato_o_manomesso_si_ferma(hotel):
    c, tok = hotel.test_client(), oo.sito().token
    s, tot = scelta()
    assert invia(c, tok, s, 1).status_code == 200
    assert invia(c, tok, s, tot, condizioni='').status_code == 200
    assert invia(c, tok, s, tot, _csrf='falso').status_code == 200
    assert invia(c, tok, s, tot, sito_web='robot').status_code == 400
    assert invia(c, tok, {**s, 'bambini': -1}, tot).status_code == 302
    assert not Prenotazione.query.filter_by(rif_canale='SITO').count()


def test_caparra_mette_in_opzione(hotel):
    PianoTariffario.query.first().caparra_pct = 30
    db.session.commit()
    c, tok = hotel.test_client(), oo.sito().token
    s, tot = scelta(caparra=True)
    assert invia(c, tok, s, tot).status_code == 302
    p = Prenotazione.query.filter_by(rif_canale='SITO').one()
    assert p.stato == 'opzione' and date.today() <= p.opzione_fino <= p.arrivo
    assert 'caparra' in MessaggioOspite.query.one().testo


def test_ultima_camera_non_si_vende_due_volte(hotel):
    c, tok = hotel.test_client(), oo.sito().token
    s, tot = scelta()
    for _ in range(60):
        if invia(c, tok, s, tot).headers.get('Location', '').split('?')[0].endswith('/fatto') is False:
            break
    assert min(h.disponibili_per_notte(s['tipo_id'], date.fromisoformat(s['arrivo']), date.fromisoformat(s['partenza'])).values()) >= 0
    assert Prenotazione.query.filter_by(rif_canale='SITO').count() <= oo.MAX_PRENOTAZIONI_ORA


def test_estraneo_con_la_stessa_email_non_prende_la_scheda(hotel):
    db.session.add(Ospite(cognome='Segreto', nome='Carlo', email='anna@example.invalid', telefono='333'))
    db.session.commit()
    c, tok = hotel.test_client(), oo.sito().token
    s, tot = scelta()
    invia(c, tok, s, tot)
    assert Prenotazione.query.filter_by(rif_canale='SITO').one().ospite.cognome == 'Prova'
    assert b'Segreto' not in c.get(f'/prenota/{tok}/fatto').data


def _preventivo(stato='preventivo', persone=2):
    s, _ = scelta()
    o = Ospite(cognome='Verdi', nome='Ugo', email='ugo@example.invalid')
    db.session.add(o)
    p = h.crea_prenotazione(o, s['tipo_id'], s['piano_id'], oo.canale_sito().id, s['arrivo'], s['partenza'], persone, 0, stato)
    db.session.commit()
    return p


def test_preventivo_si_accetta_una_volta(hotel):
    p = _preventivo()
    with hotel.test_request_context():
        oo.prepara(p, 'preventivo')
        db.session.commit()
    r = LinkOspite.query.one()
    assert r.token in MessaggioOspite.query.one().testo
    c = hotel.test_client()
    assert c.get(f'/preventivo/{r.token}').status_code == 200
    assert c.get(f'/checkin/{r.token}').status_code == 404          # il link di un tipo non apre l'altro
    c.post(f'/preventivo/{r.token}', data={'_csrf': csrf(c)})
    assert db.session.get(Prenotazione, p.id).stato == 'preventivo'  # senza condizioni no
    for _ in range(2):
        c.post(f'/preventivo/{r.token}', data={'_csrf': csrf(c), 'condizioni': '1'})
    assert db.session.get(Prenotazione, p.id).stato == 'confermata'


def test_preventivo_scaduto(hotel):
    p = _preventivo()
    oo.link(p, 'preventivo').scade = date.today() - timedelta(days=1)
    db.session.commit()
    c, tok = hotel.test_client(), LinkOspite.query.one().token
    c.post(f'/preventivo/{tok}', data={'_csrf': csrf(c), 'condizioni': '1'})
    assert db.session.get(Prenotazione, p.id).stato == 'preventivo'


def _persone(n):
    d = {}
    for i in range(n):
        d.update({f'cognome_{i}': 'Verdi', f'nome_{i}': f'N{i}', f'sesso_{i}': 'F', f'data_nascita_{i}': '1980-05-01', f'stato_nascita_{i}': 'Italia',
                  f'cittadinanza_{i}': 'Italia', f'luogo_nascita_{i}': 'Firenze', f'provincia_nascita_{i}': 'FI'})
    return {**d, 'tipo_documento_0': 'Passaporto', 'numero_documento_0': 'YA123', 'luogo_rilascio_0': 'Firenze', 'ora_arrivo': '18:30'}


def test_checkin_online_fino_agli_alloggiati(hotel):
    p = _preventivo('confermata')
    oo.link(p, 'checkin')
    db.session.commit()
    c, tok = hotel.test_client(), LinkOspite.query.one().token
    r = c.get(f'/checkin/{tok}')
    assert r.status_code == 200 and r.headers['Cache-Control'] == 'no-store' and 'noindex' in r.headers['X-Robots-Tag']
    incompleto = _persone(2)
    incompleto['data_nascita_1'] = '2999-01-01'
    assert b'sbagliato' in c.post(f'/checkin/{tok}', data={**incompleto, '_csrf': csrf(c)}).data
    assert not CheckinOnline.query.count()
    assert c.post(f'/checkin/{tok}', data={**_persone(2), '_csrf': csrf(c)}).status_code == 302
    assert not Alloggiato.query.filter_by(prenotazione_id=p.id).count()      # decide la reception
    assert b'YA123' not in c.get(f'/checkin/{tok}').data                     # il link non rimostra il documento
    a = accedi(hotel.test_client())
    assert b'YA123' in a.get(f'/prenotazioni/{p.id}').data
    a.post(f'/ospite-online/prenotazione/{p.id}', data={'_csrf': csrf(a), 'azione': 'registra'})
    p = db.session.get(Prenotazione, p.id)
    assert [x.tipo for x in p.alloggiati] == ['17', '19'] and p.stato == 'confermata'
    assert CheckinOnline.query.one().dati == ''                              # copia svuotata
    assert c.post(f'/checkin/{tok}', data={**_persone(2), '_csrf': csrf(c)}).status_code == 200
    assert CheckinOnline.query.one().stato == 'registrato'


def test_pulizia_e_anonimizza(hotel):
    p = _preventivo('confermata')
    oo.link(p, 'checkin')
    oo.ricevi_checkin(p, [{'cognome': 'X'}], '', '')
    with hotel.test_request_context():
        oo.prepara(p, 'conferma')
    h.cancella(p)
    assert oo.pulizia() == 1 and CheckinOnline.query.one().dati == ''
    db.session.commit()
    a = accedi(hotel.test_client())
    a.post(f'/ospiti/{p.ospite_id}', data={'_csrf': csrf(a), 'azione': 'anonimizza'})
    assert not MessaggioOspite.query.count() and not LinkOspite.query.count() and not CheckinOnline.query.count()


def test_corso_chiuso_agli_estranei_e_senza_invii(demo, monkeypatch):
    demo.config.update(SMTP_HOST='x', SMTP_PASSWORD='y', SMTP_USER='z')
    monkeypatch.setattr('abbonamento.invia_email', lambda *a, **k: pytest.fail('il corso non invia'))
    db.session.get(Spazio, 1).tipo = 'formazione'
    s = oo.sito(crea=True)
    s.attivo = s.invio_auto = True
    db.session.commit()
    assert demo.test_client().get(f'/prenota/{s.token}').status_code == 404
    a = accedi(demo.test_client())
    assert 'SIMULAZIONE' in a.get(f'/prenota/{s.token}').get_data(as_text=True)
    sc, tot = scelta()
    assert invia(a, s.token, sc, tot).status_code == 302
    assert MessaggioOspite.query.one().stato == 'simulato'


def test_isolamento_fra_strutture(hotel):
    from werkzeug.security import generate_password_hash
    p = _preventivo('confermata')
    with hotel.test_request_context():
        m = oo.prepara(p, 'conferma')
        db.session.commit()
    db.session.add(Spazio(id=2, nome='Altro', tipo='azienda'))
    db.session.flush()
    db.session.add(Utente(nome='B', username='altro', ruolo='admin', spazio_id=2, password_hash=generate_password_hash('password-test')))
    db.session.commit()
    b = accedi(hotel.test_client(), 'altro')
    assert b.get(f'/ospite-online/messaggio/{m.id}').status_code == 404
    assert b.post(f'/ospite-online/prenotazione/{p.id}', data={'_csrf': csrf(b), 'azione': 'conferma'}).status_code == 404
    assert b'Verdi' not in b.get('/ospite-online').data
    # Anche collegato altrove, la pagina pubblica lavora nello spazio del link.
    assert b.get(f'/prenota/{oo.sito().token}').status_code == 200


def test_invio_vero_solo_quando_si_preme(hotel, monkeypatch):
    partiti = []
    monkeypatch.setattr('abbonamento.invia_email', lambda a, o, t, rispondi_a=None: partiti.append((a, rispondi_a)) or True)
    p = _preventivo('confermata')
    a = accedi(hotel.test_client())
    loc = a.post(f'/ospite-online/prenotazione/{p.id}', data={'_csrf': csrf(a), 'azione': 'conferma'}).headers['Location']
    pag = a.get(loc).get_data(as_text=True)
    assert 'mailto:' in pag and not partiti
    d = {'_csrf': csrf(a), 'azione': 'invia', 'oggetto': 'Ciao', 'testo': 'Testo'}
    a.post(loc, data=d)
    assert not partiti and MessaggioOspite.query.one().stato == 'pronto'      # posta non configurata
    hotel.config.update(SMTP_HOST='x', SMTP_PASSWORD='y', SMTP_USER='z')
    a.post(loc, data=d)
    a.post(loc, data=d)
    assert partiti == [('ugo@example.invalid', 'hotel@example.invalid')] and MessaggioOspite.query.one().stato == 'inviato'


def test_pagine_struttura_e_impostazioni(hotel):
    a = accedi(hotel.test_client())
    assert a.get('/ospite-online').status_code == 200 and a.get('/ospite-online/impostazioni').status_code == 200
    a.post('/ospite-online/impostazioni', data={'_csrf': csrf(a), 'attivo': '1', 'email': '', 'url_privacy': ''})
    assert oo.sito().email == 'hotel@example.invalid'                         # non si accende senza email e privacy
    a.post('/ospite-online/impostazioni', data={'_csrf': csrf(a), 'azione': 'modello', 'evento': 'conferma', 'lingua': 'it', 'oggetto': 'X {codice} {boh', 'testo': 'T {nome_completo}'})
    p = _preventivo('confermata')
    with hotel.test_request_context():
        assert oo.componi(p, 'conferma') == (f'X {p.codice} {{boh', 'T Ugo Verdi')
    Utente.query.first().ruolo = 'reception'
    db.session.commit()
    assert a.get('/ospite-online/impostazioni').status_code == 403 and a.get('/ospite-online').status_code == 200


def test_testi_completi_in_tutte_le_lingue():
    from testi_sito import TESTI
    assert set(TESTI) == set(oo.LINGUE_SITO) and all(set(v) == set(TESTI['it']) and all(v.values()) for v in TESTI.values())
    assert set(oo.PREDEFINITI) == {(e, l) for e in oo.EVENTI for l in oo.LINGUE}
    for ogg, testo in oo.PREDEFINITI.values():
        assert set(re.findall(r'\{(\w+)\}', ogg + testo)) <= set(oo.SEGNAPOSTO)


def test_academy_usa_la_data_di_lavoro(app):
    """Nell'Academy il sito, i preventivi e i promemoria seguono il 22/06/2027, non il calendario vero."""
    from academy import INIZIO, carica_scenario
    from spazi import nello_spazio
    from werkzeug.security import generate_password_hash
    db.session.add(Spazio(id=2, nome='Allievo', tipo='formazione'))
    db.session.flush()
    with nello_spazio(2):
        carica_scenario('academy_tenuta')
        s = oo.sito(crea=True)
        s.attivo = s.invio_auto = True
        tok = s.token
        db.session.add(Utente(nome='A', username='allievo', ruolo='admin', spazio_id=2, password_hash=generate_password_hash('password-test')))
        db.session.commit()
        c = accedi(app.test_client(), 'allievo')
        assert INIZIO.isoformat() in c.get(f'/prenota/{tok}').get_data(as_text=True)
        a, b = INIZIO + timedelta(days=2), INIZIO + timedelta(days=4)
        r = next(r for r in oo.offerte(a, b, 2, 0) if r['tariffe'])
        x = next(x for x in r['tariffe'] if not x['q']['caparra'])
        sc = dict(tipo_id=r['tipo'].id, piano_id=x['piano'].id, arrivo=a.isoformat(), partenza=b.isoformat(), adulti=2, bambini=0)
        assert invia(c, tok, sc, x['q']['totale']).status_code == 302
        p = Prenotazione.query.filter_by(rif_canale='SITO').one()
        assert p.stato == 'confermata' and MessaggioOspite.query.one().stato == 'simulato'
        assert (p.id, 'pre_arrivo') in [(q.id, e) for q, e in oo.da_preparare()]
        assert c.get('/ospite-online').status_code == 200 and c.get(f'/prenotazioni/{p.id}').status_code == 200
