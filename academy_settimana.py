"""Settimana di lavoro: sette turni consecutivi dopo la Parte A. Virgilio verifica ciò che risulta nel PMS."""
from datetime import date, datetime, timedelta
from decimal import Decimal
import json

import hotel as h
from academy import academy_attiva, oggi_lavoro
from academy_parte_a import Lezione, _denaro, _schedina, progressi as progressi_a
from models import (db, Addebito, Alloggiato, Camera, Canale, CasoSettimanaAcademy, ChiusuraGiornataLab, ConsuntivoManutenzioneLab,
                    ManutenzioneLab, Ospite, PianoTariffario, Prenotazione, ProgressoAcademy, StornoAddebitoLab, TipoCamera, TurnoCassaLab)

FONDO = Decimal('100.00')
GUASTO = 'Condizionatore guasto'
GIORNI = (
    Lezione('S01', 'Si apre il turno', 'Una partenza, un arrivo con i documenti da registrare e una prenotazione al telefono.'),
    Lezione('S02', 'Guasto in camera', 'Il condizionatore non va: sposta gli ospiti, apri l’intervento e continua il servizio.'),
    Lezione('S03', 'Il cliente contesta il conto', 'Un addebito sbagliato alla partenza, un soggiorno che si allunga, un tecnico che finisce.'),
    Lezione('S04', 'Giornata di arrivi', 'Arriva chi hai prenotato tu, arriva una famiglia e qualcuno non si presenta.'),
    Lezione('S05', 'Posta in arrivo', 'Una cancellazione e un preventivo da mandare, mentre l’albergo lavora.'),
    Lezione('S06', 'Tutti in partenza', 'Molti conti da chiudere e un cliente senza prenotazione alla porta.'),
    Lezione('S07', 'Il rapporto alla direzione', 'Ultimo turno: chiudi la settimana e leggi i risultati.'),
)
CODICI = tuple(l.codice for l in GIORNI)


# ---------------- stato ----------------

def _riga():
    return CasoSettimanaAcademy.query.first()


def caso():
    r = _riga()
    return json.loads(r.dati) if r else None


def fatti(uid):
    return {r.codice: json.loads(r.evidenza) for r in
            ProgressoAcademy.query.filter_by(utente_id=uid).filter(ProgressoAcademy.codice.in_(CODICI)).all()}


def disponibile(uid):
    return len(progressi_a(uid)) == 12


def _inizio(d):
    return date.fromisoformat(d['inizio'])


def turno_corrente(d=None):
    """Numero del turno (1-7) della data di lavoro, None se la settimana non c'è o è finita."""
    d = d or caso()
    n = (oggi_lavoro() - _inizio(d)).days + 1 if d and academy_attiva() else 0
    return n if 1 <= n <= 7 else None


def _rapporto_fatto(n):
    return bool(ProgressoAcademy.query.filter_by(codice=CODICI[n - 1]).first())


def chiusura_bloccata(giorno):
    """Messaggio se il turno della settimana non si può ancora chiudere, altrimenti None."""
    d = caso()
    n = (giorno - _inizio(d)).days + 1 if d and academy_attiva() else 0
    if 1 <= n <= 7 and not _rapporto_fatto(n):
        return f'Settimana di lavoro, giorno {n}: completa le consegne e invia il rapporto di fine turno prima di chiudere la cassa.'
    return None


def giorno_della_settimana(giorno):
    d = caso()
    return bool(d and academy_attiva() and 1 <= (giorno - _inizio(d)).days + 1 <= 7)


# ---------------- preparazione ----------------

def _stanza(dal, al, persone, usate):
    """Una camera libera; se l'albergo è pieno si ricolloca altrove una prenotazione dimostrativa non ancora arrivata."""
    from vita_hotel import automatica
    libere = [c for c in h.camere_libere(None, dal, al) if c.tipo.posti_max >= persone
              and min(h.disponibili_per_notte(c.tipo_id, dal, al).values()) > 0 and not h.restrizioni(c.tipo_id, dal, al)]
    if libere:
        return min(libere, key=lambda c: (c.id in usate, c.stato not in ('pulita', 'ispezionata'), c.tipo.posti_max, c.numero))
    oggi = oggi_lavoro()
    for c in sorted(h.camere_attive(), key=lambda c: (c.tipo.posti_max, c.numero)):
        if c.tipo.posti_max < persone or h.restrizioni(c.tipo_id, dal, al) or c.id in h.camere_bloccate_manutenzione(dal, al):
            continue
        ostacoli = [p for p in Prenotazione.query.filter(Prenotazione.camera_id == c.id, Prenotazione.arrivo < al,
                                                         Prenotazione.partenza > dal).all() if p.stato in ('opzione', 'confermata', 'in_casa')]
        if ostacoli and all(p.stato == 'confermata' and p.arrivo >= oggi and automatica(p) for p in ostacoli):
            for p in ostacoli:
                h.cancella(p, 0)
                p.note = ((p.note or '') + ' [Settimana Academy: ospite ricollocato in un albergo vicino]').strip()[:500]
            db.session.flush()
            if c in h.camere_libere(None, dal, al) and min(h.disponibili_per_notte(c.tipo_id, dal, al).values()) > 0:
                return c
    raise ValueError(f'Non c’è una camera libera dal {dal:%d/%m/%Y} al {al:%d/%m/%Y} per preparare la settimana. Nessun dato modificato.')


def prepara(uid):
    """Una sola volta, in una transazione. Parte dalla data di lavoro corrente; non tocca le pratiche dell'allievo."""
    if not academy_attiva() or not disponibile(uid):
        raise ValueError('Completa prima tutte le lezioni A01–A12.')
    h.blocca_spazio()
    if caso():
        return caso()
    g = oggi_lavoro()
    if ChiusuraGiornataLab.query.filter_by(giorno=g).first() or TurnoCassaLab.query.filter_by(giorno=g).first():
        raise ValueError('Chiudi prima il turno di cassa già aperto oggi: la settimana comincia da una giornata nuova.')
    ro = PianoTariffario.query.filter_by(codice='RO', attivo=True).first()
    diretto = Canale.query.filter_by(tipo='diretto', attivo=True).first()
    ota = Canale.query.filter_by(tipo='ota', attivo=True).first()
    if not (ro and diretto and ota):
        raise ValueError('Servono piano Solo pernottamento, canale diretto e OTA attivi.')
    usate = set()

    def nuova(rif, nome, cognome, da, a, adulti=1, bambini=0, prezzo=100, canale=diretto, persone=(), dentro=False):
        dal, al = g + timedelta(days=da), g + timedelta(days=a)
        c = _stanza(dal, al, adulti + bambini, usate)
        usate.add(c.id)
        o = Ospite(nome=nome, cognome=cognome, email=f'{rif.lower()}@example.invalid', paese='Italia')
        db.session.add(o)
        p = h.crea_prenotazione(o, c.tipo_id, ro.id, canale.id, dal, al, adulti=adulti, bambini=bambini, camera_id=c.id,
                                prezzo_totale=prezzo, rif_canale=rif, note='Caso sintetico: settimana di lavoro Academy.')
        for i, (n, nascita) in enumerate(persone):
            _schedina(p, n, cognome, nascita, '16' if len(persone) == 1 else '17' if i == 0 else '19')
        if dentro:
            p.stato, p.checkin_il = 'in_casa', datetime.combine(dal, datetime.min.time())
        db.session.flush()
        return p

    ferri = nuova('SETT-FERRI', 'Carlo', 'Ferri', -1, 0, prezzo=120, persone=[('Carlo', date(1979, 2, 14))], dentro=True)
    gallo = nuova('SETT-GALLO', 'Marta', 'Gallo', 0, 2, adulti=2, prezzo=300)
    minibar = h.aggiungi_addebito(gallo, 'Minibar', 12)
    conti = nuova('SETT-CONTI', 'Paolo', 'Conti', 1, 5, prezzo=480, canale=ota, persone=[('Paolo', date(1968, 11, 30))])
    moretti = nuova('SETT-MORETTI', 'Sara', 'Moretti', 3, 4, adulti=2, bambini=1, prezzo=180,
                    persone=[('Sara', date(1988, 6, 1)), ('Dario', date(1986, 9, 9)), ('Nina', date(2021, 4, 20))])
    weber = nuova('SETT-WEBER', 'Hans', 'Weber', 3, 5, prezzo=220, canale=ota, persone=[('Hans', date(1960, 1, 8))])
    riva = nuova('SETT-RIVA', 'Elena', 'Riva', 12, 14, adulti=2, prezzo=260)
    if Camera.query.filter_by(attiva=True).count() <= 12:      # Tenuta: ospiti ordinari, per non lavorare in un albergo vuoto
        for rif, nome, cognome, da, a, prezzo, nascita in (
                ('SETT-MARINI', 'Rita', 'Marini', -1, 1, 200, date(1955, 8, 3)), ('SETT-VITALI', 'Aldo', 'Vitali', 1, 3, 190, date(1972, 5, 27)),
                ('SETT-LOMBARDI', 'Ivo', 'Lombardi', 2, 5, 285, date(1990, 10, 12)), ('SETT-SANTI', 'Olga', 'Santi', 4, 6, 210, date(1981, 3, 19)),
                ('SETT-COSTA', 'Bruno', 'Costa', 6, 8, 200, date(1965, 12, 5)), ('SETT-FONTI', 'Ada', 'Fonti', 0, 4, 400, date(1959, 7, 7)),
                ('SETT-NERVI', 'Teo', 'Nervi', 1, 6, 475, date(1985, 1, 22)), ('SETT-BASSI', 'Lia', 'Bassi', 3, 7, 380, date(1994, 9, 2)),
                ('SETT-RICCI', 'Ugo', 'Ricci', 5, 9, 390, date(1970, 11, 16)), ('SETT-MONTI', 'Eva', 'Monti', 5, 8, 300, date(1987, 6, 25))):
            nuova(rif, nome, cognome, da, a, prezzo=prezzo, persone=[(nome, nascita)], dentro=da < 0)
    # La notte che Conti aggiungerà al giorno 3 resta libera: la camera si sceglie per quattro notti, poi se ne vendono tre.
    ultima = max(conti.notti_vendute, key=lambda x: x.data)
    conti.notti_vendute.remove(ultima)
    conti.partenza = g + timedelta(days=4)
    conti.importo = round(sum(x.prezzo for x in conti.notti_vendute), 2)
    db.session.flush()
    # Al giorno 2 Marta Gallo cambia camera: deve essercene un'altra libera e pronta per tutto il suo soggiorno.
    if not any(c.id != gallo.camera_id and c.stato in ('pulita', 'ispezionata') for c in h.camere_libere(None, gallo.arrivo, gallo.partenza, gallo.id)):
        raise ValueError('Stanotte l’hotel è pieno: chiudi la giornata da «Oggi», poi comincia la settimana domani.')
    d = dict(inizio=str(g), ferri=ferri.id, gallo=gallo.id, gallo_camera=gallo.camera_id, minibar=minibar.id, conti=conti.id,
             moretti=moretti.id, weber=weber.id, riva=riva.id, piano=ro.id, diretto=diretto.id, tentativi={})
    db.session.add(CasoSettimanaAcademy(dati=json.dumps(d, ensure_ascii=False)))
    db.session.flush()
    return d


# ---------------- consegne ----------------

def _p(ident):
    return Prenotazione.query.filter_by(id=ident).first()


def _rif(rif):
    """L'ultima pratica attiva con quel riferimento (registrata dall'allievo)."""
    return (Prenotazione.query.filter_by(rif_canale=rif).filter(Prenotazione.stato.notin_(('cancellata', 'no_show')))
            .order_by(Prenotazione.id.desc()).first())


def _partita(p):
    return bool(p and p.stato == 'partita' and abs(h.conto(p)['saldo']) < 0.01)


def _dentro(p):
    return bool(p and p.stato in ('in_casa', 'partita'))


def _nascite(p, attese):
    return bool(p and len(p.alloggiati) == len(attese) and {a.data_nascita for a in p.alloggiati} == set(attese))


def _tipo_libero(dal, al, persone):
    for t in TipoCamera.query.order_by(TipoCamera.posti_max, TipoCamera.prezzo_base).all():
        if t.posti_max >= persone and h.camere_libere(t.id, dal, al) and min(h.disponibili_per_notte(t.id, dal, al).values()) > 0 \
                and not h.restrizioni(t.id, dal, al):
            return t
    return None


def consegne(n, d):
    """Le cose da fare nel turno: testo, dettaglio, esito letto dal PMS e pagina da aprire."""
    from flask import url_for
    from vita_hotel import in_sospeso
    g0 = _inizio(d)
    g = g0 + timedelta(days=n - 1)
    voci = []

    def giorno(i):
        return f'{g0 + timedelta(days=i):%d/%m/%Y}'

    def voce(testo, fatto, dettaglio='', nome='', url=''):
        voci.append(dict(testo=testo, fatto=bool(fatto), dettaglio=dettaglio, nome=nome, url=url))

    def scheda(p, nome='Apri la scheda'):
        return dict(nome=nome, url=url_for('front.scheda', pid=p.id)) if p else {}

    def nuova(rif, nome, cognome, da, a, adulti, stato):
        dal, al = g0 + timedelta(days=da), g0 + timedelta(days=a)
        t = _tipo_libero(dal, al, adulti)
        return dict(nome='Nuova prenotazione', url=url_for('front.nuova', nome=nome, cognome=cognome, email=f'{rif.lower()}@example.invalid',
                                                           arrivo=str(dal), partenza=str(al), adulti=adulti, bambini=0, piano_id=d['piano'],
                                                           canale_id=d['diretto'], rif_canale=rif, stato=stato, **({'tipo_id': t.id} if t else {})))

    gallo, conti = _p(d['gallo']), _p(d['conti'])
    turno = TurnoCassaLab.query.filter_by(giorno=g).first()
    voce('Apri il turno di cassa con 100 €', turno and _denaro(turno.fondo) == FONDO,
         nome='Cassa', url=url_for('laboratorio_avanzato.cassa', giorno=str(g)))

    if n == 1:
        ferri = _p(d['ferri'])
        voce('Carlo Ferri parte: incassa e fai il check-out', _partita(ferri), 'Ha dormito una notte. Incassa il saldo del conto con carta o contanti.', **scheda(ferri))
        voce('Arrivano Marta e Piero Gallo: documenti e check-in', _dentro(gallo) and _nascite(gallo, (date(1983, 7, 21), date(1981, 1, 15))),
             'Marta Gallo, nata 21/07/1983, documento LAB-MARTA. Piero Gallo, nato 15/01/1981, documento LAB-PIERO. Italiani, nati a Siena.', **scheda(gallo))
        b = _rif('SETT-BIANCHI')
        voce('Telefonata: prenota Laura Bianchi', b and b.stato in ('confermata', 'in_casa', 'partita') and b.adulti == 2 and b.bambini == 0 and
             (b.arrivo, b.partenza) == (g0 + timedelta(days=3), g0 + timedelta(days=5)) and (b.camera_id or b.stato != 'confermata'),
             f'«Buongiorno, siamo in due, vorremmo venire dal {giorno(3)} al {giorno(5)}. Confermi subito?» Riferimento SETT-BIANCHI, stato Confermata.',
             **(scheda(b) if b else nuova('SETT-BIANCHI', 'Laura', 'Bianchi', 3, 5, 2, 'confermata')))
    elif n == 2:
        vecchia = Camera.query.filter_by(id=d['gallo_camera']).first()
        voce(f'I Gallo senza aria condizionata: cambia camera', _dentro(gallo) and gallo.camera_id and gallo.camera_id != d['gallo_camera'],
             f'Lasciano la {vecchia.numero}. Dalla scheda, riquadro Camera, scegli una camera libera e pulita. Il prezzo resta quello pattuito.', **scheda(gallo))
        m = ManutenzioneLab.query.filter_by(camera_id=d['gallo_camera'], descrizione=GUASTO).first()
        voce(f'Apri l’intervento sulla camera {vecchia.numero}', m and m.dal == g and m.al == g + timedelta(days=1) and m.priorita == 'alta' and _denaro(m.costo) == 90,
             f'Descrizione «{GUASTO}», dal {giorno(1)} al {giorno(2)}, assegnatario Tecnico Demo, priorità alta, costo previsto 90 €.',
             nome='Manutenzione', url=url_for('laboratorio_avanzato.manutenzione'))
        cena = gallo and [a for a in gallo.addebiti if a.data == g and _denaro(a.totale) == 45]
        voce('I Gallo cenano da noi: 45 € sul conto camera', cena and len(cena) == 1, 'Un solo addebito da 45 €, IVA 10%, reparto ristorante, sulla loro scheda. Non si incassa adesso.', **scheda(gallo))
        voce('Arriva Paolo Conti: check-in', _dentro(conti), 'Documento già registrato. Viene da un portale.', **scheda(conti))
    elif n == 3:
        st = StornoAddebitoLab.query.filter_by(originale_id=d['minibar']).first()
        voce('I Gallo contestano il minibar: storna 12 €', st and st.motivo.strip(), '«Non abbiamo preso niente dal minibar.» Hanno ragione: storna la riga e scrivi il motivo.', **scheda(gallo))
        voce('I Gallo partono: saldo e check-out', _partita(gallo), 'Prima lo storno, poi l’incasso. Nel conto deve restare la cena.', **scheda(gallo))
        voce('Conti si ferma una notte in più', conti and _dentro(conti) and conti.partenza == g0 + timedelta(days=5),
             f'Nuova partenza {giorno(5)}. Nella sua scheda cambia Nuova partenza e premi Modifica durata.', **scheda(conti))
        m = ManutenzioneLab.query.filter_by(camera_id=d['gallo_camera'], descrizione=GUASTO).first()
        c = ConsuntivoManutenzioneLab.query.filter_by(intervento_id=m.id).first() if m else None
        voce('Il tecnico ha finito: chiudi l’intervento', m and m.stato == 'chiuso' and c and _denaro(c.costo) == 80, 'Costo finale 80 €: 10 € meno del previsto.',
             nome='Manutenzione', url=url_for('laboratorio_avanzato.manutenzione'))
    elif n == 4:
        b, moretti, weber = _rif('SETT-BIANCHI'), _p(d['moretti']), _p(d['weber'])
        voce('Arrivano i Bianchi, prenotati da te: documenti e check-in', _dentro(b) and _nascite(b, (date(1992, 2, 3), date(1990, 12, 11))),
             'Laura Bianchi, nata 03/02/1992, documento LAB-LAURA. Mirko Bianchi, nato 11/12/1990, documento LAB-MIRKO. Italiani, nati ad Arezzo.', **scheda(b))
        voce('Arriva la famiglia Moretti: check-in', _dentro(moretti), 'Due adulti e una bambina, documenti già registrati. La camera deve essere pulita.', **scheda(moretti))
        voce('Hans Weber non si presenta: registra il no show', weber and weber.stato == 'no_show', 'È sera e il portale non risponde. Il programma calcola la penale.', **scheda(weber))
    elif n == 5:
        riva = _p(d['riva'])
        voce('Email: Elena Riva cancella', riva and riva.stato == 'cancellata' and not riva.penale, f'Doveva arrivare il {giorno(12)}. Con questo anticipo non paga penali.', **scheda(riva))
        z = _rif('SETT-LENZI')
        voce('Email: preventivo per lo Studio Lenzi', z and z.stato in ('preventivo', 'opzione') and z.adulti == 1 and
             (z.arrivo, z.partenza) == (g0 + timedelta(days=30), g0 + timedelta(days=32)),
             f'Giulio Lenzi, 1 adulto, dal {giorno(30)} al {giorno(32)}, riferimento SETT-LENZI. Chiede solo il prezzo: salva come Preventivo, non confermare.',
             **(scheda(z) if z else nuova('SETT-LENZI', 'Giulio', 'Lenzi', 30, 32, 1, 'preventivo')))
    elif n == 6:
        b, s = _rif('SETT-BIANCHI'), _rif('SETT-SERRA')
        voce('Parte Paolo Conti', _partita(conti), 'Quattro notti: controlla che ci sia anche quella aggiunta.', **scheda(conti))
        voce('Partono i Bianchi', _partita(b), '', **scheda(b))
        voce('Un cliente alla porta senza prenotazione: Luca Serra', s and _dentro(s) and s.adulti == 1 and (s.arrivo, s.partenza) == (g, g + timedelta(days=1)),
             f'1 adulto, una notte, riferimento SETT-SERRA. Registra la prenotazione Confermata, poi il documento (nato 17/08/1977, LAB-LUCA) e il check-in.',
             **(scheda(s) if s else nuova('SETT-SERRA', 'Luca', 'Serra', 5, 6, 1, 'confermata')))
    elif n == 7:
        s = _rif('SETT-SERRA')
        voce('Parte Luca Serra', _partita(s), '', **scheda(s))

    arrivi, partenze = in_sospeso(g, True)
    oggi = url_for('front.cruscotto')
    voce('Tutti gli altri arrivi di oggi registrati', not arrivi, ', '.join(p.ospite.nominativo for p in arrivi[:8]), nome='Oggi', url=oggi)
    voce('Tutte le altre partenze di oggi chiuse', not partenze, ', '.join(p.ospite.nominativo for p in partenze[:8]), nome='Oggi', url=oggi)
    inizio = datetime.combine(g, datetime.min.time())
    usciti = {p.camera_id for p in Prenotazione.query.filter(Prenotazione.checkout_il >= inizio, Prenotazione.checkout_il < inizio + timedelta(days=1)).all()}
    sporche = [c.numero for c in Camera.query.filter(Camera.id.in_(usciti or {0}), Camera.stato == 'sporca').order_by(Camera.numero).all()]
    voce('Camere dei partiti rifatte', not sporche, 'Da rifare: ' + ', '.join(sporche) if sporche else '', nome='Housekeeping', url=url_for('front.housekeeping'))
    return voci


# ---------------- rapporto di fine turno ----------------

def _kpi(d):
    from controllo import analisi
    g0 = _inizio(d)
    return analisi(g0, g0 + timedelta(days=7))['kpi']


def domande(n, d):
    """(chiave, domanda, dove si legge)."""
    r = [('camere', 'Camere occupate stanotte', 'Pagina Oggi, riquadro Ospiti in casa'),
         ('contanti', 'Contanti che devono esserci in cassa, in euro', 'Cassa: fondo più incassi in contanti')]
    if n == 7:
        g0 = _inizio(d)
        dove = f'Controllo, dal {g0:%d/%m/%Y} al {g0 + timedelta(days=6):%d/%m/%Y}'
        r += [('occupazione', 'Occupazione della settimana, in percentuale', dove), ('adr', 'ADR della settimana, in euro', dove),
              ('revpar', 'RevPAR della settimana, in euro', dove)]
    return r


def attesi(n, d):
    from cassa_avanzata import totali_metodi
    g = _inizio(d) + timedelta(days=n - 1)
    turno = TurnoCassaLab.query.filter_by(giorno=g).first()
    out = dict(camere=Decimal(Prenotazione.query.filter_by(stato='in_casa').count()),
               contanti=(_denaro(turno.fondo) if turno else FONDO) + totali_metodi(g)['contanti'])
    if n == 7:
        k = _kpi(d)
        out.update(occupazione=Decimal(str(round((k['occupazione'] or 0) * 100, 1))), adr=_denaro(round(k['adr'] or 0, 2)), revpar=_denaro(round(k['revpar'] or 0, 2)))
    return out


def rapporto(uid, n, dati):
    """Registra il rapporto del turno. Ritorna (stato http, messaggio)."""
    if not academy_attiva() or not disponibile(uid):
        return 409, 'Completa prima la Parte A.'
    h.blocca_spazio()
    r = _riga()
    d = caso()
    if not d or turno_corrente(d) != n:
        return 409, 'Il rapporto riguarda il turno della data di lavoro: ricarica la pagina.'
    codice = CODICI[n - 1]
    if codice in fatti(uid):
        return 200, 'Rapporto già inviato: chiudi la cassa.'
    mancano = [v['testo'] for v in consegne(n, d) if not v['fatto']]
    if mancano:
        return 422, 'Prima del rapporto manca ancora: ' + '; '.join(mancano) + '.'
    giusti, sbagliate, date_ = attesi(n, d), [], {}
    for k, domanda, dove in domande(n, d):
        v = _denaro(str(dati.get(k, '')).replace('€', '').replace('%', '').strip())
        date_[k] = str(v)
        if v is None or abs(v - giusti[k]) > (Decimal('0.1') if k == 'occupazione' else Decimal('0.01')):
            sbagliate.append(f'{domanda} ({dove})')
    tentativi = d.setdefault('tentativi', {})
    tentativi[codice] = tentativi.get(codice, 0) + 1
    r.dati = json.dumps(d, ensure_ascii=False)
    if sbagliate:
        return 422, 'Ricontrolla: ' + '; '.join(sbagliate) + '.'
    db.session.add(ProgressoAcademy(utente_id=uid, codice=codice, giorno=oggi_lavoro(),
                                    evidenza=json.dumps({'codice': codice, 'tentativi': tentativi[codice], **date_}, ensure_ascii=False)))
    db.session.flush()
    return 200, f'Rapporto del giorno {n} approvato. Adesso conta la cassa e chiudi il turno: la data passerà a domani.'


# ---------------- vista ----------------

def vista(uid):
    d = caso()
    xs = fatti(uid)
    r = dict(sbloccata=disponibile(uid), pronta=bool(d), fatti=xs, giorni=GIORNI, n=None, finita=False, consegne=[], domande=[], lezione=None)
    if not d:
        return r
    g0 = _inizio(d)
    r['date'] = [g0 + timedelta(days=i) for i in range(7)]
    n = turno_corrente(d)
    r['n'] = n
    r['finita'] = n is None
    if n:
        r.update(lezione=GIORNI[n - 1], consegne=consegne(n, d), domande=domande(n, d), rapporto=CODICI[n - 1] in xs or _rapporto_fatto(n))
        r['mancano'] = sum(not v['fatto'] for v in r['consegne'])
    else:
        k = _kpi(d)
        r['risultati'] = dict(occupazione=k['occupazione'], adr=k['adr'], revpar=k['revpar'])
        r['tentativi'] = {c: x.get('tentativi') for c, x in xs.items()}
    return r
