"""Parte E — L'hotel online: l'allievo è prima la struttura, poi l'ospite, poi la reception. Una sola storia, verificata nel PMS."""
import json
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

import concorrenti as co
import hotel as h
import ospite_online as oo
from academy import academy_attiva, oggi_lavoro
from academy_parte_a import Lezione, progressi as progressi_a
from models import (Canale, CalendarioPortale, CasoAcademyE, CheckinOnline, LinkOspite, MessaggioOspite, PianoTariffario, Prenotazione,
                    ProgressoAcademy, SchedinaInviata, ServizioExtra, ServizioRichiesto, TipoCamera, db)

SERVIZIO = 'Parcheggio LAB'
EMAIL = 'anna.online@example.invalid'
PERSONE = (dict(nome='Anna', cognome='Online', sesso='F', data_nascita='1988-04-12', luogo_nascita='Firenze', provincia_nascita='FI', stato_nascita='Italia',
                cittadinanza='Italia', tipo_documento="Carta d'identità", numero_documento='LAB-ANNA', luogo_rilascio='Firenze'),
           dict(nome='Karl', cognome='Online', sesso='M', data_nascita='1986-09-30', stato_nascita='Germania', cittadinanza='Germania'))
LEZIONI = (
    Lezione('E01', 'Accendi il sito dell’hotel', 'Prepara la pagina dove l’ospite prenota senza intermediari.'),
    Lezione('E02', 'Un servizio extra in vendita', 'Proponi un servizio a chi prenota e calcola che cosa resta all’hotel.'),
    Lezione('E03', 'I prezzi dei concorrenti', 'Confronta il tuo prezzo di stasera con quello del mercato.'),
    Lezione('E04', 'Prenota come un ospite', 'Mettiti dall’altra parte: cerca, scegli e prenota dal sito.'),
    Lezione('E05', 'La caparra online', 'Paga la caparra e guarda la camera passare da bloccata a confermata.'),
    Lezione('E06', 'I messaggi all’ospite', 'Prepara, rileggi e invia conferma e promemoria.'),
    Lezione('E07', 'Il check-in online', 'Compila da casa i dati degli ospiti, come farebbe Anna.'),
    Lezione('E08', 'L’arrivo alla reception', 'Registra i dati ricevuti, metti in conto il servizio e fai entrare gli ospiti.'),
    Lezione('E09', 'L’invio alla Questura', 'Trasforma i nomi in codici, controlla e invia le schedine al portale di prova.'),
    Lezione('E10', 'Il calendario di un portale', 'Scambia le date occupate ed evita di vendere due volte la stessa camera.'),
    Lezione('E11', 'Quanto vale una vendita diretta', 'Calcola la commissione che l’hotel non ha pagato.'),
)
INDICE = {l.codice: l for l in LEZIONI}


def fatti(uid):
    return {r.codice: json.loads(r.evidenza) for r in ProgressoAcademy.query.filter_by(utente_id=uid).filter(ProgressoAcademy.codice.in_(tuple(INDICE))).all()}


def caso():
    r = CasoAcademyE.query.first()
    return json.loads(r.dati) if r else None


def disponibile(uid):
    return len(progressi_a(uid)) == 12


def _offerta():
    """Tipologia e piano con caparra, vendibili stanotte per due persone."""
    oggi = oggi_lavoro()
    for r in oo.offerte(oggi, oggi + timedelta(days=1), 2, 0):
        for x in r['tariffe']:
            if x['q']['caparra'] > 0:
                return r['tipo'], x['piano']
    return None


def prepara(uid):
    import academy_settimana as s
    if not academy_attiva() or not disponibile(uid):
        raise ValueError('Completa prima tutte le lezioni A01–A12.')
    h.blocca_spazio()
    if caso():
        return caso()
    if s.turno_corrente():
        raise ValueError('Hai la settimana di lavoro in corso: finiscila, poi torna qui.')
    off = _offerta()
    if not off:
        raise ValueError('Stanotte non c’è una camera vendibile dal sito con caparra. Chiudi la giornata da «Oggi» e riprova.')
    ota = Canale.query.filter(Canale.tipo == 'ota', Canale.attivo.is_(True), Canale.commissione_pct > 0).order_by(Canale.id).first()
    if not ota:
        raise ValueError('Serve un canale OTA attivo con una commissione.')
    d = dict(tipo=off[0].id, piano=off[1].id, ota=ota.id, giorno=str(oggi_lavoro()))
    db.session.add(CasoAcademyE(dati=json.dumps(d)))
    db.session.flush()
    return d


# ---------------- lettura del PMS ----------------

def prenotazione(d):
    """L'ultima prenotazione di Anna fatta dal sito, per una notte, con la camera e il piano della lezione."""
    from models import Ospite
    for p in Prenotazione.query.join(Ospite, Ospite.id == Prenotazione.ospite_id).filter(
            Ospite.email == EMAIL, Prenotazione.rif_canale == oo.RIF_SITO, Prenotazione.stato != 'cancellata').order_by(Prenotazione.id.desc()).all():
        if (p.tipo_id, p.piano_id, p.adulti, p.bambini, p.notti) == (d['tipo'], d['piano'], 2, 0, 1) and (p.arrivo == oggi_lavoro() or p.stato in ('in_casa', 'partita')):
            return p
    return None


def servizio():
    s = ServizioExtra.query.filter_by(nome=SERVIZIO).first()
    return s if s and (s.prezzo, s.costo, s.iva_pct, s.unita, s.reparto, s.attivo) == (12, 2, 22, 'notte', 'servizi', True) else None


def messaggio(p, evento):
    return MessaggioOspite.query.filter_by(prenotazione_id=p.id, evento=evento).first() if p else None


def conferma_giusta(p):
    """La conferma va preparata dopo il pagamento: prima chiede ancora la caparra."""
    m = messaggio(p, 'conferma')
    return m if m and 'serve la caparra' not in m.testo else None


def _num(v):
    try:
        return Decimal(str(v or '').replace('€', '').replace('%', '').replace(',', '.').strip())
    except ArithmeticError:
        return None


def _cent(v):
    return Decimal(str(v)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)


def margine_servizio():
    """Prezzo senza IVA meno costo."""
    return _cent(Decimal(12) / Decimal('1.22') - 2)


def indice_stasera():
    t = co.tabella(oggi_lavoro(), 1)
    return t['righe'][0]['indice'] if t['righe'] and t['concorrenti'] else None


def calendario(d):
    return CalendarioPortale.query.filter_by(canale_id=d['ota'], tipo_id=d['tipo']).first()


def arrivate(c):
    return Prenotazione.query.filter(Prenotazione.rif_canale.like(f'ICAL-{c.id}-%')).count() if c else 0


def persone_giuste(righe):
    vere = {(x['cognome'], x['nome'], x['sesso'], x['data_nascita']) for x in PERSONE}
    return {(x['cognome'].strip().capitalize(), x['nome'].strip().capitalize(), x['sesso'], str(x['data_nascita'])) for x in righe} == vere


def valida(codice, d, risposta='', evidenze=None):
    def esito(ok, msg, **prove):
        return bool(ok), 'Operazione riscontrata nel PMS.' if ok else msg, {'codice': codice, **prove}
    s, p = oo.sito(), prenotazione(d)
    pid = p.id if p else None
    if codice == 'E01':
        return esito(s and s.attivo and len(s.descrizione or '') >= 10 and len(s.istruzioni_caparra or '') >= 10,
                     'Accendi la pagina, scrivi una presentazione e spiega come si versa la caparra (almeno dieci lettere ciascuna).')
    if codice == 'E02':
        if not servizio():
            return esito(False, f'Salva il servizio «{SERVIZIO}» con prezzo 12, costo 2, IVA 22%, a notte, reparto Servizi, in vendita.')
        v = _num(risposta)
        return esito(v is not None and abs(v - margine_servizio()) <= Decimal('.01'),
                     'Il servizio è giusto, il calcolo no: togli l’IVA dal prezzo (12 ÷ 1,22), poi togli il costo.', margine=str(margine_servizio()))
    if codice == 'E03':
        i = indice_stasera()
        if i is None:
            return esito(False, 'Carica i tre hotel inventati nella pagina Concorrenti.')
        return esito(_num(risposta) == i, 'Scrivi il numero della colonna Indice, nella riga di stasera.', indice=i)
    if codice == 'E04':
        r = ServizioRichiesto.query.filter_by(prenotazione_id=pid, nome=SERVIZIO).first() if p else None
        return esito(p and r, 'Prenota dal sito con i dati indicati, per stanotte, e spunta il parcheggio. Se hai sbagliato, annulla la prenotazione dalla sua scheda e rifalla.', prenotazione_id=pid)
    if codice == 'E05':
        pagato = sum(x.importo for x in p.pagamenti) if p else 0
        return esito(p and p.stato in ('confermata', 'in_casa', 'partita') and p.caparra and pagato >= p.caparra - .005,
                     'La prenotazione deve risultare confermata, con la caparra incassata.', prenotazione_id=pid)
    if codice == 'E06':
        c, a = conferma_giusta(p), messaggio(p, 'pre_arrivo')
        return esito(c and c.stato == 'simulato' and a and a.stato == 'simulato',
                     'Devono risultare inviati due messaggi: la conferma preparata dopo il pagamento e il promemoria prima dell’arrivo.', prenotazione_id=pid)
    if codice == 'E07':
        r = CheckinOnline.query.filter_by(prenotazione_id=pid).first() if p else None
        if r and r.stato == 'ricevuto':
            ok = persone_giuste(json.loads(r.dati))
        else:
            ok = bool(r and r.stato == 'registrato' and persone_giuste([dict(cognome=a.cognome, nome=a.nome, sesso=a.sesso, data_nascita=a.data_nascita) for a in p.alloggiati]))
        return esito(ok, 'Manda il check-in online con i dati esatti di Anna e Karl. Se hai sbagliato, riapri il link e premi «Correggi i dati».', prenotazione_id=pid)
    if codice == 'E08':
        r = ServizioRichiesto.query.filter_by(prenotazione_id=pid, nome=SERVIZIO, in_conto=True).first() if p else None
        return esito(p and p.stato in ('in_casa', 'partita') and len(p.alloggiati) == 2 and r,
                     'Servono tre cose nella scheda: dati online registrati, parcheggio messo in conto, check-in fatto.', prenotazione_id=pid)
    if codice == 'E09':
        ids = {a.id for a in p.alloggiati} if p else set()
        n = SchedinaInviata.query.filter(SchedinaInviata.alloggiato_id.in_(ids or {0}), SchedinaInviata.stato == 'acquisita').count()
        return esito(ids and n == len(ids), 'Le schedine di Anna e Karl devono risultare acquisite dal portale di prova.', schedine=n)
    if codice == 'E10':
        c = calendario(d)
        if not arrivate(c):
            return esito(False, 'Crea il collegamento e premi «Ricevi il calendario di prova».')
        return esito(_num(risposta) == arrivate(c), 'Leggi il calendario di prova una seconda volta: quante prenotazioni ci sono in tutto da quel portale?', prenotazioni=arrivate(c))
    if codice == 'E11':
        ota = Canale.query.filter_by(id=d['ota']).first()
        if not p or not ota:
            return esito(False, 'La prenotazione di Anna deve essere ancora presente.')
        atteso = _cent(Decimal(str(p.importo)) * Decimal(str(ota.commissione_pct)) / 100)
        v = _num(risposta)
        return esito(v is not None and abs(v - atteso) <= Decimal('.01'), 'Moltiplica il solo soggiorno di Anna per la percentuale del portale. Parcheggio e imposta di soggiorno non contano.',
                     prenotazione_id=pid, commissione=str(atteso))
    return esito(False, 'Lezione non disponibile.')


def verifica(uid, codice, risposta=''):
    if not academy_attiva() or not disponibile(uid):
        return 409, 'Completa prima la Parte A.'
    h.blocca_spazio()
    d, xs = caso(), fatti(uid)
    if not d:
        return 409, 'Prepara la Parte E.'
    if codice in xs:
        return 200, 'Lezione già verificata.'
    l = next((x for x in LEZIONI if x.codice not in xs), None)
    if not l or codice != l.codice:
        return 409, 'Completa prima la lezione corrente.'
    ok, msg, prove = valida(codice, d, risposta, xs)
    if not ok:
        return 422, msg
    db.session.add(ProgressoAcademy(utente_id=uid, codice=codice, giorno=oggi_lavoro(), evidenza=json.dumps(prove, ensure_ascii=False)))
    db.session.flush()
    return 200, msg


# ---------------- guida ----------------

def guida(uid):
    from flask import url_for
    d, xs = caso(), fatti(uid)
    l = next((x for x in LEZIONI if x.codice not in xs), None)
    r = dict(parte='E', verifica_endpoint='academy_e.verifica_lezione', lezione=l, fatti=xs, codici=LEZIONI, pronto=bool(d), sbloccata=disponibile(uid),
             passi=[], link=[], risposta=False, pending=[])
    if not d or not l:
        return r
    t, piano, ota = TipoCamera.query.filter_by(id=d['tipo']).first(), PianoTariffario.query.filter_by(id=d['piano']).first(), Canale.query.filter_by(id=d['ota']).first()
    p, s, oggi = prenotazione(d), oo.sito(), oggi_lavoro()
    stanotte = f'{oggi:%d/%m/%Y}', f'{oggi + timedelta(days=1):%d/%m/%Y}'
    passi = r['passi'].append

    def link(nome, endpoint, ancora='', **kw):
        r['link'].append((nome, url_for(endpoint, **kw) + ancora))

    def scheda():
        if p:
            link('Scheda di Anna', 'front.scheda', pid=p.id)

    def chiedi(etichetta):
        r.update(risposta=True, etichetta_risposta=etichetta)
    if l.codice == 'E01':
        passi('Ogni prenotazione dal sito arriva senza commissione. Spunta «Pagina accesa».')
        passi('Scrivi una presentazione breve, come la leggerebbe un ospite. Poi spiega come si versa la caparra, per esempio: «Con carta, dal pulsante in pagina». Salva.')
        link('Impostazioni del sito', 'messaggi.impostazioni')
    elif l.codice == 'E02':
        passi(f'Nuovo servizio: {SERVIZIO}, in inglese «Parking», prezzo 12 €, costo per l’hotel 2 €, IVA 22%, si paga a notte, reparto Servizi, in vendita.')
        passi('Poi calcola quanto resta all’hotel per ogni notte venduta: prezzo senza IVA meno costo. Il prezzo è IVA inclusa, quindi si divide per 1,22.')
        link('Servizi extra', 'mercato.servizi')
        chiedi('Quanto resta all’hotel (€)')
    elif l.codice == 'E03':
        passi('Carica i tre hotel inventati. In un hotel vero i prezzi si leggono ogni giorno sui siti, per la stessa notte e la stessa camera.')
        passi(f'Guarda la riga di stasera, {stanotte[0]}. Indice 100 vuol dire prezzo uguale al mercato; sotto 100 costi meno, sopra costi di più.')
        passi('Scrivi l’indice di stasera. Non c’è un valore giusto in assoluto: se l’hotel è quasi pieno puoi stare più alto.')
        link('Concorrenti', 'mercato.concorrenti')
        chiedi('Indice di stasera')
    elif l.codice == 'E04':
        passi(f'Ora sei un’ospite. Apri il sito e cerca: arrivo {stanotte[0]}, partenza {stanotte[1]}, 2 adulti, nessun bambino.')
        passi(f'Scegli {t.nome}, tariffa {piano.nome}. Chiede una caparra: leggi le condizioni prima di continuare.')
        passi(f'Dati: Anna Online, email {EMAIL}. Spunta {SERVIZIO} e accetta le condizioni, poi prenota.')
        if s and s.attivo:
            link('Apri il sito come ospite', 'sito.cerca', token=s.token, lang='it')
        scheda()
    elif l.codice == 'E05':
        passi('La camera è bloccata, non ancora confermata: senza caparra torna libera. Nella pagina della prenotazione premi «Paga la caparra».')
        passi('È un pagamento finto. In un hotel vero si apre la pagina della banca e la reception conferma solo quando i soldi sono arrivati.')
        passi('Se hai chiuso la pagina, fallo dalla reception: nella scheda di Anna premi Conferma e registra il pagamento della caparra.')
        if s and s.attivo:
            link('Pagina della prenotazione', 'sito.fatto', token=s.token, lang='it')
        scheda()
    elif l.codice == 'E06':
        passi('La conferma preparata al momento della prenotazione chiedeva ancora la caparra. Ora è pagata: dalla scheda di Anna premi di nuovo «Prepara: conferma della prenotazione».')
        passi('Rileggi il testo come se fossi l’ospite: date, prezzo, condizioni. Poi premi Invia. È una simulazione: non parte nessuna email.')
        passi('Torna alla scheda e fai lo stesso con «Prepara: promemoria prima dell’arrivo». Dentro c’è il link per il check-in online.')
        scheda()
        link('Messaggi', 'messaggi.pagina')
    elif l.codice == 'E07':
        passi('Sei di nuovo l’ospite: apri il link del check-in online.')
        passi('Ospite 1: Anna Online, F, 12/04/1988, nata a Firenze (FI), Italia, cittadinanza Italia, Carta d’identità LAB-ANNA rilasciata a Firenze.')
        passi('Ospite 2: Karl Online, M, 30/09/1986, nato in Germania, cittadinanza Germania. Per lui il documento non serve: lo dà il capofamiglia.')
        x = LinkOspite.query.filter_by(prenotazione_id=p.id, tipo='checkin').first() if p else None
        if x:
            link('Apri il check-in come ospite', 'sito.checkin', token=x.token, lang='it')
        scheda()
    elif l.codice == 'E08':
        passi('Anna e Karl sono arrivati. Nella scheda, riquadro «Ospite online», confronta i dati con i documenti e premi «Registra come alloggiati».')
        passi(f'Metti in conto {SERVIZIO}: l’ospite l’ha chiesto, la reception lo conferma.')
        passi('Fai il check-in. Se la camera non è pronta, passa da Housekeeping.')
        scheda()
    elif l.codice == 'E09':
        passi('La legge vuole le schedine entro 24 ore dall’arrivo. Il portale accetta codici, non nomi: scarica le tabelle e poi premi «Trasforma i nomi nei codici».')
        passi('Usa le credenziali di esercizio scritte nella pagina. Prima «Controlla senza inviare»: il portale dice riga per riga che cosa non va.')
        passi('Se è tutto corretto spunta la conferma e invia. Portale e invio sono finti.')
        link('Invio alla Questura', 'fiscale.questura')
        scheda()
    elif l.codice == 'E10':
        passi(f'Crea un collegamento fra {ota.nome} e {t.nome}. In un hotel vero si scambiano due indirizzi; qui arriva un calendario di prova.')
        passi('Premi «Ricevi il calendario di prova»: entra una prenotazione con le sole date, senza nome né prezzo.')
        passi('Premilo una seconda volta. Guarda l’esito e scrivi quante prenotazioni ci sono in tutto da quel portale.')
        link('Calendari dei portali', 'mercato.calendari')
        chiedi('Prenotazioni in tutto')
    elif l.codice == 'E11':
        passi(f'Anna ha prenotato dal sito: {h.numero(p.importo, "Soggiorno", 0, 1000000):.2f} € di soggiorno.'.replace('.', ',', 1) if p else 'Apri la prenotazione di Anna.')
        passi(f'Se fosse arrivata da {ota.nome}, l’hotel avrebbe pagato il {ota.commissione_pct:g}% di commissione sul soggiorno. Quanti euro?')
        passi('Arrotonda al centesimo. Il parcheggio e l’imposta di soggiorno non entrano nel calcolo.')
        scheda()
        chiedi('Commissione risparmiata (€)')
    return r


# ---------------- campi illuminati ----------------

def campi(codice, d):
    from flask import url_for
    from academy_campi import _modulo, pulisci, voce
    s, p, oggi = oo.sito(), prenotazione(d), oggi_lavoro()
    domani = oggi + timedelta(days=1)
    scheda = f'/prenotazioni/{p.id}' if p else ''
    c = lambda nome, testo: (nome, testo, None, 'c')
    online = lambda azione: f'#online form:has(input[name="azione"][value="{azione}"]) button'
    if codice == 'E01':
        return [_modulo('/ospite-online/impostazioni', 'main form:has([name="attivo"])', [
            ('attivo', 'Spunta: pagina accesa.', 'on', None), c('descrizione', 'Presenta l’hotel in una frase.'), c('istruzioni_caparra', 'Spiega come si versa la caparra.')], 'Salva.')]
    if codice == 'E02' and not servizio():
        f = 'main form:has(#nnuovo)'
        return [_modulo('/servizi-extra', f, [('nome', f'Nome: {SERVIZIO}.', SERVIZIO, None), ('nome_en', 'In inglese: Parking.', 'Parking', None), ('prezzo', 'Prezzo 12 euro.', 12, None),
                                              ('costo', 'Costo per l’hotel: 2 euro.', 2, None), ('iva_pct', 'IVA 22%.', 22, None), ('unita', 'Si paga a notte.', 'notte', None),
                                              ('reparto', 'Reparto Servizi.', 'servizi', None)], 'Aggiungi il servizio.')]
    if codice == 'E03' and indice_stasera() is None:
        return [{'p': '/concorrenti', 'v': [voce('main button[value="esempio"]', 'Carica i tre hotel inventati.')]}]
    if codice == 'E04' and s and not p:
        cerca, dati = url_for('sito.cerca', token=s.token), url_for('sito.dati', token=s.token)
        tariffa = f'main a[href*="tipo_id={d["tipo"]}&"][href*="piano_id={d["piano"]}&"][href*="arrivo={oggi}"][href*="partenza={domani}"][href*="adulti=2"][href*="bambini=0"]'
        x = servizio()
        return [{'p': cerca, 'v': [voce('#arrivo', f'Arrivo {oggi:%d/%m/%Y}.', oggi), voce('#partenza', f'Partenza {domani:%d/%m/%Y}.', domani), voce('#adulti', 'Due adulti.', 2),
                                   voce('#bambini', 'Nessun bambino.', 0), voce(tariffa, 'Scegli questa tariffa.'), voce('main form button', 'Cerca le camere libere.')]},
                {'p': dati, 'v': [voce('#nome', 'Nome Anna.', 'Anna'), voce('#cognome', 'Cognome Online.', 'Online'), voce('#email', f'Email {EMAIL}.', EMAIL)]
                 + ([voce(f'[name="servizi"][value="{x.id}"]', f'Spunta {SERVIZIO}.', 'on')] if x else [])
                 + [voce('[name="condizioni"]', 'Accetta le condizioni.', 'on'), voce('main form button', 'Prenota.')]}]
    if codice == 'E05' and s:
        return [{'p': url_for('sito.fatto', token=s.token), 'v': [voce('button[name="paga"]', 'Paga la caparra (finta).')]}]
    if codice == 'E06' and p:
        out = []
        for evento, m in (('conferma', conferma_giusta(p)), ('pre_arrivo', messaggio(p, 'pre_arrivo'))):
            if not m:
                out.append({'p': scheda, 'v': [voce(online(evento), 'Prepara il messaggio.')]})
            elif m.stato in ('pronto', 'errore'):
                out.append({'p': f'/ospite-online/messaggio/{m.id}', 'v': [voce('main button[value="invia"]', 'Hai riletto? Invia (simulazione).')]})
            if out:
                return out
        return out
    if codice == 'E07' and p:
        x = LinkOspite.query.filter_by(prenotazione_id=p.id, tipo='checkin').first()
        if not x:
            return [{'p': scheda, 'v': [voce(online('link'), 'Crea il link per il check-in online.')]}]
        v = [voce(f'#{k}_{i}', f'{q["nome"]}: {valore if k != "data_nascita" else "/".join(reversed(valore.split("-")))}.', valore)
             for i, q in enumerate(PERSONE) for k, valore in q.items()]
        return [{'p': url_for('sito.checkin', token=x.token), 'v': [voce('main a[href*="rifai"]', 'I dati non sono giusti: premi Correggi.')] + v + [voce('main form button', 'Invia i dati.')]}]
    if codice == 'E08' and p:
        from academy_campi import arriva
        r = ServizioRichiesto.query.filter_by(prenotazione_id=p.id, nome=SERVIZIO).first()
        if CheckinOnline.query.filter_by(prenotazione_id=p.id, stato='ricevuto').first() and not p.alloggiati:
            return [{'p': scheda, 'v': [voce(online('registra'), 'Dati uguali ai documenti: registra gli alloggiati.')]}]
        if r and not r.in_conto:
            return [{'p': scheda, 'v': [voce(online(f'servizio-{r.id}'), 'Metti in conto il parcheggio.')]}]
        return arriva(p, [(q['nome'], q['cognome'], date.fromisoformat(q['data_nascita']), q['sesso'], q.get('numero_documento', 'LAB-KARL')) for q in PERSONE]) if p.stato == 'confermata' else []
    if codice == 'E09' and p:
        from alloggiati_web import pronte
        from models import TabellaAlloggiati
        from questura_prova import CREDENZIALI
        cred = [voce(f'#{k}', f'Scrivi {v}.', v) for k, v in CREDENZIALI.items()]
        if not TabellaAlloggiati.query.first():
            return [{'p': '/questura', 'v': cred + [voce('main button[value="tabelle"]', 'Scarica le tabelle dei codici.')]}]
        if p.id not in {q.id for q in pronte(oggi)[0]}:
            return [{'p': '/questura', 'v': [voce('main button[value="converti"]', 'Trasforma i nomi nei codici.')]}]
        return [{'p': '/questura', 'v': cred + [voce('#conferma', 'Hai controllato? Spunta la conferma.', 'on'), voce('main button[value="invia"]', 'Invia al portale di prova.')]}]
    if codice == 'E10':
        k = calendario(d)
        if not k:
            return [{'p': '/calendari', 'v': [voce('[name="canale_id"]', 'Scegli il portale della lezione.', d['ota']), voce('[name="tipo_id"]', 'Scegli la camera della lezione.', d['tipo']),
                                              voce('main button[value="crea"]', 'Crea il collegamento.')]}]
        if not k.letto_il or 'già presenti' not in (k.esito or ''):
            return [{'p': '/calendari', 'v': [voce(f'main form:has(input[name="id"][value="{k.id}"]) button[value="prova"]', 'Ricevi il calendario di prova' + (' una seconda volta.' if k.letto_il else '.'))]}]
    return []
