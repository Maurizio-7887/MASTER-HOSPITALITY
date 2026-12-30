"""La vita dell'hotel didattico mentre l'allievo non c'è.

I colleghi (simulati) completano le pratiche dimostrative rimaste in sospeso e la domanda riempie soltanto le date
rimaste vuote, con la stessa stagionalità dell'hotel iniziale. Le prenotazioni inserite dall'allievo non si toccano:
se sono in sospeso si elencano e le gestisce lui.
"""
from academy import oggi_lavoro, academy_attiva
from collections import defaultdict
from datetime import date, datetime, time, timedelta
import random

import hotel as h
from models import (OCCUPANO, Addebito, Alloggiato, Camera, Canale, Evento, Impostazione, NotteVenduta, Ospite, PianoTariffario,
                    Prenotazione, ResidenzaLab, Restrizione, Stagione, TariffaGiorno, db)

PREFISSO = 'LAB-VITA-'
GIORNI_FUTURI = 60
SOGLIA_PASSATO = 0.35  # il passato già vissuto si completa solo se è davvero vuoto: gli indicatori letti restano validi
SOGLIA = 0.5          # si interviene solo dove l'occupazione è meno della metà di quella attesa


def automatica(p):
    """Prenotazione dimostrativa: creata dai dati iniziali o da questo modulo, mai dall'allievo."""
    if academy_attiva():      # in Academy contano solo i dati caricati con lo scenario
        return p.id <= int(Impostazione.leggi('academy_demo_fino') or 0)
    return (p.rif_canale or '').startswith(PREFISSO) or (p.ospite.email or '').endswith('@example.com')


def in_sospeso(oggi, compreso_oggi=False):
    """(arrivi da registrare, partenze da registrare), in ordine di data."""
    fino = oggi + timedelta(days=1) if compreso_oggi else oggi
    arrivi = (Prenotazione.query.filter(Prenotazione.stato == 'confermata', Prenotazione.arrivo < fino)
              .order_by(Prenotazione.arrivo, Prenotazione.id).all())
    partenze = (Prenotazione.query.filter(Prenotazione.stato == 'in_casa', Prenotazione.partenza < fino)
                .order_by(Prenotazione.partenza, Prenotazione.id).all())
    return arrivi, partenze


def _schedine(p, rnd):
    """Completa le schedine mancanti con dati fittizi coerenti e la residenza statistica."""
    from adempimenti_lab import CODICI_LAB_STATI, compila_codici_demo
    from seed_demo import NOMI
    paese = p.ospite.paese if p.ospite.paese in CODICI_LAB_STATI else 'Italia'
    anno = p.arrivo.year
    while len(p.alloggiati) < p.persone:
        primo = not p.alloggiati
        bambino = len(p.alloggiati) >= (p.adulti or 1)
        a = Alloggiato(tipo=('16' if p.persone == 1 else '17') if primo else '19', cognome=p.ospite.cognome,
                       nome=(p.ospite.nome or 'Ospite') if primo else rnd.choice(NOMI['IT'][1]),
                       sesso=(p.ospite.sesso if primo and p.ospite.sesso in ('M', 'F') else rnd.choice('MF')),
                       data_nascita=(p.ospite.data_nascita if primo and p.ospite.data_nascita else
                                     date(anno - (rnd.randint(3, 10) if bambino else rnd.randint(25, 60)), 5, 10)),
                       numero_documento=f'X{rnd.randint(1000000, 9999999)}' if primo else '')
        p.alloggiati.append(a)
    db.session.flush()
    gia = {r.alloggiato_id for r in ResidenzaLab.query.filter(ResidenzaLab.alloggiato_id.in_([a.id for a in p.alloggiati])).all()}
    for a in p.alloggiati:
        if a.id not in gia:
            compila_codici_demo(a, paese)
            db.session.add(ResidenzaLab(alloggiato_id=a.id, paese=paese, regione='Toscana' if paese == 'Italia' else ''))


def _arriva(p, rnd):
    if not p.camera_id and not h.assegna_camera(p):
        return False
    _schedine(p, rnd)
    p.stato = 'in_casa'
    p.checkin_il = datetime.combine(p.arrivo, time(rnd.randint(13, 20), rnd.randint(0, 59)))
    if p.camera and p.camera.stato == 'sporca':
        p.camera.stato = 'pulita'      # la governante l'ha preparata prima dell'arrivo
    return True


def _parte(p, rnd, oggi):
    _schedine(p, rnd)
    saldo = h.conto(p)['saldo']
    if h.spazio_formazione() and saldo < -0.009:
        # Un rimborso richiede una decisione dell'allievo, non un'uscita automatica.
        return False
    if saldo > 0.009:
        h.registra_pagamento(p, saldo, 'carta', 'Saldo al check-out (colleghi)', p.partenza)
    p.stato = 'partita'
    p.checkout_il = datetime.combine(p.partenza, time(rnd.randint(8, 11), rnd.randint(0, 59)))
    if p.camera and p.partenza == oggi:
        p.camera.stato = 'sporca'
    return True


def completa_pratiche(oggi=None, compreso_oggi=False):
    """I colleghi registrano arrivi e partenze dimostrativi in sospeso. Restituisce i conteggi."""
    oggi = oggi or oggi_lavoro()
    fatti = dict(arrivi=0, partenze=0, no_show=0, allievo=0)
    arrivi, partenze = in_sospeso(oggi, compreso_oggi)
    for p in partenze:
        if automatica(p):
            if _parte(p, random.Random('P' + p.codice), oggi):
                fatti['partenze'] += 1
            else:
                fatti['allievo'] += 1
        else:
            fatti['allievo'] += 1
    for p in arrivi:
        if not automatica(p):
            fatti['allievo'] += 1
            continue
        rnd = random.Random('A' + p.codice)
        # Come nei dati iniziali: pochi mancati arrivi, solo dai portali e solo nei giorni passati.
        if (p.canale.tipo == 'ota' and p.arrivo < oggi and rnd.random() < 0.025) or not _arriva(p, rnd):
            h.no_show(p)
            fatti['no_show'] += 1
            continue
        fatti['arrivi'] += 1
        if p.partenza < oggi or (compreso_oggi and p.partenza == oggi):
            if _parte(p, rnd, oggi):
                fatti['partenze'] += 1
            else:
                fatti['allievo'] += 1
    db.session.flush()
    return fatti


def _attesa(d, oggi, stagioni, eventi):
    """Occupazione attesa: stagione, fine settimana, eventi; per il futuro si riduce con l'anticipo."""
    k = h.coefficiente(d, stagioni)
    v = {0.72: .50, 0.80: .56, 0.95: .66, 1.05: .70, 1.10: .72, 1.22: .80, 1.25: .82}.get(k, .65)
    v += .08 if d.weekday() in (4, 5) else 0
    v += sum((e.impatto_pct or 0) / 250 for e in eventi if e.dal <= d <= e.al)
    return max(0, min(.95, v)) * max(.25, 1 - max(0, (d - oggi).days) / 90)


def riempi_vuoti(oggi=None):
    """Aggiunge soggiorni fittizi soltanto nelle date quasi vuote, dal mese scorso ai prossimi 60 giorni."""
    from seed_demo import NOMI, PESI_PAESI, _scegli
    from spazi import spazio_corrente
    oggi = oggi or oggi_lavoro()
    inizio, fine = (oggi.replace(day=1) - timedelta(days=1)).replace(day=1), oggi + timedelta(days=GIORNI_FUTURI)
    camere = [c for c in h.camere_attive()]
    piani = [p for p in PianoTariffario.query.filter_by(attivo=True).all() if p.codice.upper() in ('FLEX', 'NR', 'RO')] \
        or PianoTariffario.query.filter_by(attivo=True).all()
    canali = Canale.query.filter_by(attivo=True).all()
    if not camere or not piani or not canali:
        return 0
    stagioni, eventi = Stagione.query.all(), Evento.query.all()
    vincoli = defaultdict(list)
    for r in Restrizione.query.filter(Restrizione.data >= inizio, Restrizione.data < fine).all():
        vincoli[r.data].append(r)
    tariffe = {(t.tipo_id, t.data): t.prezzo for t in TariffaGiorno.query.filter(TariffaGiorno.data >= inizio).all()}
    prese, senza_camera = defaultdict(set), defaultdict(int)
    for p in Prenotazione.query.filter(Prenotazione.stato.in_(OCCUPANO), Prenotazione.arrivo < fine + timedelta(days=5),
                                       Prenotazione.partenza > inizio).all():
        for g in h.giorni(p.arrivo, p.partenza):
            if p.camera_id:
                prese[g].add(p.camera_id)
            else:
                senza_camera[g] += 1
    rnd = random.Random(f'{spazio_corrente()}-{oggi.isoformat()}')
    numeri = {}

    def codice(anno):
        if anno not in numeri:
            numeri[anno] = int(h.nuovo_codice(anno).split('-')[1])
        else:
            numeri[anno] += 1
        return f'H{anno}-{numeri[anno]:05d}'

    nuovi = 0
    d = inizio
    while d < fine:
        attesa = _attesa(d, oggi, stagioni, eventi)
        soglia = attesa * (SOGLIA if d >= oggi else SOGLIA_PASSATO)
        if (len(prese[d]) + senza_camera[d]) / len(camere) < soglia:
            obiettivo = max(soglia, min(1, attesa + rnd.gauss(0, .06))) * len(camere)
            libere = [c for c in camere if c.id not in prese[d]]
            rnd.shuffle(libere)
            for cam in libere:
                if len(prese[d]) + senza_camera[d] >= obiettivo:
                    break
                notti = rnd.choices([1, 2, 3], weights=[30, 45, 25])[0]
                while notti > 1 and any(cam.id in prese[d + timedelta(days=i)] for i in range(notti)):
                    notti -= 1
                regole = [r for r in vincoli[d] if not r.tipo_id or r.tipo_id == cam.tipo_id]
                if any(r.chiuso or r.chiuso_arrivo or (r.min_notti or 1) > notti for r in regole):
                    continue
                # Non si vende mai oltre la capienza, contando anche le prenotazioni senza camera assegnata.
                if any(len(prese[d + timedelta(days=i)]) + senza_camera[d + timedelta(days=i)] >= len(camere) for i in range(notti)):
                    continue
                _soggiorno(rnd, cam, rnd.choice(piani), rnd.choice(canali), d, notti, oggi, stagioni, tariffe, codice,
                           NOMI, _scegli(rnd, PESI_PAESI))
                for i in range(notti):
                    prese[d + timedelta(days=i)].add(cam.id)
                nuovi += 1
        d += timedelta(days=1)
    db.session.flush()
    return nuovi


def _soggiorno(rnd, cam, piano, canale, d, notti, oggi, stagioni, tariffe, codice, nomi, sigla):
    cognomi, primi, nazione, lingua = nomi[sigla]
    ospite = Ospite(cognome=rnd.choice(cognomi), nome=rnd.choice(primi), paese=nazione, lingua=lingua, cittadinanza=nazione,
                    sesso=rnd.choice('MF'), data_nascita=date(rnd.randint(1955, 2000), rnd.randint(1, 12), rnd.randint(1, 28)))
    db.session.add(ospite)
    adulti = 1 if cam.tipo.posti_max == 1 else rnd.choices([1, 2], weights=[15, 85])[0]
    creato = min(d, oggi) - timedelta(days=int(min(120, rnd.expovariate(1 / 25))))
    p = Prenotazione(codice=codice(creato.year), ospite=ospite, arrivo=d, partenza=d + timedelta(days=notti), adulti=adulti, bambini=0,
                     tipo_id=cam.tipo_id, piano_id=piano.id, canale_id=canale.id, camera_id=cam.id, stato='confermata',
                     creato_il=datetime.combine(creato, time(rnd.randint(8, 21), rnd.randint(0, 59))),
                     rif_canale=f'{PREFISSO}{d.isoformat()}-{cam.id}', note='Soggiorno fittizio aggiunto dal laboratorio.')
    for g in h.giorni(p.arrivo, p.partenza):
        prezzo, colazione = h.prezzo_notte(cam.tipo, piano, g, adulti, 0, stagioni, tariffe)
        p.notti_vendute.append(NotteVenduta(data=g, prezzo=prezzo, colazione=colazione))
    p.importo = round(sum(n.prezzo for n in p.notti_vendute), 2)
    p.caparra = round(p.importo * (piano.caparra_pct or 0) / 100, 2)
    db.session.add(p)
    db.session.flush()
    if d < oggi:
        _arriva(p, rnd)
        if rnd.random() < .3:
            p.addebiti.append(Addebito(data=d, descrizione='Bar: aperitivo', reparto='bar', quantita=adulti, prezzo=rnd.choice([6, 8, 10]),
                                       iva_pct=10, costo=2.5))
        if p.partenza < oggi:
            _parte(p, rnd, oggi)


def riprendi(oggi=None):
    """Riporta l'hotel a oggi: prima le pratiche dei colleghi, poi le date rimaste vuote."""
    h.blocca_spazio()
    oggi = oggi or oggi_lavoro()
    h.scadi_opzioni(oggi)
    fatti = completa_pratiche(oggi)
    # Una volta al giorno: ripremere il pulsante non aggiunge altri soggiorni.
    fatti['nuovi'] = 0
    if Impostazione.leggi('vita_aggiornata') != oggi.isoformat():
        fatti['nuovi'] = riempi_vuoti(oggi)
        Impostazione.scrivi('vita_aggiornata', oggi.isoformat())
    return fatti
