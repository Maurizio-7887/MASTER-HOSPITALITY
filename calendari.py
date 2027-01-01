"""Calendari iCal con i portali (Airbnb, Booking, Vrbo): si pubblica quando la tipologia è piena e si leggono le date vendute là.

L'iCal porta solo le date: niente prezzi e niente dati dell'ospite. Va bene per appartamenti e piccole strutture; per un
hotel con molte camere serve un channel manager con contratto. La lettura parte quando la si chiede.
"""
import hashlib
import secrets
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import hotel as h
from academy import oggi_lavoro
from models import CalendarioPortale, Ospite, Prenotazione, Restrizione, db

PORTALI = ('airbnb.', 'booking.com', 'vrbo.com', 'homeaway.', 'abritel.fr', 'fewo-direkt.de', 'tripadvisor.')
MAX_BYTE = 1_000_000
CHIUSE = ('not available', 'closed', 'blocked', 'non disponibile', 'unavailable')


def controlla_url(url):
    """Solo https e solo i portali conosciuti: il programma non deve aprire indirizzi qualsiasi."""
    u = urlsplit(url or '')
    host = (u.hostname or '').lower()
    def del_portale(p):
        if p.endswith('.'):            # airbnb.it, airbnb.com, www.airbnb.co.uk
            pezzi = host.split('.')
            return p[:-1] in pezzi[-3:-1] and not (len(pezzi) >= 3 and pezzi[-3] == p[:-1] and pezzi[-2] not in ('co', 'com'))
        return host == p or host.endswith('.' + p)
    if u.scheme != 'https' or u.username or u.port not in (None, 443) or not any(del_portale(p) for p in PORTALI):
        raise h.Errore('Indirizzo non riconosciuto: incolla il link https del calendario di Airbnb, Booking, Vrbo o Tripadvisor')
    return url.strip()


def crea(canale, tipo):
    c = CalendarioPortale(canale_id=canale.id, tipo_id=tipo.id, token=secrets.token_urlsafe(24))
    db.session.add(c)
    db.session.flush()
    return c


def _testo(s):
    return s.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


def esporta(cal):
    """Solo «non disponibile» e le date: nessun nome di ospite esce dal gestionale."""
    oggi = oggi_lavoro()
    a = oggi + timedelta(days=365)
    liberi = h.disponibili_per_notte(cal.tipo_id, oggi, a)
    chiusi = {r.data for r in Restrizione.query.filter(Restrizione.data >= oggi, Restrizione.data < a, Restrizione.chiuso.is_(True)).all()
              if r.tipo_id in (None, cal.tipo_id)}
    pieni = [d for d in h.giorni(oggi, a) if liberi[d] <= 0 or d in chiusi]
    blocchi = []
    for d in pieni:
        if blocchi and blocchi[-1][1] == d:
            blocchi[-1][1] = d + timedelta(days=1)
        else:
            blocchi.append([d, d + timedelta(days=1)])
    ora = datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')
    out = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//MASTER HOSPITALITY//Calendario//IT', 'CALSCALE:GREGORIAN']
    for d1, d2 in blocchi:
        out += ['BEGIN:VEVENT', f'UID:mh-{cal.id}-{d1:%Y%m%d}@master-hospitality', f'DTSTAMP:{ora}', f'DTSTART;VALUE=DATE:{d1:%Y%m%d}',
                f'DTEND;VALUE=DATE:{d2:%Y%m%d}', f'SUMMARY:{_testo("Non disponibile")}', 'END:VEVENT']
    return '\r\n'.join(out + ['END:VCALENDAR', ''])


def prova(cal):
    """Calendario inventato di un portale: una prenotazione, sempre la stessa per questo collegamento."""
    oggi = oggi_lavoro()
    gia = Prenotazione.query.filter_by(rif_canale=_rif(cal, 'PROVA-1')).first()
    dal = gia.arrivo if gia else next((oggi + timedelta(days=i) for i in range(40, 120)
                                      if min(h.disponibili_per_notte(cal.tipo_id, oggi + timedelta(days=i), oggi + timedelta(days=i + 2)).values()) > 0), oggi + timedelta(days=40))
    return (f'BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:PROVA-1\r\nDTSTART;VALUE=DATE:{dal:%Y%m%d}\r\nDTEND;VALUE=DATE:{dal + timedelta(days=2):%Y%m%d}\r\n'
            'SUMMARY:Reserved\r\nEND:VEVENT\r\nEND:VCALENDAR')


def leggi(testo):
    if 'BEGIN:VCALENDAR' not in testo:
        raise h.Errore('Il file non è un calendario iCal (.ics)')
    righe = []
    for r in testo.replace('\r\n', '\n').split('\n'):
        if r[:1] in (' ', '\t') and righe:
            righe[-1] += r[1:]
        else:
            righe.append(r)
    eventi, ev = [], None
    for r in righe:
        if r.strip() == 'BEGIN:VEVENT':
            ev = {'uid': '', 'titolo': ''}
        elif r.strip() == 'END:VEVENT':
            if ev and ev.get('dal') and ev.get('al') and ev['al'] > ev['dal']:
                ev['uid'] = ev['uid'] or f'{ev["dal"]}-{ev["al"]}'
                eventi.append(ev)
            ev = None
        elif ev is not None and ':' in r:
            k, _, v = r.partition(':')
            k = k.split(';')[0].upper()
            if k in ('DTSTART', 'DTEND'):
                try:
                    ev['dal' if k == 'DTSTART' else 'al'] = datetime.strptime(v.strip()[:8], '%Y%m%d').date()
                except ValueError:
                    pass
            elif k == 'UID':
                ev['uid'] = v.strip()
            elif k == 'SUMMARY':
                ev['titolo'] = v.strip()
    return eventi


def _rif(cal, uid):
    return f'ICAL-{cal.id}-' + hashlib.sha256(uid.encode()).hexdigest()[:20]


def importa(cal, testo):
    """Ogni evento entra una volta sola. Ciò che sparisce dal portale si segnala e non si cancella da solo."""
    eventi = leggi(testo)
    h.blocca_spazio()
    oggi = oggi_lavoro()
    from models import PianoTariffario
    piano = PianoTariffario.query.filter_by(attivo=True, rimborsabile=True).order_by(PianoTariffario.id).first() or PianoTariffario.query.filter_by(attivo=True).first()
    if not piano:
        raise h.Errore('Serve almeno un piano tariffario attivo')
    n = {'nuove': 0, 'presenti': 0, 'nostre': 0, 'overbooking': 0, 'spostate': 0, 'saltate': 0}
    visti = set()
    for ev in eventi:
        if ev['dal'] < oggi:
            continue
        rif = _rif(cal, ev['uid'])
        visti.add(rif)
        p = Prenotazione.query.filter_by(rif_canale=rif).filter(Prenotazione.stato != 'cancellata').first()
        if p:
            if (p.arrivo, p.partenza) != (ev['dal'], ev['al']) and '[date cambiate' not in (p.note or ''):
                p.note = (f'[date cambiate sul portale: {ev["dal"]:%d/%m/%Y}–{ev["al"]:%d/%m/%Y}] ' + (p.note or ''))[:500]
                n['spostate'] += 1
            else:
                n['presenti'] += 1
            continue
        if (ev['al'] - ev['dal']).days > 60:
            n['saltate'] += 1
            continue
        chiusa = any(k in ev['titolo'].lower() for k in CHIUSE)
        liberi = min(h.disponibili_per_notte(cal.tipo_id, ev['dal'], ev['al']).values())
        if chiusa and (liberi <= 0 or not cal.chiuse_come_prenotazioni):
            n['nostre' if liberi <= 0 else 'saltate'] += 1     # di solito è il nostro «non disponibile» che torna indietro
            continue
        o = Ospite(cognome=f'Ospite {cal.canale.nome}'[:60], nome='')
        db.session.add(o)
        h.crea_prenotazione(o, cal.tipo_id, piano.id, cal.canale_id, ev['dal'], ev['al'], 1, 0, 'confermata', rif_canale=rif, forza=True,
                            note='Dal calendario del portale: completa nome, persone e prezzo.')
        n['overbooking' if liberi <= 0 else 'nuove'] += 1
    sparite = [p for p in Prenotazione.query.filter(Prenotazione.rif_canale.like(f'ICAL-{cal.id}-%'), Prenotazione.stato == 'confermata',
                                                    Prenotazione.arrivo >= oggi).all() if p.rif_canale not in visti]
    for p in sparite:
        if '[non più sul portale]' not in (p.note or ''):
            p.note = ('[non più sul portale] ' + (p.note or ''))[:500]
    n['sparite'] = len(sparite)
    pezzi = [(n['nuove'], 'nuove'), (n['presenti'], 'già presenti'), (n['nostre'], 'già occupate da noi'), (n['overbooking'], 'IN OVERBOOKING'),
             (n['spostate'], 'con date cambiate'), (n['sparite'], 'non più sul portale: verifica'), (n['saltate'], 'saltate')]
    cal.letto_il, cal.esito = datetime.utcnow(), ', '.join(f'{v} {t}' for v, t in pezzi if v) or 'nessuna data venduta'
    return n


def scarica(cal):
    from ospite_online import simulato
    if simulato():
        raise h.Errore('Nel corso non ci si collega ai portali: carica un file .ics')
    import requests
    url = controlla_url(cal.url)
    try:
        # Nessun reindirizzamento: potrebbe portare fuori dai portali permessi.
        with requests.get(url, timeout=12, stream=True, allow_redirects=False) as r:
            if r.status_code != 200:
                raise h.Errore(f'Il portale ha risposto con errore {r.status_code}: ricontrolla il link')
            dati = b''
            for pezzo in r.iter_content(65536):
                dati += pezzo
                if len(dati) > MAX_BYTE:
                    raise h.Errore('Calendario troppo grande')
    except requests.RequestException:
        raise h.Errore('Il portale non risponde: riprova fra qualche minuto') from None
    return dati.decode('utf-8', 'replace')
