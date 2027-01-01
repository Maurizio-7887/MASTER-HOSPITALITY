"""Corso di hotel management con tutor laterale.

Ogni allievo ha il suo spazio con l'Hotel Le Logge già avviato (camere, listini, tre mesi di storico e le prenotazioni
future). Il tutor propone un passo alla volta, dice in quale pagina andare e verifica da solo sui dati se il passo è
fatto. Le domande di controllo di gestione si verificano sul valore calcolato dal programma nello spazio dell'allievo.
"""
from academy import oggi_lavoro, academy_attiva, configurazione
from datetime import date, datetime, timedelta

from flask import Blueprint, g, jsonify, request

from models import (Addebito, Camera, Evento, Impostazione, PianoTariffario, Prenotazione, Restrizione, TariffaGiorno,
                    TipoCamera, db)

from virgilio import introduzione, PERCHE

bp = Blueprint('corso', __name__)


def _oggi():
    return oggi_lavoro()


def _int(k, d=0):
    try:
        return int(Impostazione.leggi(k) or d)
    except ValueError:
        return d


def _cancellate_oggi():
    inizio = datetime.combine(_oggi(), datetime.min.time())
    return Prenotazione.query.filter(Prenotazione.stato == 'cancellata', Prenotazione.cancellata_il >= inizio).count()


def carica_base_corso():
    """Hotel Le Logge con storico e prenotazioni future, più il punto di partenza del tutor."""
    from seed_demo import carica_demo
    carica_demo()
    Impostazione.scrivi('corso', '1')
    Impostazione.scrivi('tutor_passo', '0')
    Impostazione.scrivi('tutor_max', '0')
    Impostazione.scrivi('tutor_secondi', '0')
    Impostazione.scrivi('tutor_ultimo_contatto', '0')
    Impostazione.scrivi('corso_canc_base', str(_cancellate_oggi()))
    Impostazione.scrivi('corso_simulazioni', '0')
    Impostazione.scrivi('corso_ota_importazioni', '0')
    Impostazione.scrivi('corso_ota_cancellazioni', '0')
    Impostazione.scrivi('corso_ota_sync', '0')
    Impostazione.scrivi('corso_ota_errori', '0')
    Impostazione.scrivi('corso_ota_recuperi', '0')
    Impostazione.scrivi('vita_aggiornata', '')
    for key in ('lab_schedine','lab_istat','lab_documento','lab_imposta'):
        Impostazione.scrivi(key,'0')
    db.session.commit()


# ---------------- verifiche ----------------

def _ok(cond, msg):
    return (True, '') if cond else (False, msg)


def _tipo(cod):
    return TipoCamera.query.filter(db.func.upper(TipoCamera.codice) == cod).first()


def _verdi():
    from models import Ospite
    return (Prenotazione.query.join(Ospite, Ospite.id == Prenotazione.ospite_id).filter(db.func.lower(Ospite.cognome) == 'verdi')
            .order_by(Prenotazione.id.desc()).first())


def v_nome():
    from seed_demo import NOME_DEMO
    from hotel import par
    n = par('nome_struttura')
    return _ok(n and n != NOME_DEMO and 'demo' not in n.lower(), 'Il nome della struttura è ancora quello della demo: cambialo in Struttura › Parametri.')


def v_tripla():
    t = _tipo('TRP')
    if not t:
        return False, 'Non trovo la tipologia con codice TRP.'
    return _ok(t.posti_max >= 3 and abs(t.prezzo_base - 175) < 0.01 and abs((t.costo_variabile or 0) - 28) < 0.01,
               f'Controlla la Tripla: persone max {t.posti_max} (servono 3), listino {t.prezzo_base:.0f} € (175), costo camera {t.costo_variabile or 0:.0f} € (28).')


def v_camere_tripla():
    t = _tipo('TRP')
    nums = {c.numero for c in Camera.query.filter_by(tipo_id=t.id).all()} if t else set()
    return _ok({'401', '402'} <= nums, 'Servono le camere 401 e 402 di tipologia Tripla.' + (f' Ora ci sono: {", ".join(sorted(nums))}.' if nums else ''))


def v_piano():
    p = PianoTariffario.query.filter(db.func.upper(PianoTariffario.codice) == 'LS').first()
    if not p:
        return False, 'Non trovo il piano tariffario con codice LS.'
    return _ok(p.variazione_pct <= -10 and p.rimborsabile and p.colazione, 'Il piano LS deve avere variazione −10%, colazione inclusa ed essere rimborsabile.')


def v_evento():
    e = Evento.query.filter(Evento.nome.ilike('%congresso%'), Evento.dal >= _oggi()).first()
    if not e:
        return False, 'Non trovo un evento futuro con «Congresso» nel nome.'
    return _ok((e.impatto_pct or 0) >= 30, f'L\'effetto sulla domanda del congresso è {e.impatto_pct or 0:.0f}%: deve essere almeno 30%.')


def v_restrizione():
    e = Evento.query.filter(Evento.nome.ilike('%congresso%'), Evento.dal >= _oggi()).first()
    if not e:
        return False, 'Prima crea l\'evento del congresso.'
    r = Restrizione.query.filter(Restrizione.data >= e.dal, Restrizione.data <= e.al, Restrizione.min_notti >= 3).first()
    return _ok(r, f'Serve una restrizione di soggiorno minimo 3 notti in una data del congresso ({e.dal.strftime("%d/%m")}–{e.al.strftime("%d/%m")}).')


def v_preventivo():
    p = _verdi()
    if not p:
        return False, 'Non trovo una prenotazione intestata a Verdi.'
    t = _tipo('TRP')
    return _ok(t and p.tipo_id == t.id and p.adulti == 2 and p.bambini == 1 and p.notti == 3,
               'Il preventivo Verdi deve essere in Tripla, per 2 adulti e 1 bambino, 3 notti.')


def v_conferma_verdi():
    p = _verdi()
    return _ok(p and p.stato == 'confermata' and p.camera_id, 'Conferma il preventivo Verdi dalla sua scheda: deve risultare confermato con una camera assegnata.')


def v_gruppo():
    n = Prenotazione.query.filter(Prenotazione.gruppo.ilike('%coro%'), Prenotazione.stato.in_(('opzione', 'confermata'))).count()
    return _ok(n >= 3, f'Prenotazioni del gruppo «Coro» trovate: {n} su 3.')


def v_sposta_verdi():
    p = _verdi()
    return _ok(p and p.camera and p.camera.numero == '402', 'La prenotazione Verdi deve stare nella camera 402: trascinala nel planner o cambiala dalla scheda.')


def v_checkin():
    inizio = datetime.combine(_oggi(), datetime.min.time())
    n = Prenotazione.query.filter(Prenotazione.stato.in_(('in_casa', 'partita')), Prenotazione.checkin_il >= inizio).count()
    return _ok(n >= 1, 'Nessun check-in fatto oggi: apri un arrivo da «Oggi», verifica camera assegnata e pulita in Housekeeping, registra tutti gli alloggiati e premi Check-in.')


def v_cena():
    return _ok(Addebito.query.filter(Addebito.reparto == 'ristorante').first(), 'Addebita una «Cena» (reparto Ristorante) sul conto di un ospite in casa.')


def _partiti_oggi():
    inizio = datetime.combine(_oggi(), datetime.min.time())
    return Prenotazione.query.filter(Prenotazione.stato == 'partita', Prenotazione.checkout_il >= inizio).all()


def v_checkout():
    return _ok(_partiti_oggi(), 'Nessun check-out fatto oggi: da «Oggi» apri una partenza, incassa il saldo e premi Check-out.')


def v_pulita():
    camere = [p.camera for p in _partiti_oggi() if p.camera]
    return _ok(any(c.stato in ('pulita', 'ispezionata') for c in camere),
               'La camera dell\'ospite partito risulta ancora da rifare: segnala pulita da Housekeeping.' if camere else 'Prima fai un check-out.')


def v_cancella():
    return _ok(_cancellate_oggi() > _int('corso_canc_base'), 'Cancella una prenotazione confermata futura dalla sua scheda (guarda la penale proposta).')


def v_dynaprice():
    oggi = _oggi()
    n = TariffaGiorno.query.filter(TariffaGiorno.origine == 'dynaprice', TariffaGiorno.data >= oggi,
                                   TariffaGiorno.data < oggi + timedelta(days=14)).count()
    return _ok(n >= 14, f'Prezzi DynaPrice applicati nei prossimi 14 giorni: {n}. Seleziona i giorni e premi «Applica i suggeriti».')


def v_simula():
    return _ok(_int('corso_simulazioni') >= 1, 'Premi «Simula le vendite» in DynaPrice.')


def _mese_scorso():
    from controllo import analisi
    primo = _oggi().replace(day=1)
    da = (primo - timedelta(days=1)).replace(day=1)
    return analisi(da, primo)


def d_revpar(risposta):
    r = _mese_scorso()['kpi']
    try:
        v = float(str(risposta).replace('€', '').replace(',', '.').strip())
    except ValueError:
        return False, 'Scrivi un numero, per esempio 98,50.'
    giusto = r['revpar'] or 0
    return _ok(abs(v - giusto) <= 1, 'Non è il valore giusto: in Controllo scegli il mese scorso e leggi il RevPAR (ricavi camere netti diviso camere disponibili).')


def d_canale(risposta):
    canali = _mese_scorso()['canali']
    peggiore = min(canali.items(), key=lambda kv: kv[1]['margine_notte'] if kv[1]['margine_notte'] is not None else 1e9)[0] if canali else ''
    t = ' '.join(str(risposta or '').strip().casefold().split())
    atteso = ' '.join(peggiore.casefold().split())
    corrispondenti = [nome for nome in canali if nome.casefold().startswith(t)]
    return _ok(bool(t and atteso and (t == atteso or (len(t) >= 3 and corrispondenti == [peggiore]))),
               'Non è quello: in Controllo, mese scorso, guarda la colonna «Margine per notte» della tabella dei canali.')


LEZIONI = [
    {'titolo': '1 · La struttura', 'passi': [
        {'titolo': 'Benvenuto all\'Hotel Le Logge', 'info': True, 'dove': '/oggi',
         'testo': '<p>Da oggi lavori all\'<b>Hotel Le Logge</b>, 3 stelle a Firenze, 24 camere. In <b>Oggi</b> trovi arrivi, partenze, camere da rifare e l\'occupazione dei prossimi 14 giorni.</p><p>Il tutor ti guida un passo alla volta e controlla da solo il tuo lavoro.</p>'},
        {'titolo': 'Dai il tuo nome all\'hotel', 'verifica': v_nome, 'dove': '/struttura?sez=parametri',
         'testo': '<p>In <b>Struttura › Parametri</b> cambia il nome della struttura, per esempio «Hotel Le Logge – Mario Rossi», e salva.</p><p class="tu-mute">Nella stessa pagina ci sono IVA, imposta di soggiorno e margine minimo di DynaPrice.</p>'},
        {'titolo': 'Crea la tipologia Tripla', 'verifica': v_tripla, 'dove': '/struttura?sez=tipo',
         'testo': '<p>In <b>Struttura › Tipologie</b> aggiungi: codice <b>TRP</b>, nome «Tripla», 2 persone nel prezzo, <b>3</b> persone max, listino <b>175 €</b>, supplemento 35 €, costo camera venduta <b>28 €</b>.</p><p class="tu-mute">Il costo della camera venduta (pulizia, biancheria, cortesie, energia) serve a DynaPrice per non scendere sotto il margine.</p>'},
        {'titolo': 'Crea le camere 401 e 402', 'verifica': v_camere_tripla, 'dove': '/struttura?sez=camera',
         'testo': '<p>In <b>Struttura › Camere</b> usa «Crea una serie»: tipologia Tripla, dal numero <b>401</b> al <b>402</b>.</p>'},
    ]},
    {'titolo': '2 · Tariffe e regole di vendita', 'passi': [
        {'titolo': 'Un piano per i soggiorni lunghi', 'verifica': v_piano, 'dove': '/struttura?sez=piano',
         'testo': '<p>In <b>Struttura › Piani tariffari</b> crea il piano <b>LS</b> «Soggiorno lungo»: variazione <b>−10%</b>, colazione inclusa (12 €, costo 4,5 €), rimborsabile, cancellazione gratuita fino a 3 giorni prima.</p>'},
        {'titolo': 'Segna un evento in città', 'verifica': v_evento, 'dove': '/struttura?sez=evento',
         'testo': '<p>Fra un mese c\'è un congresso medico. In <b>Struttura › Eventi</b> aggiungi «Congresso medico» su 3 giorni a partire da fra un mese, effetto sulla domanda <b>30%</b>.</p><p class="tu-mute">DynaPrice userà l\'evento nella previsione dell\'occupazione.</p>'},
        {'titolo': 'Soggiorno minimo nei giorni del congresso', 'verifica': v_restrizione, 'dove': '/struttura?sez=restrizione',
         'testo': '<p>Proteggi le notti di picco: in <b>Struttura › Restrizioni</b> metti <b>soggiorno minimo 3 notti</b> sul primo giorno del congresso.</p><p class="tu-mute">Così chi arriva quel giorno occupa anche le notti di contorno, che altrimenti resterebbero vuote.</p>'},
    ]},
    {'titolo': '3 · Prenotazioni e planner', 'passi': [
        {'titolo': 'Preventivo per la famiglia Verdi', 'verifica': v_preventivo, 'dove': '/prenotazioni/nuova',
         'testo': '<p>La famiglia <b>Verdi</b> (2 adulti e 1 bambino) chiede 3 notti fra due settimane. In <b>Nuova prenotazione</b> scegli Tripla, piano Flessibile, canale Telefono, stato <b>Preventivo</b>.</p><p class="tu-mute">Guarda il dettaglio notte per notte e le alternative delle altre tipologie.</p>'},
        {'titolo': 'Conferma il preventivo', 'verifica': v_conferma_verdi, 'dove': '/prenotazioni?stato=preventivo',
         'testo': '<p>I Verdi accettano. Apri la loro scheda e premi <b>Conferma</b>: il programma assegna da solo una camera libera.</p>'},
        {'titolo': 'Un gruppo di tre camere', 'verifica': v_gruppo, 'dove': '/prenotazioni/nuova',
         'testo': '<p>Il <b>Coro di Siena</b> chiede 3 Doppie Standard per 2 notti fra tre settimane. Nuova prenotazione: intestatario «Coro di Siena», nome gruppo «Coro», <b>numero camere 3</b>.</p>'},
        {'titolo': 'Sposta i Verdi nella camera 402', 'verifica': v_sposta_verdi, 'dove': '/planner',
         'testo': '<p>I Verdi chiedono la camera più silenziosa, la <b>402</b>. Nel <b>Planner</b> trascina la loro barra sulla riga 402 (oppure cambia camera dalla scheda).</p>'},
    ]},
    {'titolo': '4 · Front office', 'passi': [
        {'titolo': 'Check-in di un arrivo di oggi', 'verifica': v_checkin, 'dove': '/oggi',
         'testo': '<p>Da <b>Oggi</b> apri un arrivo e controlla la camera assegnata. Se manca, assegnala. Se è sporca, apri <b>Housekeeping</b>, simula la pulizia e imposta lo stato <b>Pulita</b>; se è fuori servizio, chiedi una camera disponibile. Torna alla prenotazione. Nella scheda registra gli <b>alloggiati</b> (uno per persona, con documento per il capofamiglia), poi premi <b>Check-in</b>.</p><p class="tu-mute">I dati servono per la comunicazione in Questura (Alloggiati Web) e per l\'imposta di soggiorno.</p>'},
        {'titolo': 'Addebita una cena', 'verifica': v_cena, 'dove': '/prenotazioni?stato=in_casa',
         'testo': '<p>Un ospite in casa ha cenato nel ristorante convenzionato con addebito in camera: nel <b>conto</b> aggiungi «Cena», reparto <b>Ristorante</b>, 2 × 35 €, costo 22 €.</p>'},
        {'titolo': 'Check-out con saldo', 'verifica': v_checkout, 'dove': '/oggi',
         'testo': '<p>Da <b>Oggi › Partenze</b> apri un ospite, controlla il conto (notti, extra, imposta di soggiorno), incassa il saldo e premi <b>Check-out</b>. Stampa il riepilogo del conto.</p>'},
        {'titolo': 'Camera pronta', 'verifica': v_pulita, 'dove': '/housekeeping',
         'testo': '<p>Dopo il check-out la camera passa «da rifare». In <b>Housekeeping</b> segnala <b>pulita</b> la camera appena liberata.</p>'},
        {'titolo': 'Una cancellazione', 'verifica': v_cancella, 'dove': '/prenotazioni?stato=confermata',
         'testo': '<p>Un ospite cancella. Apri una prenotazione confermata futura e premi <b>Cancella</b>: il programma propone la penale secondo il piano tariffario (zero se in tempo, prima notte o intero soggiorno se non rimborsabile).</p>'},
    ]},
    {'titolo': '5 · DynaPrice', 'passi': [
        {'titolo': 'Leggere il calendario dei prezzi', 'info': True, 'dove': '/revenue',
         'testo': '<p>Per ogni notte: camere vendute (<b>OTB</b>), <b>pickup</b> degli ultimi 7 giorni, <b>previsione</b> dell\'occupazione finale e, per tipologia, prezzo in vigore e <b>suggerito</b>.</p><p>Il suggerito sale con l\'occupazione prevista e non scende mai sotto la <b>soglia</b>: il prezzo che, tolti IVA, commissione del canale più caro e costo della camera, lascia il margine minimo.</p>'},
        {'titolo': 'Applica i prezzi suggeriti', 'verifica': v_dynaprice, 'dove': '/revenue',
         'testo': '<p>In <b>DynaPrice</b> seleziona i prossimi 14 giorni (casella in testa alla colonna) e premi <b>Applica i suggeriti</b>.</p>'},
        {'titolo': 'Simula una settimana di vendite', 'verifica': v_simula, 'dove': '/revenue',
         'testo': '<p>Premi <b>Simula le vendite</b> (7 giorni): arrivano richieste da portali, sito e telefono. Con prezzi troppo alti se ne perdono; con prezzi bassi si riempie prima, ma si incassa meno.</p><p class="tu-mute">Confronta occupazione e ADR prima e dopo.</p>'},
        {'titolo': 'Chi rischia di cancellare', 'info': True, 'dove': '/revenue/rischio',
         'testo': '<p>In <b>Rischio cancellazioni</b> ogni prenotazione ha una probabilità e i motivi (anticipo, canale, piano, caparra, ospite abituale). La somma per notte suggerisce quante camere vendere in <b>overbooking</b>.</p>'},
    ]},
    {'titolo': '6 · Controllo di gestione', 'passi': [
        {'titolo': 'Gli indicatori del mese', 'info': True, 'dove': '/controllo',
         'testo': '<p>In <b>Controllo</b>: occupazione, <b>ADR</b> (prezzo medio per camera venduta), <b>RevPAR</b> (ricavo per camera disponibile), <b>GOP</b> e <b>GOPPAR</b>, conto economico per reparti (USALI) e margine per canale.</p>'},
        {'titolo': 'Domanda: il RevPAR del mese scorso', 'domanda': d_revpar, 'dove': '/controllo',
         'testo': '<p>In <b>Controllo</b> scegli il <b>mese scorso</b>. Quanto vale il RevPAR? Scrivilo qui sotto in euro.</p>'},
        {'titolo': 'Domanda: il canale meno conveniente', 'domanda': d_canale, 'dove': '/controllo',
         'testo': '<p>Sempre sul mese scorso: quale canale lascia il <b>margine per notte più basso</b>? Scrivi il nome.</p><p class="tu-mute">Non sempre è quello con la commissione più alta: contano anche prezzo medio, durata e piano tariffario.</p>'},
    ]},
]

# Laboratori integrativi: il corso base continua a funzionare senza perdere i progressi precedenti.
def v_ota_importazione():
    return _ok(_int('corso_ota_importazioni') >= 1,
               'Nel Channel Manager scegli un canale OTA e importa una prenotazione simulata; controlla poi il planner.')

def v_ota_cancellazione():
    return _ok(_int('corso_ota_cancellazioni') >= 1,
               'Nel Channel Manager ricevi la cancellazione della prenotazione OTA; verifica che la disponibilita torni libera.')

def v_ota_sync():
    return _ok(_int('corso_ota_sync') >= 1,
               'Apri OTA Lab, seleziona Booking.com o Expedia e premi Invia disponibilita e tariffe.')

def v_ota_timeout():
    return _ok(_int('corso_ota_errori') >= 1,
               'Apri OTA Lab e premi Simula errore di timeout: il registro deve segnalare errore.')

def v_ota_recupero():
    return _ok(_int('corso_ota_recuperi') >= 1,
               'Nel registro OTA Lab premi Recupera sulla riga in errore.')

def _risposta_incerta(t):
    """Solo chi dichiara di non sapere: una spiegazione può contenere «non è», «non usati», «non sono»."""
    import re
    return bool(re.search(r"\b(?:non\s+(?:lo\s+)?so|non\s+(?:lo\s+)?(?:ricordo|saprei)|boh|forse|ignoro|tiro a indovinare)\b", t))


def _contiene(t, *radici):
    return any(r in t for r in radici)


def d_ota(risposta):
    t = str(risposta or '').casefold()
    manca = [n for n, ok in (('la disponibilità delle camere', _contiene(t, 'disponib', 'camer', 'inventar', 'allotment')),
                             ('le tariffe', _contiene(t, 'tariff', 'prezz')),
                             ('le prenotazioni che tornano dal portale', _contiene(t, 'prenotaz', 'booking', 'reservation'))) if not ok]
    if _risposta_incerta(t):
        return False, ('Rileggi il riquadro della pagina: verso i portali partono disponibilità delle camere e tariffe, '
                       'dai portali tornano le prenotazioni. Scrivilo con parole tue.')
    return _ok(not manca, 'Nella risposta manca ' + ' e '.join(manca) + '. I flussi sono tre perché, se uno solo non è '
               'aggiornato, il portale può vendere una camera già occupata o al prezzo sbagliato.')


def d_ml(risposta):
    import re
    t = str(risposta or '').casefold()
    errore = _contiene(t, 'error', 'sbagl', 'scart', 'scostament', 'differenz')
    media = 'medi' in t
    dati = _contiene(t, 'valid', 'test', 'non usat', 'non vist', 'mai vist')
    if _risposta_incerta(t):
        return False, ('Il MAE è l\'errore medio assoluto: dice di quanto, in media, la previsione si allontana dalla realtà. '
                       'Si misura sui giorni di validazione. Riscrivilo con parole tue.')
    if re.search(r"\bnon\s+(?:è|e'|misura|indica)\s+(?:l['’]\s*|un\s+|quanto\s+)?(?:error|sbagl|scart)", t):
        return False, 'Attenzione: hai scritto che il MAE non è un errore. È proprio l\'errore medio assoluto della previsione.'
    if not (errore and media):
        return False, ('Spiega che cosa misura il MAE: è l\'errore medio assoluto, cioè di quanto sbaglia in media la previsione, '
                       'senza badare se sbaglia per eccesso o per difetto.')
    return _ok(dati, 'Manca dove si misura: sui giorni di validazione, che il modello non ha usato per imparare. Sui giorni già '
               'visti l\'errore sembrerebbe più piccolo del vero.')


LEZIONI.extend([
    {'titolo': '7 · Channel Manager, canali OTA e sincronizzazione', 'passi': [
        {'titolo':'I tre flussi fondamentali', 'info':True, 'dove':'/channel-manager',
         'testo':'<p>Apri <b>Channel Manager</b>: la sincronizzazione bidirezionale comprende <b>disponibilita</b>, <b>tariffe</b> e <b>prenotazioni</b>. Questo laboratorio simula i portali: non invia dati a Booking.com o Expedia.</p>'},
        {'titolo':'Invia il calendario ARI', 'verifica':v_ota_sync,'dove':'/ota-lab',
         'testo':'<p>Apri <b>OTA Lab</b>, seleziona il portale e premi <b>Invia disponibilita e tariffe</b>. Il programma registra una sincronizzazione simulata di disponibilita e prezzi.</p>'},
        {'titolo':'Importa una prenotazione OTA', 'verifica':v_ota_importazione,'dove':'/channel-manager',
         'testo':'<p>Inserisci canale OTA, camera, piano, arrivo e partenza, riferimento univoco e cognome. Premi <b>Importa prenotazione</b>. Poi torna al planner e verifica che la disponibilita sia diminuita. Ripeti lo stesso riferimento: non si deve creare un doppione.</p>'},
        {'titolo':'Importa una cancellazione OTA', 'verifica':v_ota_cancellazione,'dove':'/channel-manager',
         'testo':'<p>Immetti lo stesso canale e riferimento della prenotazione OTA, poi premi <b>Ricevi cancellazione OTA</b>. Verifica che la prenotazione risulti cancellata e che la camera sia nuovamente disponibile.</p>'},
        {'titolo':'Provoca un errore di timeout', 'verifica':v_ota_timeout,'dove':'/ota-lab',
         'testo':'<p>In <b>OTA Lab</b> premi <b>Simula errore di timeout</b>. L invio fallisce volutamente: controlla la riga rossa o in errore nel registro.</p>'},
        {'titolo':'Recupera la sincronizzazione', 'verifica':v_ota_recupero,'dove':'/ota-lab',
         'testo':'<p>Nel registro clicca <b>Recupera</b> sulla sincronizzazione fallita e verifica che lo stato diventi risolto.</p>'},
        {'titolo':'Spiega la sincronizzazione', 'domanda':d_ota,'dove':'/channel-manager',
         'testo':'<p>Quali tre categorie di informazioni devono restare coerenti tra PMS e portali online? Scrivile nella risposta.</p>'},
    ]},
    {'titolo':'8 · Machine Learning per la previsione', 'passi': [
        {'titolo':'Il modello addestrato', 'info':True,'dove':'/revenue/ml',
         'testo':'<p>Apri la dashboard ML: la regressione ridge usa i dati giornalieri passati, il giorno della settimana e la stagionalita. Richiede almeno 30 giorni con vendite; senza dati sufficienti segnala <b>non pronto</b>.</p>'},
        {'titolo':'Controlla la validazione', 'domanda':d_ml,'dove':'/revenue/ml',
         'testo':'<p>Nella dashboard confronta <b>MAE</b> del modello e <b>MAE baseline</b>. Spiega come il MAE misura l errore sui giorni storici di validazione e quando il modello non migliora il metodo semplice.</p>'},
        {'titolo':'Dalla previsione alla scelta del prezzo','info':True,'dove':'/revenue',
         'testo':'<p>Confronta le previsioni ML con le stime DynaPrice. Il prezzo suggerito nel PMS continua ad adottare le regole di margine: il modello ML non cambia automaticamente i prezzi fino alla sua validazione.</p>'},
    ]},
])

def _scenario_direzione():
    from controllo import budget_forecast
    return budget_forecast(_oggi(), 7, 75.0, 100.0)[1]


def _numero_it(risposta, valore, messaggio):
    import math
    raw = str(risposta or '').replace('€', '').replace(' ', '').strip()
    if ',' in raw:
        raw = raw.replace('.', '').replace(',', '.')
    try:
        n = float(raw)
    except ValueError:
        return False, 'Inserisci un importo in euro, per esempio 1250,50.'
    return _ok(math.isfinite(n) and abs(n - valore) <= 0.02, messaggio)


def d_budget_camere(risposta):
    t = _scenario_direzione()
    if not t['cap']:
        return False, 'Non ci sono camere attive: configura prima la struttura.'
    return _numero_it(risposta, t['budget'], 'Controlla le 7 giornate: camere-notte disponibili × 75% × 100 €. Leggi il riquadro Budget ricavi camere.')


def d_scostamento_camere(risposta):
    t = _scenario_direzione()
    if not t['cap']:
        return False, 'Non ci sono camere attive: configura prima la struttura.'
    return _numero_it(risposta, t['forecast'] - t['budget'], 'Calcola Forecast − Budget: se il forecast è inferiore, il risultato deve essere negativo.')


LEZIONI.append({'titolo': '9 · Il direttore: budget, forecast e decisione finale', 'passi': [
    {'titolo': 'Il piano della prossima settimana', 'info': True, 'dove': '/controllo/budget?giorni=7&occupazione=75&adr=100',
     'testo': '<p>La direzione ti chiede il piano per i prossimi 7 giorni. In <b>Controllo → Budget e forecast camere</b> imposta orizzonte <b>7 giorni</b>, occupazione obiettivo <b>75%</b> e ADR netto <b>100 €</b>, poi premi Confronta.</p><p>Leggi OTB (già venduto), camere-notte previste e ricavi. È una simulazione: non cambia le tariffe.</p>'},
    {'titolo': 'Verifica il budget ricavi', 'domanda': d_budget_camere, 'dove': '/controllo/budget?giorni=7&occupazione=75&adr=100',
     'testo': '<p>Con i parametri del piano (7 giorni, 75%, 100 €), quanto vale il <b>budget ricavi camere</b>? Inserisci il valore in euro ricavato dal tuo hotel, non da un esempio.</p>'},
    {'titolo': 'Verifica lo scostamento', 'domanda': d_scostamento_camere, 'dove': '/controllo/budget?giorni=7&occupazione=75&adr=100',
     'testo': '<p>Leggi lo <b>scostamento forecast − budget</b> e riportalo con il suo segno. Se negativo, valuta una promozione nei giorni deboli senza perdere il margine minimo; se positivo, verifica i giorni di picco. Nessun prezzo viene applicato automaticamente.</p>'},
]})


def v_lab(chiave, messaggio):
    return lambda: _ok(_int(chiave) > 0, messaggio)


LEZIONI.append({'titolo': '10 · Adempimenti e chiusura del soggiorno (LAB)', 'passi': [
    {'titolo': 'Schedine Alloggiati', 'dove': '/alloggiati', 'verifica': v_lab('lab_schedine', 'Scegli una data con arrivi, completa tutti i dati e scarica il TXT LAB senza errori.'),
     'testo': '<p>Seleziona un giorno con arrivi effettivi. Apri le schedine di ogni prenotazione, controlla il numero degli ospiti, i codici e i campi obbligatori. Torna in Alloggiati e scarica il TXT LAB. Nessun invio alla Questura.</p>'},
    {'titolo': 'Movimentazione ISTAT', 'dove': '/adempimenti', 'verifica': v_lab('lab_istat', 'Scarica un CSV del movimento con almeno un arrivo o pernottamento e nessuna residenza mancante.'),
     'testo': '<p>In Adempimenti scegli un mese di attività e, se i soggiorni storici non hanno schedine, seleziona Ambito ISTAT: Laboratorio (soggiorni con schedine). Il campione è parziale e non rappresenta tutto l’hotel. Per gli ospiti non rilevati apri Residenze ISTAT e registra la residenza fittizia, distinta dalla cittadinanza. Scarica il CSV del mese quando i dati sono completi.</p>'},
    {'titolo': 'Documento fiscale simulato', 'dove': '/adempimenti', 'verifica': v_lab('lab_documento', 'Emetti un nuovo documento LAB per un soggiorno partito, con conto a zero e schedine complete.'),
     'testo': '<p>Apri una partenza da documentare. Verifica servizi, IVA, imposta separata, saldo a zero e numero di alloggiati. Conferma la simulazione ed emetti il documento LAB. Resta immutabile: se trovi un errore si annulla con un motivo, si corregge il conto e si emette un documento sostitutivo con un nuovo numero.</p>'},
    {'titolo': 'Quadratura annuale imposta di soggiorno', 'dove': '/adempimenti', 'verifica': v_lab('lab_imposta', 'Scarica il CSV annuale per un anno con soggiorni conteggiati.'),
     'testo': '<p>In Adempimenti scegli l’anno di attività. Controlla trimestri, notti tassate, esenti e stimate. Scarica il prospetto LAB e confrontalo con il conto delle partenze. Non è una dichiarazione ufficiale.</p>'},
    {'titolo': 'Chiusura giornaliera (Night Audit LAB)', 'dove': '/oggi',
     'verifica': lambda: _ok(_chiusura_lab_oggi(), 'Completa arrivi, partenze e mancati arrivi; conferma la quadratura e registra la chiusura LAB di oggi.'),
     'testo': '<p>Apri <b>Oggi</b>: Virgilio ha già aperto il riquadro del laboratorio. Registra gli arrivi e le partenze che mancano; per quelli dimostrativi puoi premere <b>Fai completare ai colleghi</b>. Poi leggi camere vendute, capienza e incassi, conferma la quadratura e premi <b>Chiudi giornata LAB</b>.</p><p class="tu-mute">Dopo la chiusura i numeri della giornata restano fotografati: è il controllo che ogni sera fa il portiere di notte.</p>'},
]})


def _chiusura_lab_oggi():
    from models import ChiusuraGiornataLab
    return ChiusuraGiornataLab.query.filter_by(giorno=_oggi()).first() is not None


def evento_lab(chiave):
    if attivo() and _int('tutor_passo') >= 36:
        Impostazione.scrivi(chiave, '1')
        db.session.commit()
        controlla_in_silenzio()


PASSI = [(i, p) for i, l in enumerate(LEZIONI) for p in l['passi']]


def stato(esito=None):
    i = min(_int('tutor_passo'), len(PASSI))
    mx = max(_int('tutor_max'), i)
    out = {'indice': i, 'massimo': mx, 'totale': len(PASSI), 'finito': i >= len(PASSI), 'esito': esito,
           'lezioni': [{'titolo': l['titolo'], 'introduzione': introduzione(j), 'passi': [p['titolo'] for p in l['passi']]} for j, l in enumerate(LEZIONI)]}
    if i < len(PASSI):
        lez, p = PASSI[i]
        out['passo'] = {'lezione': lez, 'titolo': p['titolo'], 'testo': p['testo'], 'dove': p.get('dove'), 'info': bool(p.get('info')),
                        'domanda': bool(p.get('domanda')), 'perche': PERCHE[i] if i < len(PERCHE) else ''}
    return out


def _avanza(i):
    Impostazione.scrivi('tutor_passo', str(i + 1))
    Impostazione.scrivi('tutor_max', str(max(_int('tutor_max'), i + 1)))
    db.session.commit()


def attivo():
    return not academy_attiva() and Impostazione.leggi('tutor_passo') is not None


def controlla_in_silenzio():
    """Dopo un'operazione: se il passo corrente è verificabile e risulta fatto, si va avanti (anche più passi)."""
    if not attivo():
        return
    for _ in range(3):
        i = _int('tutor_passo')
        if i >= len(PASSI):
            return
        p = PASSI[i][1]
        if not p.get('verifica'):
            return
        ok, _ = p['verifica']()
        if not ok:
            return
        _avanza(i)


def controlla_dopo_operazione():
    from flask import current_app
    try:
        controlla_in_silenzio()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Verifica tutor dopo operazione: dato già salvato")


@bp.route('/api/tutor')
def api_tutor():
    if not attivo():
        return jsonify({'ok': False, 'error': 'Il corso non è attivo in questo spazio'}), 404
    # Tempo di attività osservato, non tempo di presenza reale: intervalli >5 min non contati.
    if g.get('utente') and not g.utente.gestore:
        import time
        ora = int(time.time())
        prima = _int('tutor_ultimo_contatto')
        if ora - prima >= 5:
            delta = ora - prima if 0 < ora - prima <= 300 else 0
            Impostazione.scrivi('tutor_secondi', str(_int('tutor_secondi') + delta))
            Impostazione.scrivi('tutor_ultimo_contatto', str(ora))
            db.session.commit()
    return jsonify({'ok': True, **stato()})


@bp.route('/api/tutor/verifica', methods=['POST'])
def api_verifica():
    if not attivo():
        return jsonify({'ok': False, 'error': 'Il corso non è attivo in questo spazio'}), 404
    i = _int('tutor_passo')
    if i >= len(PASSI):
        return jsonify({'ok': True, **stato()})
    p = PASSI[i][1]
    if p.get('info'):
        ok, msg = True, ''
    elif p.get('domanda'):
        ok, msg = p['domanda']((request.get_json(silent=True) or {}).get('risposta'))
    else:
        ok, msg = p['verifica']()
    if p.get('domanda') and g.get('utente') and not g.utente.gestore:
        from models import TutorRisposta
        risposta = str((request.get_json(silent=True) or {}).get('risposta') or '')[:500]
        db.session.add(TutorRisposta(passo=i, risposta=risposta, riuscita=ok))
        db.session.commit()
    if ok:
        _avanza(i)
        controlla_in_silenzio()
    return jsonify({'ok': True, **stato({'riuscito': ok, 'messaggio': msg})})


@bp.route('/api/tutor/vai', methods=['POST'])
def api_vai():
    n = (request.get_json(silent=True) or {}).get('indice')
    if not attivo() or not isinstance(n, int) or n < 0 or n > _int('tutor_max'):
        return jsonify({'ok': False, 'error': 'Passo non raggiungibile'}), 400
    Impostazione.scrivi('tutor_passo', str(n))
    db.session.commit()
    return jsonify({'ok': True, **stato()})


@bp.route('/api/tutor/ricomincia', methods=['POST'])
def api_ricomincia():
    """Riporta l'hotel dell'allievo allo stato iniziale e il tutor al primo passo."""
    if not attivo() or g.spazio.tipo not in ('formazione', 'demo') or g.utente.ruolo != 'admin' or g.spazio.id != g.utente.spazio_id:
        return jsonify({'ok': False, 'error': 'Ripristino consentito solo nel proprio spazio didattico, dal suo amministratore.'}), 403
    if (request.get_json(silent=True) or {}).get('conferma') != 'RIPRISTINA':
        return jsonify({'ok': False, 'error': 'Scrivi RIPRISTINA per confermare la cancellazione dei dati didattici.'}), 400
    from seed_demo import svuota
    svuota()
    Impostazione.scrivi('demo_eliminati', '')
    db.session.commit()
    carica_base_corso()
    return jsonify({'ok': True, **stato()})


@bp.route('/api/tutor/attiva', methods=['POST'])
def api_attiva():
    """Il docente (o chi vuole esercitarsi) attiva il tutor nello spazio corrente senza ricaricare i dati."""
    from flask import g
    if configurazione():
        return jsonify({'ok': False, 'error': 'Academy: il percorso storico resta separato.'}), 403
    if g.utente.ruolo != 'admin':
        return jsonify({'ok': False, 'error': 'Solo l\'amministratore'}), 403
    if not attivo():
        Impostazione.scrivi('tutor_passo', '0')
        Impostazione.scrivi('tutor_max', '0')
        Impostazione.scrivi('corso_canc_base', str(_cancellate_oggi()))
        Impostazione.scrivi('corso_simulazioni', '0')
        Impostazione.scrivi('corso_ota_importazioni', '0')
        Impostazione.scrivi('corso_ota_cancellazioni', '0')
        Impostazione.scrivi('corso_ota_sync', '0')
        Impostazione.scrivi('corso_ota_errori', '0')
        Impostazione.scrivi('corso_ota_recuperi', '0')
        db.session.commit()
    return jsonify({'ok': True, **stato()})
