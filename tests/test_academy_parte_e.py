"""Parte E: percorso completo via pagine, in entrambi gli alberghi, con errori tipici e controllo docente."""
import re
from datetime import timedelta

import pytest

import academy_parte_e as e
import hotel as h
import ospite_online as oo
from academy import INIZIO, oggi_lavoro
from conftest import accedi
from models import (Canale, LinkOspite, MessaggioOspite, Prenotazione, ProgressoAcademy, SchedinaInviata, ServizioExtra, ServizioRichiesto, Utente, db)
from piattaforma import crea_spazio
from spazi import nello_spazio
from test_ospite_online import csrf


@pytest.fixture(params=['academy_tenuta', 'academy_logge'])
def allievo(app, request):
    sid = crea_spazio('Classe · Allieva', 'formazione', dati=request.param, admin=('Allieva', 'allieva', 'password-test')).id
    uid = Utente.query.filter_by(username='allieva').one().id
    with nello_spazio(sid):
        yield accedi(app.test_client(), 'allieva'), uid, sid


def parte_a(uid):
    import academy_parte_a as a
    for l in a.LEZIONI:
        db.session.add(ProgressoAcademy(utente_id=uid, codice=l.codice, giorno=oggi_lavoro(), evidenza='{}'))
    db.session.commit()


def post(c, url, **d):
    r = c.post(url, data={'_csrf': csrf(c), **d})
    return r


def verifica(c, codice, risposta='', atteso=302):
    r = post(c, '/academy/parte-e/verifica', codice=codice, risposta=risposta)
    assert r.status_code == atteso, re.findall(r'banner err[^>]*>([^<]+)', r.get_data(as_text=True))


def test_percorso_completo(app, allievo, monkeypatch):
    monkeypatch.setattr('requests.post', lambda *a, **k: pytest.fail('nessun collegamento'))
    monkeypatch.setattr('requests.get', lambda *a, **k: pytest.fail('nessun collegamento'))
    monkeypatch.setattr('abbonamento.invia_email', lambda *a, **k: pytest.fail('nessuna email'))
    c, uid, sid = allievo
    assert post(c, '/academy/parte-e/prepara').status_code == 409               # prima la Parte A
    parte_a(uid)
    assert post(c, '/academy/parte-e/prepara').status_code == 302
    d = e.caso()
    verifica(c, 'E02', '7,84', 409)                                             # in ordine
    verifica(c, 'E01', atteso=422)
    post(c, '/ospite-online/impostazioni', attivo='1', descrizione='Una casa fra gli ulivi', istruzioni_caparra='Con carta dal pulsante')
    verifica(c, 'E01')
    post(c, '/servizi-extra', azione='salva', nome=e.SERVIZIO, nome_en='Parking', prezzo='12', costo='2', iva_pct='22', unita='notte', reparto='servizi', attivo='1')
    verifica(c, 'E02', '10', 422)                                               # IVA dimenticata
    verifica(c, 'E02', '7,84')
    post(c, '/concorrenti', azione='esempio')
    verifica(c, 'E03', '1', 422)
    verifica(c, 'E03', str(e.indice_stasera()))
    tok, oggi = oo.sito().token, oggi_lavoro()
    sito = c.get(f'/prenota/{tok}').get_data(as_text=True)
    assert 'parte dell’ospite' in sito and 'campi-academy' in sito              # Virgilio anche sul sito
    sc = dict(tipo_id=d['tipo'], piano_id=d['piano'], arrivo=str(oggi), partenza=str(oggi + timedelta(days=1)), adulti=2, bambini=0)
    q = h.preventivo(d['tipo'], d['piano'], sc['arrivo'], sc['partenza'], 2, 0)
    ospite = dict(totale=q['totale'], nome='Anna', cognome='Online', email=e.EMAIL, condizioni='1')
    post(c, f'/prenota/{tok}/dati', **sc, **ospite)
    verifica(c, 'E04', atteso=422)                                              # senza parcheggio
    p = e.prenotazione(d)
    post(c, f'/prenotazioni/{p.id}', azione='cancella')
    post(c, f'/prenota/{tok}/dati', **sc, **ospite, servizi=str(ServizioExtra.query.one().id))
    verifica(c, 'E04')
    pid = e.prenotazione(d).id
    verifica(c, 'E05', atteso=422)
    post(c, f'/prenota/{tok}/fatto', paga='1')
    verifica(c, 'E05')

    def invia(evento):
        post(c, f'/ospite-online/prenotazione/{pid}', azione=evento)
        m = MessaggioOspite.query.filter_by(prenotazione_id=pid, evento=evento).one()
        post(c, f'/ospite-online/messaggio/{m.id}', azione='invia', oggetto=m.oggetto, testo=m.testo)
    m = MessaggioOspite.query.filter_by(prenotazione_id=pid, evento='conferma').one()
    post(c, f'/ospite-online/messaggio/{m.id}', azione='invia', oggetto=m.oggetto, testo=m.testo)
    invia('pre_arrivo')
    verifica(c, 'E06', atteso=422)                                              # la conferma inviata chiedeva ancora la caparra
    invia('conferma')
    verifica(c, 'E06')
    ci = f'/checkin/{LinkOspite.query.filter_by(prenotazione_id=pid, tipo="checkin").one().token}'
    dati = {f'{k}_{i}': v for i, x in enumerate(e.PERSONE) for k, v in x.items()}
    post(c, ci, **{**dati, 'data_nascita_1': '1986-09-03'})
    verifica(c, 'E07', atteso=422)
    post(c, ci, **dati)
    verifica(c, 'E07')
    post(c, f'/ospite-online/prenotazione/{pid}', azione='registra')
    post(c, f'/ospite-online/prenotazione/{pid}', azione=f'servizio-{ServizioRichiesto.query.filter_by(prenotazione_id=pid).one().id}')
    verifica(c, 'E08', atteso=422)
    p = db.session.get(Prenotazione, pid)
    p.camera.stato = 'pulita'
    db.session.commit()
    post(c, f'/prenotazioni/{pid}', azione='check_in')
    verifica(c, 'E08')
    cred = dict(data=str(oggi), utente='LAB001', password='prova-lab', wskey='CHIAVE-LAB')
    post(c, '/questura', azione='tabelle', **{**cred, 'password': 'sbagliata'})
    post(c, '/questura', azione='tabelle', **cred)
    post(c, '/questura', azione='converti', data=str(oggi))
    assert 'schedine corrette' in post(c, '/questura', azione='controlla', **cred).get_data(as_text=True)
    verifica(c, 'E09', atteso=422)
    post(c, '/questura', azione='invia', conferma='1', **cred)
    verifica(c, 'E09')
    assert b'SIMULAZIONE' in post(c, '/questura', azione='ricevuta', **cred).data
    post(c, '/calendari', azione='crea', canale_id=d['ota'], tipo_id=d['tipo'])
    k = e.calendario(d).id
    for _ in range(2):
        post(c, '/calendari', azione='prova', id=k)
    verifica(c, 'E10', '2', 422)
    verifica(c, 'E10', '1')
    ota = db.session.get(Canale, d['ota'])
    verifica(c, 'E11', '0', 422)
    verifica(c, 'E11', f'{db.session.get(Prenotazione, pid).importo * ota.commissione_pct / 100:.2f}')
    assert 'Parte E completata' in c.get('/academy/parte-e').get_data(as_text=True)
    from academy_docente import dettaglio, riepilogo
    riga = riepilogo(sid)[0]
    assert riga['parte_e'] == 11 and not riga['e_codice']
    lez = [x for x in dettaglio(uid)['lezioni'] if x['parte'] == 'Parte E']
    assert len(lez) == 11 and all(x['quando'] for x in lez) and sum(x['errori'] for x in lez) == 11


def test_docente_sblocca_e_settimana_chiude_la_parte_e(app, allievo):
    from academy_docente import sblocca
    import academy_settimana as s
    c, uid, sid = allievo
    parte_a(uid)
    e.prepara(uid)
    db.session.commit()
    with pytest.raises(ValueError):
        sblocca(sid, uid, 'E02', 'motivo valido', 'Docente')
    sblocca(sid, uid, 'E01', 'motivo valido', 'Docente')
    assert list(e.fatti(uid)) == ['E01']
    db.session.query(type(ProgressoAcademy.query.first())).filter_by(codice='E01').delete()
    from models import CasoAcademyE
    CasoAcademyE.query.delete()
    db.session.commit()
    s.prepara(uid)
    with pytest.raises(ValueError, match='settimana'):
        e.prepara(uid)


def test_guida_torna_alla_parte_aperta(app, allievo):
    c, uid, _ = allievo
    parte_a(uid)
    e.prepara(uid)
    db.session.commit()
    c.get('/academy/parte-e')
    assert 'E01 · Parte E' in c.get('/ospite-online/impostazioni').get_data(as_text=True)
    c.get('/academy/parte-b')
    assert 'E01 · Parte E' not in c.get('/ospite-online/impostazioni').get_data(as_text=True)


def test_questura_di_prova_regole():
    import questura_prova as q
    with pytest.raises(h.Errore):
        q.token({'utente': 'LAB001', 'password': 'x', 'wskey': 'y'})
    assert q.righe(['corta'])[0][0] is False
    assert INIZIO and SchedinaInviata
