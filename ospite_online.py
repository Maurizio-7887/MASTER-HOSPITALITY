"""Vendita diretta e ospite online: pagina di prenotazione, preventivi da accettare, check-in online e messaggi.

Regole:
- la pagina pubblica è spenta finché la direzione non la accende e si apre con un codice casuale, non con il numero dello spazio;
- negli spazi di formazione e demo i link si aprono solo a chi è collegato a quello spazio, e nessun messaggio parte davvero;
- i dati dei documenti mandati dall'ospite restano in attesa della reception e si cancellano appena registrati.
"""
import json
import secrets
from datetime import date, datetime, timedelta

from flask import request, url_for

import hotel as h
from academy import esterno_consentito, oggi_lavoro
from models import (Alloggiato, Canale, CheckinOnline, IncassoOnline, LinkOspite, MessaggioOspite, ModelloMessaggio, Ospite, PianoTariffario,
                    Prenotazione, ServizioExtra, ServizioRichiesto, SitoPrenotazioni, Spazio, TipoCamera, db)

RIF_SITO = 'SITO'
MAX_PRENOTAZIONI_ORA = 20        # dal sito, per struttura: ferma i robot senza toccare la reception
LINGUE = {'it': 'Italiano', 'en': 'English'}                     # lingue dei messaggi
LINGUE_SITO = ('it', 'en', 'fr', 'de', 'es')
UNITA = {'soggiorno': 'a soggiorno', 'notte': 'a notte', 'persona': 'a persona', 'persona_notte': 'a persona a notte'}
EVENTI = {'preventivo': 'Preventivo', 'conferma': 'Conferma della prenotazione', 'pre_arrivo': 'Promemoria prima dell’arrivo',
          'post_soggiorno': 'Ringraziamento dopo la partenza'}
STATI_MESSAGGIO = {'pronto': 'Da inviare', 'inviato': 'Inviato', 'simulato': 'Inviato (simulazione)', 'a_mano': 'Inviato a mano',
                   'errore': 'Errore di invio'}
DOCUMENTI = ('Carta d\'identità', 'Passaporto', 'Patente')

PREDEFINITI = {
    ('preventivo', 'it'): ('Preventivo {codice} — {struttura}',
        'Gentile {nome_completo},\n\necco il preventivo per il suo soggiorno:\ndal {arrivo} al {partenza}, {notti} notti, {persone} persone\n'
        '{camera} — {piano}\nTotale: {totale} IVA inclusa.\n\n{condizioni}\n\nPuò vedere il dettaglio e accettarlo qui:\n{link}\n\n'
        'Il preventivo non blocca la camera: la disponibilità si verifica quando lo accetta.\n\nCordiali saluti\n{struttura}'),
    ('preventivo', 'en'): ('Your quote {codice} — {struttura}',
        'Dear {nome_completo},\n\nhere is the quote for your stay:\nfrom {arrivo} to {partenza}, {notti} nights, {persone} guests\n'
        '{camera} — {piano}\nTotal: {totale} VAT included.\n\n{condizioni}\n\nYou can review and accept it here:\n{link}\n\n'
        'This quote does not hold the room: availability is checked when you accept.\n\nKind regards\n{struttura}'),
    ('conferma', 'it'): ('Prenotazione {codice} — {struttura}',
        'Gentile {nome_completo},\n\ngrazie per aver scelto {struttura}. Ecco la sua prenotazione {codice}:\n'
        'arrivo {arrivo} (dalle {checkin}), partenza {partenza} (entro le {checkout})\n{camera}, {persone} persone — {piano}\n'
        'Totale: {totale} IVA inclusa.{caparra}\n\n{condizioni}\nL’imposta di soggiorno si paga in struttura.\n\n'
        'Cordiali saluti\n{struttura}'),
    ('conferma', 'en'): ('Booking {codice} — {struttura}',
        'Dear {nome_completo},\n\nthank you for choosing {struttura}. Here is your booking {codice}:\n'
        'arrival {arrivo} (from {checkin}), departure {partenza} (by {checkout})\n{camera}, {persone} guests — {piano}\n'
        'Total: {totale} VAT included.{caparra}\n\n{condizioni}\nThe city tax is paid at the hotel.\n\nKind regards\n{struttura}'),
    ('pre_arrivo', 'it'): ('La aspettiamo il {arrivo} — {struttura}',
        'Gentile {nome_completo},\n\nmanca poco al suo arrivo del {arrivo}. Il check-in è dalle {checkin}.\n\n'
        'Per fare prima alla reception può inserire i dati degli ospiti qui:\n{link}\n\n'
        'Porti con sé i documenti: li controlleremo all’arrivo.\n\nA presto\n{struttura}'),
    ('pre_arrivo', 'en'): ('See you on {arrivo} — {struttura}',
        'Dear {nome_completo},\n\nyour stay starts on {arrivo}. Check-in is from {checkin}.\n\n'
        'To save time at the front desk you can enter the guests’ details here:\n{link}\n\n'
        'Please bring your documents: we will check them on arrival.\n\nSee you soon\n{struttura}'),
    ('post_soggiorno', 'it'): ('Grazie per il soggiorno — {struttura}',
        'Gentile {nome_completo},\n\ngrazie per essere stato nostro ospite. Ci racconti come è andata rispondendo a questo messaggio: '
        'ci aiuta a migliorare.\n\nCordiali saluti\n{struttura}'),
    ('post_soggiorno', 'en'): ('Thank you for staying with us — {struttura}',
        'Dear {nome_completo},\n\nthank you for being our guest. Please reply to this message and tell us how it was: '
        'it helps us improve.\n\nKind regards\n{struttura}'),
}
SEGNAPOSTO = ('nome_completo', 'codice', 'arrivo', 'partenza', 'notti', 'persone', 'camera', 'piano', 'totale', 'caparra', 'condizioni',
              'checkin', 'checkout', 'link', 'struttura')


# ---------------- impostazioni e link ----------------

def sito(crea=False):
    s = SitoPrenotazioni.query.first()
    if s is None and crea:
        s = SitoPrenotazioni(token=secrets.token_urlsafe(12))
        db.session.add(s)
        db.session.flush()
    return s


def simulato():
    """Vero negli spazi di corso e demo: nessun messaggio esce e i link non sono pubblici."""
    from spazi import spazio_corrente
    sp = db.session.get(Spazio, spazio_corrente())
    return not sp or sp.tipo != 'azienda' or not esterno_consentito()


def indirizzo(endpoint, **kw):
    u = url_for(endpoint, _external=True, **kw)
    if request.headers.get('X-Forwarded-Proto', '').split(',')[0].strip() == 'https' and u.startswith('http://'):
        u = 'https://' + u[7:]
    return u


def url_incasso():
    """Pagina di pagamento dell'hotel; nei corsi non si apre niente di esterno."""
    r = None if simulato() else IncassoOnline.query.first()
    return r.url if r else ''


def paga_prova(p):
    """Solo corso e demo: finge il pagamento della caparra e conferma, come farebbe la reception all'arrivo dei soldi."""
    h.blocca_spazio()
    db.session.refresh(p)
    if not simulato() or p.stato != 'opzione' or not p.caparra:
        raise h.Errore('Pagamento non previsto per questa prenotazione')
    h.conferma(p)
    h.registra_pagamento(p, p.caparra, 'carta', 'Caparra dal sito (simulata)')


def scadenza_link(p, tipo):
    return p.partenza if tipo == 'checkin' else max(oggi_lavoro(), min(p.arrivo, oggi_lavoro() + timedelta(days=7)))


def link(p, tipo, rinnova=False):
    r = LinkOspite.query.filter_by(prenotazione_id=p.id, tipo=tipo).first()
    if r is None:
        r = LinkOspite(prenotazione_id=p.id, tipo=tipo, token=secrets.token_urlsafe(24), scade=scadenza_link(p, tipo))
        db.session.add(r)
    elif rinnova or tipo == 'checkin':
        r.scade = scadenza_link(p, tipo)
    db.session.flush()
    return r


def url_link(r):
    return indirizzo('sito.checkin' if r.tipo == 'checkin' else 'sito.preventivo', token=r.token)


# ---------------- pagina di prenotazione ----------------

def canale_sito():
    canali = Canale.query.filter_by(attivo=True, tipo='diretto').order_by(Canale.id).all()
    return next((c for c in canali if 'sito' in c.nome.lower() or 'booking engine' in c.nome.lower()), None) or (canali[0] if canali else None)


CONDIZIONI = {
    'fr': ('Non remboursable : la totalité du séjour est due en cas d’annulation ou de non-présentation.',
           'Annulation gratuite jusqu’à {n} jours avant l’arrivée ; ensuite, ou en cas de non-présentation, la première nuit est due.'),
    'de': ('Nicht erstattbar: Bei Stornierung oder Nichtanreise ist der gesamte Aufenthalt zu zahlen.',
           'Kostenlose Stornierung bis {n} Tage vor Anreise; danach oder bei Nichtanreise ist die erste Nacht zu zahlen.'),
    'es': ('No reembolsable: en caso de cancelación o no presentación se debe toda la estancia.',
           'Cancelación gratuita hasta {n} días antes de la llegada; después, o en caso de no presentación, se debe la primera noche.'),
}


def condizioni(piano, lingua='it'):
    if lingua == 'it':
        return h.condizioni(piano)
    if lingua in CONDIZIONI:
        return CONDIZIONI[lingua][0] if not piano.rimborsabile else CONDIZIONI[lingua][1].format(n=piano.giorni_cancellazione)
    if not piano.rimborsabile:
        return 'Non-refundable: the full stay is due in case of cancellation or no-show.'
    return (f'Free cancellation up to {piano.giorni_cancellazione} days before arrival; after that, or in case of no-show, '
            'the first night is due.')


def vendibile(q):
    return q['disponibile'] and q['minimo_vendibili_diretti'] > 0 and not q['restrizioni']


def offerte(arrivo, partenza, adulti, bambini):
    """Solo ciò che la reception potrebbe davvero vendere: disponibilità, quote agenzia e restrizioni comprese."""
    canale = canale_sito()
    piani = PianoTariffario.query.filter_by(attivo=True).order_by(PianoTariffario.id).all()
    out = []
    for t in TipoCamera.query.order_by(TipoCamera.ordine, TipoCamera.id).all():
        if not canale or not h.camere_attive(t.id):
            continue
        tariffe, motivo = [], ''
        for piano in piani:
            try:
                q = h.preventivo(t.id, piano.id, arrivo, partenza, adulti, bambini, canale_id=canale.id)
            except h.Errore as e:
                motivo = motivo or str(e)
                continue
            if vendibile(q):
                tariffe.append({'piano': piano, 'q': q})
            else:
                motivo = motivo or '; '.join(q['restrizioni']) or 'esaurita'
        out.append({'tipo': t, 'tariffe': tariffe, 'motivo': motivo or 'esaurita',
                    'ultime': min((min(x['q']['minimo_disponibili'], x['q']['minimo_vendibili_diretti']) for x in tariffe), default=0)})
    return out


def quantita_servizio(s, notti, persone):
    return {'soggiorno': 1, 'notte': notti, 'persona': persone, 'persona_notte': persone * notti}[s.unita]


def servizi_proposti(notti, persone, lingua='it'):
    out = []
    for s in ServizioExtra.query.filter_by(attivo=True).order_by(ServizioExtra.id).all():
        q = quantita_servizio(s, notti, persone)
        out.append({'id': s.id, 'nome': s.nome if lingua == 'it' else s.nome_en or s.nome, 'prezzo': s.prezzo, 'unita': s.unita,
                    'quantita': q, 'totale': round(q * s.prezzo, 2)})
    return out


def chiedi_servizi(p, scelti):
    for s in ServizioExtra.query.filter(ServizioExtra.attivo.is_(True), ServizioExtra.id.in_(scelti or [0])).order_by(ServizioExtra.id).all():
        db.session.add(ServizioRichiesto(prenotazione_id=p.id, nome=s.nome, quantita=quantita_servizio(s, p.notti, p.persone), prezzo=s.prezzo,
                                         reparto=s.reparto, iva_pct=s.iva_pct, costo=s.costo or 0))
    db.session.flush()


def metti_in_conto(p, servizio_id):
    h.blocca_spazio()
    db.session.refresh(p)
    r = ServizioRichiesto.query.filter_by(id=servizio_id, prenotazione_id=p.id).first()
    if not r or r.in_conto:
        raise h.Errore('Servizio già messo in conto')
    h.aggiungi_addebito(p, r.nome, r.prezzo, r.quantita, r.reparto, r.iva_pct, r.costo)
    r.in_conto = True
    return r


def _ospite_dal_sito(d):
    """Si riusa la scheda solo se coincidono email e cognome: un estraneo non si aggancia a un cliente conosciuto."""
    o = Ospite.query.filter(db.func.lower(Ospite.email) == d['email'].lower(),
                            db.func.lower(Ospite.cognome) == d['cognome'].lower()).first()
    if not o:
        o = Ospite(cognome=d['cognome'][:60], nome=d['nome'][:60], email=d['email'].lower()[:200], telefono=d['telefono'][:40],
                   paese=d['paese'][:60], lingua=d['lingua'])
        db.session.add(o)
    if d.get('marketing') and not o.consenso_marketing:
        o.consenso_marketing, o.consenso_il = True, datetime.utcnow()
    return o


def _in_opzione(p):
    p.stato, p.opzione_fino = 'opzione', min(p.arrivo, oggi_lavoro() + timedelta(days=h.par('giorni_opzione')))


def prenota(d, tipo_id, piano_id, arrivo, partenza, adulti, bambini, totale_visto):
    """Prenotazione dal sito: confermata, oppure in opzione se il piano chiede una caparra."""
    h.blocca_spazio()
    h.scadi_opzioni()
    canale = canale_sito()
    if not canale:
        raise h.Errore('Prenotazione online non disponibile')
    un_ora = datetime.utcnow() - timedelta(hours=1)
    if Prenotazione.query.filter(Prenotazione.rif_canale == RIF_SITO, Prenotazione.creato_il >= un_ora).count() >= MAX_PRENOTAZIONI_ORA:
        raise h.Errore('Troppe richieste in questo momento: contatta la struttura')
    if h._d(arrivo) < oggi_lavoro():
        raise h.Errore('La data di arrivo è già passata')
    piano = db.session.get(PianoTariffario, piano_id)
    if not piano or not piano.attivo:
        raise h.Errore('Tariffa non più in vendita')
    q = h.preventivo(tipo_id, piano_id, arrivo, partenza, adulti, bambini, canale_id=canale.id)
    if abs(q['totale'] - totale_visto) > 0.005:
        raise h.Errore('Il prezzo è cambiato mentre compilavi: controlla il nuovo totale e conferma')
    p = h.crea_prenotazione(_ospite_dal_sito(d), tipo_id, piano_id, canale.id, arrivo, partenza, adulti, bambini,
                            'opzione' if q['caparra'] > 0 else 'confermata', rif_canale=RIF_SITO,
                            note=('Dal sito. ' + d.get('note', '')).strip())
    if p.stato == 'opzione':
        _in_opzione(p)
    chiedi_servizi(p, d.get('servizi'))
    return p


def accetta_preventivo(p):
    h.blocca_spazio()
    db.session.refresh(p)
    if p.stato != 'preventivo':
        raise h.Errore('Questo preventivo è già stato gestito')
    if p.arrivo < oggi_lavoro():
        raise h.Errore('La data di arrivo è già passata')
    h.scadi_opzioni()
    h.conferma(p)
    if (p.caparra or 0) > 0:
        _in_opzione(p)


# ---------------- check-in online ----------------

CAMPI_PERSONA = {'cognome': 50, 'nome': 30, 'sesso': 1, 'data_nascita': 10, 'luogo_nascita': 80, 'provincia_nascita': 2,
                 'stato_nascita': 60, 'cittadinanza': 60, 'tipo_documento': 30, 'numero_documento': 20, 'luogo_rilascio': 80}


def leggi_persone(form, quante):
    """Controlla i dati di tutti gli ospiti. Il documento serve solo al primo (capofamiglia o ospite singolo)."""
    persone, errori = [], []
    for i in range(quante):
        a = {k: (form.get(f'{k}_{i}') or '').strip()[:n] for k, n in CAMPI_PERSONA.items()}
        manca = [k for k in ('cognome', 'nome', 'sesso', 'data_nascita', 'stato_nascita', 'cittadinanza') if not a[k]]
        if i == 0:
            manca += [k for k in ('tipo_documento', 'numero_documento', 'luogo_rilascio') if not a[k]]
        try:
            nascita = date.fromisoformat(a['data_nascita'])
            if nascita > oggi_lavoro() or nascita.year < 1900:
                raise ValueError
        except ValueError:
            manca.append('data_nascita')
        if a['sesso'] not in ('M', 'F'):
            manca.append('sesso')
        if a['tipo_documento'] and a['tipo_documento'] not in DOCUMENTI:
            manca.append('tipo_documento')
        if manca:
            errori.append((i + 1, sorted(set(manca))))
        persone.append(a)
    return persone, errori


def checkin_aperto(p):
    return p.stato == 'confermata' and not p.alloggiati and p.partenza >= oggi_lavoro()


def ricevi_checkin(p, persone, ora_arrivo, note):
    h.blocca_spazio()
    db.session.refresh(p)
    if not checkin_aperto(p):
        raise h.Errore('I dati sono già stati registrati dalla reception')
    r = CheckinOnline.query.filter_by(prenotazione_id=p.id).first() or CheckinOnline(prenotazione_id=p.id)
    r.stato, r.dati, r.ora_arrivo, r.note = 'ricevuto', json.dumps(persone, ensure_ascii=False), ora_arrivo[:5], note[:300]
    r.ricevuto_il = datetime.utcnow()
    db.session.add(r)
    return r


def registra_checkin(p):
    """La reception ha guardato i dati: diventano alloggiati e la copia in attesa si svuota. Il check-in resta da fare."""
    h.blocca_spazio()
    db.session.refresh(p)
    h.blocca_conto_emesso(p)
    r = CheckinOnline.query.filter_by(prenotazione_id=p.id, stato='ricevuto').first()
    if not r:
        raise h.Errore('Nessun check-in online da registrare')
    if not checkin_aperto(p):
        raise h.Errore('Gli alloggiati sono già presenti: toglili prima di usare i dati online')
    persone = json.loads(r.dati)
    if len(persone) != p.persone:
        raise h.Errore('Il numero di ospiti è cambiato: chiedi all’ospite di ricompilare il check-in online')
    for i, a in enumerate(persone):
        p.alloggiati.append(Alloggiato(tipo='16' if len(persone) == 1 else '17' if i == 0 else '19',
                                       **{k: v for k, v in a.items() if k != 'data_nascita'}, data_nascita=date.fromisoformat(a['data_nascita'])))
    r.stato, r.dati = 'registrato', ''
    return len(persone)


def pulizia():
    """I dati dei documenti di soggiorni annullati o finiti non servono più: si cancellano."""
    n = 0
    for r in CheckinOnline.query.filter_by(stato='ricevuto').all():
        p = db.session.get(Prenotazione, r.prenotazione_id)
        if not p or p.stato in ('cancellata', 'no_show', 'partita') or p.partenza < oggi_lavoro():
            r.stato, r.dati, r.note = 'eliminato', '', ''
            n += 1
    return n


def dimentica(ospite_id):
    """Anonimizzazione dell'ospite: via anche messaggi, link e dati online."""
    ids = [x for (x,) in db.session.query(Prenotazione.id).filter(Prenotazione.ospite_id == ospite_id).all()]
    for m in (MessaggioOspite, CheckinOnline, LinkOspite):
        for r in m.query.filter(m.prenotazione_id.in_(ids)).all():
            db.session.delete(r)


# ---------------- messaggi ----------------

def lingua_di(p):
    v = (p.ospite.lingua or 'it').lower()[:2]
    return v if v in LINGUE else 'en'


def modello(evento, lingua):
    m = ModelloMessaggio.query.filter_by(evento=evento, lingua=lingua).first()
    return (m.oggetto, m.testo) if m else PREDEFINITI[evento, lingua]


def _riempi(testo, campi):
    for k in SEGNAPOSTO:          # sostituzione semplice: una graffa scritta male non blocca niente
        testo = testo.replace('{' + k + '}', campi[k])
    return testo


def _soldi(v):
    return f'{v:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.') + ' €'


def componi(p, evento, con_link=True):
    lingua = lingua_di(p)
    url = ''
    if con_link and evento in ('preventivo', 'pre_arrivo'):
        url = url_link(link(p, 'preventivo' if evento == 'preventivo' else 'checkin', rinnova=True))
    caparra = ''
    if p.caparra and p.stato == 'opzione':
        entro = p.opzione_fino.strftime('%d/%m/%Y') if p.opzione_fino else ''
        istr = (sito().istruzioni_caparra if sito() else '') or ''
        if url_incasso():
            istr = f'{istr} {"Pay online" if lingua == "en" else "Si paga online qui"}: {url_incasso()}'.strip()
        caparra = (f'\nDeposit required by {entro} to confirm: {_soldi(p.caparra)}. {istr}' if lingua == 'en'
                   else f'\nPer confermare serve la caparra di {_soldi(p.caparra)} entro il {entro}. {istr}').rstrip()
    campi = {'nome_completo': f'{p.ospite.nome or ""} {p.ospite.cognome}'.strip(), 'codice': p.codice,
             'arrivo': p.arrivo.strftime('%d/%m/%Y'), 'partenza': p.partenza.strftime('%d/%m/%Y'), 'notti': str(p.notti),
             'persone': str(p.persone), 'camera': p.tipo.nome, 'piano': p.piano.nome, 'totale': _soldi(p.importo), 'caparra': caparra,
             'condizioni': condizioni(p.piano, lingua), 'checkin': h.par('ora_checkin'), 'checkout': h.par('ora_checkout'), 'link': url,
             'struttura': h.par('nome_struttura')}
    ogg, testo = modello(evento, lingua)
    return ' '.join(_riempi(ogg, campi).split())[:200], _riempi(testo, campi)


AMMESSI = {'preventivo': ('preventivo',), 'conferma': ('opzione', 'confermata'), 'pre_arrivo': ('confermata',), 'post_soggiorno': ('partita',)}


def prepara(p, evento):
    """Mette il messaggio fra quelli da inviare. Uno già partito non si riscrive."""
    if evento not in EVENTI or p.stato not in AMMESSI[evento]:
        raise h.Errore('Questo messaggio non si usa per lo stato attuale della prenotazione')
    m = MessaggioOspite.query.filter_by(prenotazione_id=p.id, evento=evento).first()
    if m and m.stato not in ('pronto', 'errore'):
        # Il preventivo o la conferma possono cambiare: si prepara di nuovo, chi invia lo decide.
        m.inviato_il = None
    ogg, testo = componi(p, evento)
    m = m or MessaggioOspite(prenotazione_id=p.id, evento=evento)
    m.destinatario, m.oggetto, m.testo, m.stato = p.ospite.email or '', ogg, testo, 'pronto'
    db.session.add(m)
    db.session.flush()
    return m


def da_preparare():
    """Chi arriva entro 3 giorni senza promemoria, chi è partito ieri o oggi senza ringraziamento."""
    oggi = oggi_lavoro()
    fatti = {(m.prenotazione_id, m.evento) for m in MessaggioOspite.query.filter(MessaggioOspite.evento.in_(('pre_arrivo', 'post_soggiorno'))).all()}
    q = [(p, 'pre_arrivo') for p in Prenotazione.query.filter(Prenotazione.stato == 'confermata', Prenotazione.arrivo >= oggi,
                                                             Prenotazione.arrivo <= oggi + timedelta(days=3)).order_by(Prenotazione.arrivo).all()]
    q += [(p, 'post_soggiorno') for p in Prenotazione.query.filter(Prenotazione.stato == 'partita', Prenotazione.partenza.in_(
        (oggi, oggi - timedelta(days=1)))).all()]
    return [(p, e) for p, e in q if p.ospite.email and (p.id, e) not in fatti]


def posta_pronta():
    from flask import current_app
    return bool(current_app.config.get('SMTP_HOST') and current_app.config.get('SMTP_PASSWORD'))


def invia(m):
    """Spedisce un messaggio pronto. Nei corsi e nelle demo lo segna come simulato e non apre nessuna connessione."""
    if m.stato not in ('pronto', 'errore'):
        raise h.Errore('Messaggio già inviato')
    if '@' not in (m.destinatario or ''):
        raise h.Errore('L’ospite non ha un indirizzo email')
    if simulato():
        m.stato = 'simulato'
    else:
        if not posta_pronta():
            raise h.Errore('La posta del programma non è configurata: usa «Apri nella mia posta»')
        from abbonamento import invia_email
        s = sito()
        m.stato = 'inviato' if invia_email(m.destinatario, m.oggetto, m.testo, rispondi_a=(s.email if s else '') or None) else 'errore'
    m.inviato_il = datetime.utcnow() if m.stato != 'errore' else None
    return m.stato


def per_scheda(p):
    """Riquadro «Ospite online» nella scheda della prenotazione."""
    r = CheckinOnline.query.filter_by(prenotazione_id=p.id).first()
    return {'servizi': ServizioRichiesto.query.filter_by(prenotazione_id=p.id).order_by(ServizioRichiesto.id).all(),
            'checkin': r, 'persone': json.loads(r.dati) if r and r.stato == 'ricevuto' and r.dati else [],
            'eventi': [(e, EVENTI[e]) for e, stati in AMMESSI.items() if p.stato in stati],
            'messaggi': MessaggioOspite.query.filter_by(prenotazione_id=p.id).order_by(MessaggioOspite.id).all(),
            'stati': STATI_MESSAGGIO, 'nomi': EVENTI, 'registrabile': checkin_aperto(p),
            'link': [(x, url_link(x)) for x in LinkOspite.query.filter_by(prenotazione_id=p.id).all()
                     if x.scade >= oggi_lavoro() and (p.stato == 'preventivo' if x.tipo == 'preventivo' else checkin_aperto(p))]}
