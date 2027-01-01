"""Il docente vede gli allievi Academy e può sbloccare una lezione resa irrecuperabile."""
import hotel as h
from academy import oggi_lavoro
from conftest import accedi
from models import Prenotazione, Utente, db
from piattaforma import crea_spazio
from spazi import nello_spazio


def _token(c):
    c.get('/password')
    with c.session_transaction() as s:
        return s['_csrf']


def test_monitor_e_sblocco(app):
    from academy_parte_a import caso, progressi, valida
    sid = crea_spazio('Classe Academy', 'formazione', dati='academy_tenuta', admin=('Anna Allieva', 'anna-acc', 'password-test')).id
    altro = crea_spazio('Altra Academy', 'formazione', dati='academy_tenuta', admin=('Bruno Allievo', 'bruno-acc', 'password-test')).id
    c, doc = accedi(app.test_client(), 'anna-acc'), accedi(app.test_client())
    t, td = _token(c), _token(doc)
    assert c.post('/academy/parte-a/prepara', data={'_csrf': t}).status_code == 302
    pagina = doc.get('/docente').data.decode()
    assert 'Anna Allieva' in pagina and 'Bruno Allievo' in pagina and 'Sblocca A' not in pagina
    with nello_spazio(sid):
        uid = Utente.query.filter_by(username='anna-acc').one().id
        d = caso()
    f = d['a01']
    c.post('/prenotazioni/nuova', data={'_csrf': t, **{k: str(v) for k, v in f.items() if k != 'rif'}, 'rif_canale': f['rif'], 'stato': 'confermata'})

    def sblocca(cl, tok, codice, motivo='Pratica annullata per errore', spazio=sid):
        return cl.post('/docente/academy-sblocca', data={'_csrf': tok, 'spazio_id': spazio, 'utente_id': uid, 'codice': codice, 'motivo': motivo},
                       follow_redirects=True)

    assert 'si può sempre rifare' in sblocca(doc, td, 'A01').data.decode()
    assert c.post('/academy/parte-a/verifica', data={'_csrf': t, 'codice': 'A01'}).status_code == 302
    # l'allievo annulla la pratica dell'overbooking: senza docente la lezione A03 non è più superabile
    with nello_spazio(sid):
        h.cancella(db.session.get(Prenotazione, d['overbooking']))
        db.session.commit()
        prima = Prenotazione.query.count(), oggi_lavoro()
        assert not valida('A03', d, progressi(uid))[0]
    assert sblocca(c, t, 'A02').status_code == 403
    sblocca(doc, td, 'A03')                    # non è la corrente
    sblocca(doc, td, 'A02', motivo=' ')        # manca il motivo
    sblocca(doc, td, 'A02', spazio=altro)      # allievo di un altro spazio
    with nello_spazio(sid):
        assert set(progressi(uid)) == {'A01'}
    assert 'Lezione A02 sbloccata' in sblocca(doc, td, 'A02').data.decode()
    pagina = sblocca(doc, td, 'A03').data.decode()
    assert 'A03 sbloccata: Pratica annullata per errore' in pagina
    with nello_spazio(sid):
        assert set(progressi(uid)) == {'A01', 'A02', 'A03'}
        assert (Prenotazione.query.count(), oggi_lavoro()) == prima
    assert 'A04' in c.get('/academy/parte-a').data.decode()
    def supera(codice):
        from academy_docente import RIPETIBILI
        from models import ProgressoAcademy
        r = sblocca(doc, td, codice)
        if codice not in RIPETIBILI:
            assert f'Lezione {codice} sbloccata' in r.data.decode(), codice
            return
        assert 'si può sempre rifare' in r.data.decode(), codice
        with nello_spazio(sid):      # nel test la si dà per fatta: il percorso reale è provato altrove
            db.session.add(ProgressoAcademy(utente_id=uid, codice=codice, giorno=oggi_lavoro(), evidenza='{}'))
            db.session.commit()

    # tutte le guide, e ogni pulsante che propongono, si aprono anche dopo gli sblocchi
    from html import unescape
    import re

    def pulsanti(parte):
        pagina = c.get(f'/academy/parte-{parte}').data.decode()
        blocco = pagina.split('<div class="academy-actions">')[1].split('</div>')[0]
        for url in re.findall(r'href="([^"]+)"', blocco):
            assert c.get(unescape(url)).status_code == 200, url

    for n in range(4, 13):
        pulsanti('a')
        supera(f'A{n:02}')
        assert c.get('/academy/parte-a').status_code == 200 and c.get('/oggi').status_code == 200
    assert c.post('/academy/parte-b/prepara', data={'_csrf': t}).status_code == 302
    for n in range(1, 13):
        pulsanti('b')
        supera(f'B{n:02}')
    assert 'Parte B completata' in c.get('/academy/parte-b').data.decode()
    assert 'Parte C' in doc.get('/docente').data.decode()
    assert c.get('/academy/parte-c').status_code == 200


def test_importazione_ota_ripetibile_solo_in_academy(app):
    from datetime import timedelta
    from academy import INIZIO
    from models import Canale, PianoTariffario, TipoCamera
    sid = crea_spazio('Ripeti OTA', 'formazione', dati='academy_tenuta', admin=('Carla Allieva', 'carla-acc', 'password-test')).id
    c = accedi(app.test_client(), 'carla-acc')
    with nello_spazio(sid):
        corpo = dict(canale_id=Canale.query.filter_by(tipo='ota').first().id, tipo_id=TipoCamera.query.first().id,
                     piano_id=PianoTariffario.query.filter_by(codice='RO').one().id, arrivo=str(INIZIO + timedelta(days=40)),
                     partenza=str(INIZIO + timedelta(days=41)), riferimento='OTA-RIPETI', cognome='Demo', nome='Prova')
    url = '/api/channel-manager/prenotazione'
    primo = c.post(url, json=corpo).json
    assert c.post(url, json=corpo).json.get('duplicato')
    with nello_spazio(sid):
        h.cancella(db.session.get(Prenotazione, primo['id']))
        db.session.commit()
    secondo = c.post(url, json=corpo).json
    assert secondo['ok'] and secondo['id'] != primo['id'] and not secondo.get('duplicato')
    assert c.post(url, json=corpo).json['id'] == secondo['id']


def test_da_oggi_si_torna_alla_lezione_corrente(app):
    from datetime import date
    from models import ProgressoAcademy
    from academy_parte_a import LEZIONI as A
    from academy_parte_b import LEZIONI as B
    sid = crea_spazio('Ripresa', 'formazione', dati='academy_tenuta', admin=('Dora Allieva', 'dora-acc', 'password-test')).id
    c = accedi(app.test_client(), 'dora-acc')

    def segna(lezioni):
        with nello_spazio(sid):
            uid = Utente.query.filter_by(username='dora-acc').one().id
            db.session.add_all([ProgressoAcademy(utente_id=uid, codice=l.codice, giorno=date.today(), evidenza='{}') for l in lezioni])
            db.session.commit()

    assert 'Continua con Virgilio: A01' in c.get('/oggi').data.decode()
    segna(A)
    pagina = c.get('/oggi').data.decode()
    assert 'Continua con Virgilio: B01' in pagina and 'href="/academy/parte-b"' in pagina
    segna(B)
    assert 'Continua con Virgilio: C01' in c.get('/oggi').data.decode()
    assert 'Continua con Virgilio' not in accedi(app.test_client()).get('/oggi').data.decode()


def test_a01_spiega_che_il_preventivo_va_confermato(app):
    from academy_parte_a import caso
    sid = crea_spazio('Preventivi', 'formazione', dati='academy_tenuta', admin=('Elio Allievo', 'elio-acc', 'password-test')).id
    c = accedi(app.test_client(), 'elio-acc')
    t = _token(c)
    c.post('/academy/parte-a/prepara', data={'_csrf': t})

    def verifica():
        return c.post('/academy/parte-a/verifica', data={'_csrf': t, 'codice': 'A01'})

    assert 'Non trovo nessuna prenotazione' in verifica().data.decode()
    with nello_spazio(sid):
        f = caso()['a01']
    c.post('/prenotazioni/nuova', data={'_csrf': t, **{k: str(v) for k, v in f.items() if k != 'rif'}, 'rif_canale': f['rif'], 'stato': 'preventivo'})
    r = verifica()
    assert r.status_code == 422 and 'ancora un preventivo' in r.data.decode()
    with nello_spazio(sid):
        pid = Prenotazione.query.filter_by(rif_canale=f['rif']).one().id
    c.post(f'/prenotazioni/{pid}', data={'_csrf': t, 'azione': 'conferma'})
    assert verifica().status_code == 302
