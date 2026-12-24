"""Il corso dall'inizio alla fine, come lo farebbe un allievo: ogni passo deve essere fattibile e verificato."""
import re
from datetime import date, timedelta

import controllo as ctl
from models import Camera, Prenotazione, TipoCamera, db

OGGI = date.today()


def _tok(c, url='/prenotazioni/nuova'):
    return re.search(r'name="_csrf" value="([^"]+)"', c.get(url).data.decode()).group(1)


def test_corso_completo(app, client):
    t = _tok(client, '/spazi')
    html = client.post('/spazi', data={'_csrf': t, 'azione': 'classe', 'corso': 'Hotel management', 'prefisso': 'al', 'numero': '1'}).data.decode()
    u, pw = re.findall(r'<td><b>(al\d+)</b></td><td><code>([^<]+)</code>', html)[0]
    s = app.test_client()
    s.get('/login')
    with s.session_transaction() as session:
        token = session['_csrf']
    s.post('/login', data={'username': u, 'password': pw, '_csrf': token})
    tk = _tok(s)
    stato = lambda: s.get('/api/tutor').get_json()   # noqa: E731

    def passo(atteso):
        st = stato()
        assert st['indice'] == atteso, (st['indice'], st.get('passo', {}).get('titolo'), st.get('esito'))

    def verifica(**kw):
        r = s.post('/api/tutor/verifica', json=kw).get_json()
        return r

    def post(url, **dati):
        return s.post(url, data={'_csrf': tk, **dati})

    from corso import LEZIONI, PASSI
    from virgilio import INTRODUZIONI, PERCHE
    assert len(LEZIONI) == len(INTRODUZIONI) == 10
    assert len(PASSI) == len(PERCHE) == 41
    lezioni = stato()['lezioni']
    assert all(l['introduzione']['titolo'] and l['introduzione']['obiettivi'] and l['introduzione']['risultato'] for l in lezioni)
    assert stato()['passo']['perche'] == PERCHE[0]
    h = s.get('/oggi').data.decode()
    assert 'id="virgilio-slide"' in h and 'Virgilio' in h and 'tutor.js' in h
    passo(0); verifica()
    post('/struttura', sez='parametri', azione='parametri', nome_struttura='Hotel Le Logge – Anna Bianchi'); passo(2)
    post('/struttura', sez='tipo', azione='salva', codice='TRP', nome='Tripla', posti_base='2', posti_max='3', prezzo_base='175',
         supplemento_persona='35', costo_variabile='28', ordine='4'); passo(3)
    trp = re.search(r'<option value="(\d+)">Tripla</option>', s.get('/struttura?sez=camera').data.decode()).group(1)
    post('/struttura', sez='camera', azione='camere_serie', tipo_id=trp, da='401', a='402'); passo(4)
    post('/struttura', sez='piano', azione='salva', codice='LS', nome='Soggiorno lungo', variazione_pct='-10', colazione='1', prezzo_colazione='12',
         costo_colazione='4,5', rimborsabile='1', giorni_cancellazione='3', caparra_pct='0', attivo='1'); passo(5)
    d0 = OGGI + timedelta(days=30)
    post('/struttura', sez='evento', azione='salva', nome='Congresso medico', dal=d0.isoformat(), al=(d0 + timedelta(days=2)).isoformat(), impatto_pct='30'); passo(6)
    post('/struttura', sez='restrizione', azione='salva', data=d0.isoformat(), tipo_id='', min_notti='3'); passo(7)
    # prenotazioni
    form = s.get('/prenotazioni/nuova').data.decode()

    def opz(nome, inizio):
        sel = re.search(rf'<select name="{nome}"[^>]*>(.*?)</select>', form, re.S).group(1)
        return next(k for k, v in re.findall(r'<option value="(\d+)"[^>]*>([^<]+)</option>', sel) if v.startswith(inizio))
    flex, tel = opz('piano_id', 'Flessibile'), opz('canale_id', 'Telefono')
    dv = OGGI + timedelta(days=14)
    post('/prenotazioni/nuova', arrivo=dv.isoformat(), partenza=(dv + timedelta(days=3)).isoformat(), adulti='2', bambini='1', tipo_id=trp,
         piano_id=flex, canale_id=tel, cognome='Verdi', nome='Paolo', stato='preventivo'); passo(8)
    html = s.get('/prenotazioni?stato=preventivo&q=verdi').data.decode()
    pid = re.search(r'href="/prenotazioni/(\d+)">H', html).group(1)
    post(f'/prenotazioni/{pid}', azione='conferma'); passo(9)
    std = opz('tipo_id', 'Doppia Standard')
    from hotel import preventivo
    from spazi import nello_spazio
    with nello_spazio(_spazio(app, u)):
        dg = next(OGGI + timedelta(days=k) for k in range(21, 80)
                  if preventivo(int(std), int(flex), OGGI + timedelta(days=k), OGGI + timedelta(days=k + 2))['minimo_disponibili'] >= 3)
    post('/prenotazioni/nuova', arrivo=dg.isoformat(), partenza=(dg + timedelta(days=2)).isoformat(), adulti='2', tipo_id=std, piano_id=flex,
         canale_id=tel, cognome='Coro di Siena', gruppo='Coro', quante='3'); passo(10)
    pl = s.get(f'/api/planner?da={dv.isoformat()}').get_json()
    c402 = next(c['id'] for c in pl['camere'] if c['numero'] == '402')
    verdi = next(p for p in pl['prenotazioni'] if p['id'] == int(pid))
    if verdi['camera_id'] != c402:
        assert s.post(f'/api/prenotazioni/{pid}/sposta', json={'camera_id': c402}).get_json()['ok']
    passo(11)
    # front office
    oggi_html = s.get('/oggi').data.decode()
    arrivo = re.search(r'href="/prenotazioni/(\d+)#alloggiati">Check-in', oggi_html).group(1)
    sch = s.get(f'/prenotazioni/{arrivo}').data.decode()
    tot, persone = map(int, re.search(r'Alloggiati \((\d+) di (\d+)\)', sch).groups())
    post(f'/prenotazioni/{arrivo}', azione='alloggiato_da_ospite')
    for i in range(persone - 1):
        post(f'/prenotazioni/{arrivo}', azione='alloggiato', cognome='Ospite', nome=f'N{i}', tipo='19')
    if 'da assegnare' in sch:
        post(f'/prenotazioni/{arrivo}', azione='camera')
    # La pulizia del giorno dipende dal calendario del dataset dimostrativo.
    # Esegui l'operazione reale di housekeeping, senza aggirare il vincolo.
    from models import Prenotazione
    with nello_spazio(_spazio(app, u)):
        p_arrivo = db.session.get(Prenotazione, int(arrivo))
        camera_id = p_arrivo.camera_id
        sporca = p_arrivo.camera and p_arrivo.camera.stato == 'sporca'
    if sporca:
        assert s.post(f'/api/camere/{camera_id}/stato', json={'stato': 'pulita'}).get_json()['ok']
    post(f'/prenotazioni/{arrivo}', azione='check_in'); passo(12)
    post(f'/prenotazioni/{arrivo}', azione='addebito', reparto='ristorante', descrizione='Cena', quantita='2', prezzo='35', iva='10', costo='22'); passo(13)
    partenza = re.search(r'href="/prenotazioni/(\d+)#conto">Conto e check-out', s.get('/oggi').data.decode()).group(1)
    saldo = re.search(r'name="importo" value="([\d.]+)"', s.get(f'/prenotazioni/{partenza}').data.decode())
    if saldo:
        post(f'/prenotazioni/{partenza}', azione='pagamento', token_pagamento=re.search(r'name="token_pagamento" value="([^"]+)"', s.get(f'/prenotazioni/{partenza}').data.decode()).group(1), importo=saldo.group(1), metodo='carta')
    post(f'/prenotazioni/{partenza}', azione='check_out'); passo(14)
    hk = s.get('/housekeeping').data.decode()
    num = re.search(r'Camera (\d+)', s.get(f'/prenotazioni/{partenza}/conto').data.decode()).group(1)
    cid = re.search(rf'id="cam-(\d+)">\s*<div class="bar" style="margin:0"><span class="num">{num}<', hk).group(1)
    assert s.post(f'/api/camere/{cid}/stato', json={'stato': 'pulita'}).get_json()['ok']; passo(15)
    fut = re.findall(r'href="/prenotazioni/(\d+)">H', s.get(f'/prenotazioni?stato=confermata&da={(OGGI + timedelta(days=5)).isoformat()}').data.decode())
    post(f'/prenotazioni/{fut[-1]}', azione='cancella'); passo(16)
    # DynaPrice
    verifica(); passo(17)
    g = s.get('/revenue').data.decode()
    tipi = sorted(set(re.findall(r'data-tipo="(\d+)"', g)))
    prezzi = [{'tipo_id': int(ti), 'data': (OGGI + timedelta(days=k)).isoformat(), 'prezzo': 150} for k in range(14) for ti in tipi]
    assert s.post('/api/revenue/applica', json={'prezzi': prezzi}).get_json()['ok']; passo(18)
    s.post('/revenue/simula', data={'_csrf': tk, 'giorni': '7'}); passo(19)
    verifica(); passo(20)
    verifica(); passo(21)
    # domande di controllo di gestione: prima sbagliata, poi giusta
    assert verifica(risposta='1')['indice'] == 21
    with nello_spazio(_spazio(app, u)):
        primo = OGGI.replace(day=1)
        r = ctl.analisi((primo - timedelta(days=1)).replace(day=1), primo)
        revpar = r['kpi']['revpar']
        peggiore = min(r['canali'].items(), key=lambda kv: kv[1]['margine_notte'])[0]
    assert verifica(risposta=f'{revpar:.2f}'.replace('.', ','))['indice'] == 22
    verifica(risposta=peggiore)
    passo(23)
    # Lezioni 7 e 8: invio, importazione, cancellazione e recupero OTA;
    # le operazioni avanzano il tutor direttamente, senza dover tornare a Oggi.
    verifica(); passo(24)
    from models import Canale, PianoTariffario
    with nello_spazio(_spazio(app, u)):
        ota = Canale.query.filter_by(tipo='ota', attivo=True).first().id
        piano = PianoTariffario.query.filter_by(attivo=True).first().id
        tipo = TipoCamera.query.filter_by(codice='TRP').first().id
    payload = {'canale_id': ota, 'giorni': 2, 'simula_errore': False}
    assert s.post('/api/ota-lab/sincronizza', json=payload).status_code == 200
    passo(25)
    arrivo_ota = OGGI + timedelta(days=120)
    dati = {'canale_id': ota, 'tipo_id': tipo, 'piano_id': piano,
            'riferimento': 'OTA-CORSO-001', 'cognome': 'Collaudo',
            'arrivo': arrivo_ota.isoformat(), 'partenza': (arrivo_ota+timedelta(days=2)).isoformat()}
    assert s.post('/api/channel-manager/prenotazione', json=dati).status_code == 201
    passo(26)
    assert s.post('/api/channel-manager/cancella', json={'canale_id': ota, 'riferimento': dati['riferimento']}).status_code == 200
    passo(27)
    errore = s.post('/api/ota-lab/sincronizza', json={**payload, 'simula_errore': True})
    assert errore.status_code == 503
    passo(28)
    assert s.post('/api/ota-lab/recupera', json={'evento_id': errore.get_json()['evento_id']}).status_code == 200
    passo(29)
    verifica(risposta='Disponibilità, tariffe e prenotazioni'); passo(30)
    assert s.get('/revenue/ml').status_code == 200
    verifica(); passo(31)
    verifica(risposta='MAE: errore medio assoluto sullo storico di validazione'); passo(32)
    verifica(); passo(33)
    assert s.get('/controllo/budget?giorni=7&occupazione=75&adr=100').status_code == 200
    verifica(); passo(34)
    with nello_spazio(_spazio(app, u)):
        _, budget = ctl.budget_forecast(OGGI, 7, 75.0, 100.0)
    assert verifica(risposta='0')['indice'] == 34
    verifica(risposta=f"{budget['budget']:.2f}"); passo(35)
    fine = verifica(risposta=f"{budget['forecast'] - budget['budget']:.2f}")
    assert not fine['finito'] and fine['indice'] == 36 and fine['totale'] == 41
    with nello_spazio(_spazio(app, u)):
        p = Prenotazione.query.filter_by(stato='partita').filter(Prenotazione.checkin_il.is_not(None)).order_by(Prenotazione.checkin_il).first()
        giorno = p.checkin_il.date()
        mese = giorno.strftime('%Y-%m')
        pid = p.id
    assert s.get(f'/alloggiati?data={giorno.isoformat()}&formato=txt').status_code == 200
    passo(37)
    assert s.get(f'/adempimenti?mese={mese}&formato=istat').status_code == 200
    passo(38)
    assert post(f'/adempimenti/{pid}/documento', conferma='1').status_code == 302
    passo(39)
    assert s.get(f'/adempimenti?anno={giorno.year}&formato=imposta').status_code == 200
    passo(40)
    assert 'mancano' in s.post('/oggi/chiusura', data={'_csrf': tk, 'conferma': '1'}, follow_redirects=True).data.decode()
    passo(40)
    post('/oggi/colleghi', conferma='1'); passo(40)
    post('/oggi/chiusura', conferma='1')
    assert stato()['finito'] and stato()['indice'] == 41
    assert s.get('/docente').status_code == 403
    monitor = client.get('/docente')
    assert monitor.status_code == 200 and u.encode() in monitor.data and b'41' in monitor.data
    # Il docente salva una valutazione reale, la rilegge e la esporta.
    token_docente = _tok(client, '/docente')
    sid = _spazio(app, u)
    dati_voto = {'spazio_id': sid, 'voto': '9.5', 'stato': 'completato',
                 'commento': 'Collaudo docente CI'}
    assert s.post('/docente', data={'_csrf': tk, **dati_voto}).status_code == 403
    assert client.post('/docente', data=dati_voto).status_code == 400
    assert client.post('/docente', data={'_csrf': token_docente, **dati_voto}).status_code == 302
    assert b'Collaudo docente CI' in client.get('/docente').data
    csv_docente = client.get('/docente?formato=csv')
    assert csv_docente.status_code == 200
    assert csv_docente.mimetype == 'text/csv'
    assert b'9.5;completato;Collaudo docente CI' in csv_docente.data
    from models import ValutazioneCorso
    with nello_spazio(sid):
        v = ValutazioneCorso.query.one()
        assert v.voto == 9.5 and v.stato == 'completato'
    from corso import d_ml
    assert d_ml('MAE: non misura errore medio assoluto sul test')[0] is False
    assert d_ml('MAE: errore medio assoluto sul campione di validazione')[0] is True

    # Simula un corso in cui il calendario non offre più arrivi per oggi.
    from models import Impostazione
    with nello_spazio(_spazio(app, u)):
        Impostazione.scrivi('tutor_passo', '11')
        for p in Prenotazione.query.filter_by(arrivo=OGGI, stato='confermata').all():
            p.stato = 'no_show'
        db.session.commit()
        numero_prima = Prenotazione.query.count()
    assert b'Prepara il caso di arrivo' in s.get('/oggi').data
    assert post('/oggi/caso-didattico').status_code == 302
    assert post('/oggi/caso-didattico').status_code == 302
    with nello_spazio(_spazio(app, u)):
        assert Prenotazione.query.count() == numero_prima + 1
        assert Prenotazione.query.filter_by(rif_canale=f'LAB-Arrivo-{OGGI.isoformat()}').one().stato == 'confermata'


def _spazio(app, username):
    from models import Utente
    return Utente.query.filter_by(username=username).first().spazio_id
