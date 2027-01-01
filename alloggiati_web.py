"""Collegamento ad Alloggiati Web (Polizia di Stato), secondo il manuale ufficiale dei web service.

- Solo spazi azienda. Le credenziali si scrivono ogni volta e non si salvano da nessuna parte, nemmeno nei registri.
- Prima si controlla (Test), poi si invia (Send). Send acquisisce solo le righe corrette: conta l'esito di ogni riga.
- Se la risposta si perde durante l'invio le schedine restano «incerte» e non si rispediscono da sole.
"""
import base64
import csv
import io
import unicodedata
from datetime import datetime, timedelta
from xml.etree import ElementTree as ET

import hotel as h
from fatture import attive
from models import Alloggiato, Prenotazione, SchedinaInviata, TabellaAlloggiati, db

URL = 'https://alloggiatiweb.poliziadistato.it/service/service.asmx'
NS = 'AlloggiatiService'
SOAP = 'http://schemas.xmlsoap.org/soap/envelope/'
DOCUMENTI = {"carta d'identita": 'IDENT', 'carta di identita': 'IDENT', 'passaporto': 'PASOR', 'patente': 'PATEN'}


class Incerto(h.Errore):
    """La richiesta è partita ma non si sa se è stata acquisita."""


def _chiama(metodo, parametri, attesa=40):
    """parametri: [(nome, testo o lista di stringhe)], nell'ordine del manuale."""
    if not attive():
        raise h.Errore('Il collegamento con la Questura esiste solo negli spazi azienda')
    import requests
    ET.register_namespace('soap', SOAP)
    busta = ET.Element(f'{{{SOAP}}}Envelope')
    corpo = ET.SubElement(ET.SubElement(busta, f'{{{SOAP}}}Body'), f'{{{NS}}}{metodo}')
    for nome, v in parametri:
        x = ET.SubElement(corpo, f'{{{NS}}}{nome}')
        if isinstance(v, list):
            for s in v:
                ET.SubElement(x, f'{{{NS}}}string').text = s
        else:
            x.text = v
    try:
        r = requests.post(URL, data=ET.tostring(busta, encoding='utf-8', xml_declaration=True), timeout=attesa, allow_redirects=False,
                          headers={'Content-Type': 'text/xml; charset=utf-8', 'SOAPAction': f'"{NS}/{metodo}"'})
    except requests.ConnectTimeout:
        raise h.Errore('Il portale della Polizia non risponde: niente è stato inviato. Riprova più tardi.') from None
    except requests.RequestException:
        raise Incerto('Collegamento interrotto con il portale della Polizia.') from None
    if r.status_code != 200:
        raise Incerto(f'Il portale della Polizia ha risposto con errore {r.status_code}.')
    if b'<!DOCTYPE' in r.content[:2000] or len(r.content) > 20_000_000:
        raise Incerto('Risposta del portale non riconosciuta.')
    try:
        return ET.fromstring(r.content)
    except ET.ParseError:
        raise Incerto('Risposta del portale non riconosciuta.') from None


def _q(nome):
    return f'{{{NS}}}{nome}'


def _errore(x):
    return ' · '.join(t for t in ((x.findtext(_q(k)) or '').strip() for k in ('ErroreDes', 'ErroreDettaglio')) if t) or 'Errore senza spiegazione'


def _vero(x):
    return x is not None and (x.findtext(_q('esito')) or '').strip().lower() == 'true'


def _prova():
    """Corsi e demo: si usa il portale finto, mai quello vero."""
    return not attive()


def _token(cred):
    if _prova():
        import questura_prova
        return questura_prova.token(cred)
    if not all(cred.get(k) for k in ('utente', 'password', 'wskey')):
        raise h.Errore('Scrivi utente, password e chiave web service')
    try:
        r = _chiama('GenerateToken', [('Utente', cred['utente']), ('Password', cred['password']), ('WsKey', cred['wskey'])])
    except Incerto as e:
        raise h.Errore(f'{e} Niente è stato inviato.') from None
    # «result» dice se le credenziali valgono, «GenerateTokenResult» contiene il token.
    esito = next((x for x in r.iter(_q('result')) if x.find(_q('esito')) is not None), None)
    token = next((x.text for x in r.iter(_q('token')) if x.text), '')
    if not token:
        raise h.Errore('Accesso rifiutato dal portale' + (f': {_errore(esito)}' if esito is not None else ''))
    return token


def _righe(metodo, cred, token, righe):
    if _prova():
        import questura_prova
        return questura_prova.righe(righe)
    r = _chiama(metodo, [('Utente', cred['utente']), ('token', token), ('ElencoSchedine', righe)])
    gen = next(r.iter(_q(f'{metodo}Result')), None)
    if gen is None:
        raise Incerto('Risposta del portale non riconosciuta.')
    if not _vero(gen):
        raise h.Errore(f'Il portale ha rifiutato la richiesta: {_errore(gen)}')
    dett = list(r.iter(_q('EsitoOperazioneServizio')))
    if len(dett) != len(righe):
        raise Incerto('Il portale non ha dato un esito per ogni schedina.')
    return [(_vero(x), '' if _vero(x) else _errore(x)) for x in dett]


def da_inviare(giorno):
    """(prenotazioni, alloggiati) del giorno non ancora trasmessi. Un gruppo o una famiglia resta unito."""
    inizio = datetime.combine(giorno, datetime.min.time())
    pren = Prenotazione.query.filter(Prenotazione.checkin_il >= inizio, Prenotazione.checkin_il < inizio + timedelta(days=1),
                                     Prenotazione.stato.in_(('in_casa', 'partita'))).order_by(Prenotazione.id).all()
    fatte = {x.alloggiato_id for x in SchedinaInviata.query.filter_by(giorno=giorno).all()}
    return [p for p in pren if not any(a.id in fatte for a in p.alloggiati)], fatte


def a_meta(giorno):
    """Soggiorni in cui il portale ha preso solo qualcuno: gli altri si completano a mano sul portale."""
    fatte = {x.alloggiato_id for x in SchedinaInviata.query.filter_by(giorno=giorno).all()}
    ids = {a.prenotazione_id for a in Alloggiato.query.filter(Alloggiato.id.in_(fatte or {0})).all()}
    return [p for p in Prenotazione.query.filter(Prenotazione.id.in_(ids or {0})).all() if any(a.id not in fatte for a in p.alloggiati)]


def pronte(giorno):
    """(soggiorni senza errori, [(id, codice, errore)] degli altri): chi è a posto parte, gli altri si correggono."""
    from adempimenti_lab import schedine
    pren, _ = da_inviare(giorno)
    _, errori = schedine(pren, giorno)
    male = {x[0] for x in errori}
    return [p for p in pren if p.id not in male], errori


def trasmetti(giorno, cred, invio=False):
    """Controlla o invia le schedine del giorno. Ritorna [(alloggiato, ok, errore)]."""
    from adempimenti_lab import schedine
    h.blocca_spazio()
    pren, errori = pronte(giorno)
    righe, _ = schedine(pren, giorno)
    if not righe and errori:
        raise h.Errore('Prima correggi le schedine: ' + '; '.join(f'{c}: {m}' for _, c, m in errori[:3]))
    persone = [a for p in pren for a in p.alloggiati]
    if not righe or len(righe) != len(persone):
        raise h.Errore('Non ci sono schedine da trasmettere per questo giorno')
    token = _token(cred)
    try:
        esiti = _righe('Test', cred, token, righe)
    except Incerto as e:
        raise h.Errore(f'{e} Niente è stato inviato.') from None
    if not invio or not all(ok for ok, _ in esiti):
        return [(a, ok, err) for a, (ok, err) in zip(persone, esiti)], False
    # Si segna prima: se il programma cade a metà, le schedine risultano incerte e non si mandano due volte.
    segni = [SchedinaInviata(alloggiato_id=a.id, giorno=giorno, stato='incerta') for a in persone]
    db.session.add_all(segni)
    db.session.commit()
    h.blocca_spazio()
    try:
        esiti = _righe('Send', cred, token, righe)
    except Incerto as e:
        raise Incerto(f'{e} Non so se le schedine sono state acquisite: controlla sul portale prima di rimandarle.') from None
    except h.Errore:
        for s in segni:
            db.session.delete(s)
        db.session.commit()
        raise
    for s, (ok, _) in zip(segni, esiti):
        if ok:
            s.stato, s.il = 'acquisita', datetime.utcnow()
        else:
            db.session.delete(s)
    db.session.commit()
    return [(a, ok, err) for a, (ok, err) in zip(persone, esiti)], True


def risolvi_incerte(giorno, acquisite):
    """Dopo aver guardato sul portale: acquisite davvero, oppure da rimandare."""
    n = 0
    for s in SchedinaInviata.query.filter_by(giorno=giorno, stato='incerta').all():
        if acquisite:
            s.stato = 'acquisita'
        else:
            db.session.delete(s)
        n += 1
    return n


def ricevuta(giorno, cred):
    token = _token(cred)
    r = _chiama('Ricevuta', [('Utente', cred['utente']), ('token', token), ('Data', f'{giorno.isoformat()}T00:00:00')])
    gen = next(r.iter(_q('RicevutaResult')), None)
    if not _vero(gen):
        raise h.Errore('Ricevuta non disponibile' + (f': {_errore(gen)}' if gen is not None else ''))
    try:
        pdf = base64.b64decode(next((x.text for x in r.iter(_q('PDF')) if x.text), ''), validate=False)
    except ValueError:
        pdf = b''
    if not pdf.startswith(b'%PDF'):
        raise h.Errore('Il portale non ha mandato un PDF valido')
    return pdf


# ---------------- tabelle dei codici ----------------

def aggiorna_tabelle(cred):
    token = _token(cred)
    if _prova():
        import questura_prova
        t = TabellaAlloggiati.query.filter_by(tipo='Luoghi').first() or TabellaAlloggiati(tipo='Luoghi')
        t.csv, t.aggiornata_il = questura_prova.luoghi(), datetime.utcnow()
        db.session.add(t)
        return
    for tipo in ('Luoghi', 'Tipi_Documento'):
        r = _chiama('Tabella', [('Utente', cred['utente']), ('token', token), ('tipo', tipo)], attesa=90)
        gen = next(r.iter(_q('TabellaResult')), None)
        testo = next((x.text for x in r.iter(_q('CSV')) if x.text), '')
        if not _vero(gen) or not _tabella(testo):
            raise h.Errore(f'Tabella {tipo} non disponibile' + (f': {_errore(gen)}' if gen is not None and not _vero(gen) else ''))
        t = TabellaAlloggiati.query.filter_by(tipo=tipo).first() or TabellaAlloggiati(tipo=tipo)
        t.csv, t.aggiornata_il = testo, datetime.utcnow()
        db.session.add(t)


def _nome(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().lower().replace('`', "'")
    return ' '.join(s.replace('-', ' ').split())


def _tabella(testo):
    """Righe con codice, nome, provincia e cessazione, qualunque sia l'ordine delle colonne."""
    righe = list(csv.reader(io.StringIO((testo or '').strip()), delimiter=';'))
    if len(righe) < 2:
        return []
    testa = [_nome(x) for x in righe[0]]
    col = {k: next((i for i, t in enumerate(testa) if p in t), None) for k, p in (('codice', 'cod'), ('nome', 'desc'), ('prov', 'prov'), ('fine', 'fine'))}
    if col['codice'] is None or col['nome'] is None:
        return []
    return [{k: r[i].strip() if i is not None and i < len(r) else '' for k, i in col.items()} for r in righe[1:] if len(r) > max(col['codice'], col['nome'])]


def _indice():
    luoghi = {}
    t = TabellaAlloggiati.query.filter_by(tipo='Luoghi').first()
    for r in _tabella(t.csv) if t else []:
        if len(r['codice']) == 9:
            luoghi.setdefault(_nome(r['nome']), []).append(r)
    return luoghi


def _trova(luoghi, nome, stato, prov=''):
    """Un codice solo se non c'è dubbio: gli Stati iniziano per 1, i Comuni per 4."""
    r = [x for x in luoghi.get(_nome(nome), []) if x['codice'].startswith('1' if stato else '4')]
    if prov and not stato:
        r = [x for x in r if x['prov'].upper() == prov.upper()]
    r = [x for x in r if not x['fine']] or r
    return r[0] if len({x['codice'] for x in r}) == 1 else None


def converti(giorno):
    """Trasforma i nomi scritti (Firenze, Italia, Passaporto) nei codici ufficiali. Ritorna (convertiti, non trovati)."""
    luoghi = _indice()
    if not luoghi:
        raise h.Errore('Prima scarica le tabelle ufficiali')
    n, mancano = 0, []
    for a in (a for p in da_inviare(giorno)[0] for a in p.alloggiati):
        for campo in ('stato_nascita', 'cittadinanza'):
            v = getattr(a, campo) or ''
            if v and not v.isdigit():
                x = _trova(luoghi, v, True)
                if x:
                    setattr(a, campo, x['codice'])
                    n += 1
                else:
                    mancano.append(v)
        if a.stato_nascita == '100000100' and a.luogo_nascita and not a.luogo_nascita.isdigit():
            x = _trova(luoghi, a.luogo_nascita, False, a.provincia_nascita or '')
            if x:
                a.luogo_nascita, a.provincia_nascita, n = x['codice'], x['prov'][:2].upper(), n + 1
            else:
                mancano.append(a.luogo_nascita)
        elif (a.stato_nascita or '').isdigit() and a.stato_nascita != '100000100':
            a.luogo_nascita = a.provincia_nascita = ''          # nato all'estero: il tracciato vuole solo lo Stato
        if a.luogo_rilascio and not a.luogo_rilascio.isdigit():
            x = _trova(luoghi, a.luogo_rilascio, False) or _trova(luoghi, a.luogo_rilascio, True)
            if x:
                a.luogo_rilascio, n = x['codice'], n + 1
            else:
                mancano.append(a.luogo_rilascio)
        if _nome(a.tipo_documento) in DOCUMENTI:
            a.tipo_documento, n = DOCUMENTI[_nome(a.tipo_documento)], n + 1
    return n, sorted(set(mancano))
