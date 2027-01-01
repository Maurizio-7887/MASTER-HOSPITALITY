"""Relazione professionale del lavoro svolto: una scheda per ogni operazione, con lo stesso schema del corso Amministrazione 5.0.

Fase aziendale · esito · finalità · dati della consegna · risultato atteso · confronto atteso/allievo · operazione effettivamente registrata ·
che cosa è successo · valori prima → dopo. La scheda si fotografa quando l'operazione viene superata: il lavoro successivo non la cambia.
Legge soltanto i record del PMS; un problema qui non deve mai impedire all'allievo di superare la lezione.
"""
import json
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import current_app

import academy_parte_a as A
import academy_parte_b as B
import academy_parte_c as C
import academy_parte_e as E
import academy_settimana as S
import hotel as h
from academy import oggi_lavoro
from academy_relazione_testi import TESTI
from models import (Addebito, Camera, Canale, CheckinOnline, ChiusuraGiornataLab, ComandaLab, ConsuntivoManutenzioneLab, ContoPaganteLab,
                    ContrattoAgenziaLab, CopiaTariffeAcademy, DocumentoPaganteLab, EsitoFiscaleLab, GruppoLab, GruppoPrenotazioneLab, ManutenzioneLab,
                    MovimentoPosLab, Pagamento, PianoTariffario, Prenotazione, ProgressoAcademy, RelazioneAcademy, ResidenzaLab, RoomingGruppoLab,
                    SchedinaInviata, ServizioExtra, ServizioRichiesto, StornoAddebitoLab, TentativoAcademy, TipoCamera, TurnoCassaLab, db)

PARTI = (('A', 'Parte A · Ricevimento, conto e cassa', A.LEZIONI), ('S', 'Settimana di lavoro', S.GIORNI), ('B', 'Parte B · Listino e portali', B.LEZIONI),
         ('C', 'Parte C · Fisco e adempimenti', C.LEZIONI), ('E', 'Parte E · L’hotel online', E.LEZIONI))
FOTO = 'X00'
STATI = {'preventivo': 'Preventivo', 'opzione': 'Opzione', 'confermata': 'Confermata', 'in_casa': 'In casa', 'partita': 'Partita',
         'cancellata': 'Cancellata', 'no_show': 'No show', 'pulita': 'Pulita', 'ispezionata': 'Ispezionata', 'sporca': 'Da rifare', 'fuori_servizio': 'Fuori servizio'}


# ---------------- come si scrivono i valori ----------------

def _num(v):
    try:
        n = Decimal(str(v).replace('€', '').replace('%', '').replace(',', '.').strip())
        return n if n.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def eur(v):
    n = _num(v)
    return '—' if n is None else f'{n:,.2f}'.replace(',', '·').replace('.', ',').replace('·', '.') + '\u00a0€'


def gg(v):
    if isinstance(v, str) and v:
        v = date.fromisoformat(v[:10])
    return f'{v:%d/%m/%Y}' if v else '—'


def st(v):
    return STATI.get(v, str(v or '—').capitalize())


def cc(p):
    return p.camera.numero if p and p.camera else '—'


def _nome(modello, ident):
    x = modello.query.filter_by(id=ident).first()
    return x.nome if x else '—'


class Scheda:
    """Raccoglie confronto, documento e spiegazione di una operazione."""

    def __init__(self):
        self.controlli, self.documenti, self.frasi = [], [], []

    def c(self, nome, atteso, reale, ok=None):
        self.controlli.append(dict(nome=nome, atteso=str(atteso), reale='—' if reale in (None, '') else str(reale), diff='',
                                   ok=bool(reale not in (None, '') and str(atteso) == str(reale)) if ok is None else bool(ok)))

    def e(self, nome, atteso, reale):
        a, r = _num(atteso), _num(reale)
        ok = a is not None and r is not None and abs(a - r) < Decimal('0.005')
        self.controlli.append(dict(nome=nome, atteso=eur(a), reale=eur(r), diff='' if ok or r is None or a is None else eur(r - a), ok=ok))

    def doc(self, titolo, testa, righe, nota=''):
        self.documenti.append(dict(titolo=titolo, testa=list(testa), righe=[[str(x) for x in r] for r in righe], nota=nota))

    def f(self, *testi):
        self.frasi.extend(t for t in testi if t)

    def pratica(self, p, titolo='Prenotazione'):
        if not p:
            return
        self.doc(f'{titolo} {p.codice} · {p.ospite.nominativo}', ('Voce', 'Valore'), [
            ('Stato', st(p.stato)), ('Periodo', f'{gg(p.arrivo)} – {gg(p.partenza)} · {p.notti} nott{"e" if p.notti == 1 else "i"}'),
            ('Camera', f'{cc(p)} · {p.tipo.nome}'), ('Ospiti', f'{p.adulti} adult{"o" if p.adulti == 1 else "i"}, {p.bambini} bambin{"o" if p.bambini == 1 else "i"}'), ('Piano e canale', f'{p.piano.nome} · {p.canale.nome}'),
            ('Importo del soggiorno', eur(p.importo)), ('Riferimento', p.rif_canale or '—')])

    def folio(self, p, titolo='Conto'):
        if not p:
            return
        k = h.conto(p)
        righe = [(gg(r['data']), r['descrizione'], eur(r['totale'])) for r in k['righe']]
        righe += [('', 'Imposta di soggiorno', eur(k['tassa']['totale'])), ('', 'Totale del conto', eur(k['totale']))]
        righe += [(gg(x.data), f'Pagamento · {x.metodo}', eur(-x.importo)) for x in p.pagamenti] + [('', 'Saldo', eur(k['saldo']))]
        self.doc(f'{titolo} {p.codice} · {p.ospite.nominativo}', ('Data', 'Riga', 'Importo'), righe,
                 '✓ Totale − pagamenti = saldo.' if abs(k['totale'] - k['pagato'] - k['saldo']) < .01 else '⚠ Il conto non quadra: segnalalo al docente.')


# ---------------- Parte A ----------------

def _parte_a(s, codice, risposta):
    d = A.caso()
    f, g = d['a01'], A._data(d['giorno'])
    p, fam, usc = A._a01(d), A._p(d['famiglia']), A._p(d['uscita'])
    if codice in ('A01', 'A02'):
        x = timedelta(days=0 if codice == 'A01' else 1)
        s.c('Ospite', f"{f['nome']} {f['cognome']}", f'{p.ospite.nome} {p.ospite.cognome}' if p else '')
        s.c('Arrivo', gg(A._data(f['arrivo']) + x), gg(p.arrivo) if p else '')
        s.c('Partenza', gg(A._data(f['partenza']) + x), gg(p.partenza) if p else '')
        s.c('Tipologia', _nome(TipoCamera, f['tipo_id']), p.tipo.nome if p else '')
        s.c('Stato', 'Confermata', st(p.stato) if p else '')
        s.c('Camera assegnata', 'una camera libera', cc(p) if p and p.camera else '', ok=bool(p and A._camera_valida(p)))
        if codice == 'A02' and p:
            s.e('Somma delle notti = importo', p.importo, sum(n.prezzo for n in p.notti_vendute))
        s.pratica(p)
        if p and codice == 'A01':
            s.f(f'La camera {cc(p)} è impegnata dal {gg(p.arrivo)} al {gg(p.partenza)}: nessun altro può prenotarla.',
                f'L’albergo ha venduto {p.notti} notti per {eur(p.importo)}. Non è ancora un incasso: i soldi entrano quando l’ospite paga.',
                'Il preventivo da solo non bloccava la camera; la conferma sì.')
        elif p:
            s.doc('Notti vendute', ('Notte', 'Prezzo'), [(gg(n.data), eur(n.prezzo)) for n in p.notti_vendute])
            s.f(f'La notte del {gg(f["arrivo"])} è tornata in vendita e si è occupata quella del {gg(p.partenza - timedelta(days=1))}.',
                f'Le notti restano due e il prezzo è {eur(p.importo)}.')
    elif codice == 'A03':
        ob = A._p(d['overbooking'])
        dal, al, uno = A._data(d['ob_dal']), A._data(d['ob_al']), timedelta(days=1)
        cambio = bool(ob and (ob.arrivo, ob.partenza) == (dal, al) and ob.tipo_id != d['ob_tipo'])
        dopo = bool(ob and (ob.arrivo, ob.partenza) == (dal + uno, al + uno) and ob.tipo_id == d['ob_tipo'])
        s.c('Soluzione trovata', 'altra tipologia, oppure stessa tipologia il giorno dopo',
            f'altra tipologia: {ob.tipo.nome}' if cambio else 'stessa tipologia, un giorno dopo' if dopo else '', ok=cambio or dopo)
        s.c('Stato', 'Confermata', st(ob.stato) if ob else '')
        s.c('Camera assegnata', 'una camera libera', cc(ob) if ob and ob.camera else '', ok=bool(ob and A._camera_valida(ob)))
        s.pratica(ob)
        if ob:
            s.f(f'{ob.ospite.nominativo} aveva una prenotazione ma nessun letto: la tipologia {_nome(TipoCamera, d["ob_tipo"])} era venduta una volta di troppo.',
                f'Ora ha la camera {cc(ob)} dal {gg(ob.arrivo)} al {gg(ob.partenza)}: il cliente è salvo e la disponibilità non è più negativa.')
    elif codice == 'A04':
        attesi = {'Marco': date(1985, 5, 10), 'Giulia': date(1987, 4, 5), 'Leo': date(2019, 3, 8)}
        veri = {a.nome: a.data_nascita for a in fam.alloggiati} if fam else {}
        s.c('Alloggiati registrati', 3, len(fam.alloggiati) if fam else '')
        for n, nato in attesi.items():
            s.c(f'Data di nascita di {n}', gg(nato), gg(veri[n]) if veri.get(n) else '')
        s.c('Stato', 'In casa', st(fam.stato) if fam else '', ok=bool(fam and fam.stato in ('in_casa', 'partita')))
        s.c('Check-in del giorno', gg(g), gg(fam.checkin_il.date()) if fam and fam.checkin_il else '')
        if fam:
            s.doc(f'Schedine di {fam.codice} · camera {cc(fam)}', ('Ospite', 'Nascita', 'Cittadinanza', 'Documento'),
                  [(f'{a.nome} {a.cognome}', gg(a.data_nascita), a.cittadinanza, a.numero_documento) for a in fam.alloggiati])
            s.f(f'La camera {cc(fam)} passa da prenotata a occupata.', 'Ogni persona che dorme in albergo ha la sua schedina, anche il bambino.',
                'Da adesso il conto è aperto: si possono addebitare servizi in camera.')
    elif codice == 'A05':
        t, atteso = h.tassa(fam) if fam else {}, Decimal(d['tassa']) * 6
        s.c('Persone che pagano', 2, t.get('persone'))
        s.c('Notti tassate', 3, t.get('notti'))
        s.e('Imposta calcolata dal programma', atteso, t.get('totale'))
        s.e('Imposta calcolata dall’allievo', atteso, risposta)
        s.doc('Calcolo dell’imposta', ('Ospite', 'Nascita', 'Paga?'),
              [(f'{a.nome} {a.cognome}', gg(a.data_nascita), 'no, esente per età' if a.nome == 'Leo' else 'sì') for a in (fam.alloggiati if fam else [])],
              f'2 persone × 3 notti × {eur(d["tassa"])} = {eur(atteso)}')
        s.f(f'L’imposta di {eur(atteso)} sta nel conto ma non è un ricavo: l’hotel la incassa per il Comune.', 'Leo ha 8 anni ed è esente; la caparra non riduce l’imposta.')
    elif codice == 'A06':
        orig = Addebito.query.filter_by(id=d['errato'], prenotazione_id=d['uscita']).first()
        sto = StornoAddebitoLab.query.filter_by(originale_id=d['errato']).first()
        riga = Addebito.query.filter_by(id=sto.storno_id).first() if sto else None
        k = h.conto(usc) if usc else {}
        s.e('Addebito sbagliato, ancora visibile', 25, orig.totale if orig else None)
        s.e('Riga di storno', -25, riga.totale if riga else None)
        s.c('Motivo dello storno', 'scritto', 'scritto' if sto and sto.motivo.strip() else '')
        s.e('Totale corretto del conto', 240 + Decimal(d['tassa']) * 2, k.get('totale'))
        s.e('Saldo alla partenza', 0, k.get('saldo'))
        s.c('Stato', 'Partita', st(usc.stato) if usc else '')
        s.folio(usc)
        s.f(f'L’errore non è stato cancellato: restano la riga da 25 € e il suo storno, con il motivo «{sto.motivo}».' if sto else '',
            'Incassato il residuo, il conto è a zero e l’ospite può partire.', f'La camera {cc(usc)} passa a «da rifare».')
    elif codice == 'A07':
        stato = usc.camera.stato if usc and usc.camera else ''
        s.c(f'Stato della camera {cc(usc)}', 'Pulita o Ispezionata', st(stato) if stato else '', ok=stato in ('pulita', 'ispezionata'))
        s.doc('Camera', ('Camera', 'Tipologia', 'Stato'), [(cc(usc), usc.tipo.nome if usc else '—', st(stato))])
        s.f(f'La camera {cc(usc)} è di nuovo vendibile e assegnabile a un arrivo.')
    elif codice == 'A08':
        m = ManutenzioneLab.query.filter_by(camera_id=usc.camera_id, descrizione=A.TICKET).first() if usc else None
        k = ConsuntivoManutenzioneLab.query.filter_by(intervento_id=m.id).first() if m else None
        s.c('Periodo', f'{gg(g + timedelta(days=1))} – {gg(g + timedelta(days=2))}', f'{gg(m.dal)} – {gg(m.al)}' if m else '')
        s.c('Assegnatario', 'Tecnico Demo', m.assegnatario if m else '')
        s.c('Priorità', 'Alta', st(m.priorita) if m else '')
        s.e('Costo previsto', 120, m.costo if m else None)
        s.e('Costo finale', 95, k.costo if k else None)
        s.c('Stato', 'Chiuso', st(m.stato) if m else '')
        if m:
            s.doc(f'Intervento n. {m.id} · camera {cc(usc)}', ('Voce', 'Valore'), [('Descrizione', m.descrizione), ('Previsto', eur(m.costo)), ('Finale', eur(k.costo) if k else '—'),
                                                                                ('Scostamento', eur(k.costo - m.costo) if k else '—')])
            s.f('Durante l’intervento la camera non si può vendere.', 'Si è speso meno del previsto: 25 € di risparmio.' if k and k.costo == 95 else '')
    elif codice == 'A09':
        turno = TurnoCassaLab.query.filter_by(giorno=g).first()
        ban = [x for x in ComandaLab.query.filter_by(modalita='immediato', stato='chiusa').all() if A._pos_corrisponde(x, A.BANCO, 27.50)]
        cam = [x for x in ComandaLab.query.filter_by(modalita='camera', prenotazione_id=d['famiglia'], stato='chiusa').all() if A._pos_corrisponde(x, A.CAMERA_POS, 30)]
        mov = MovimentoPosLab.query.filter_by(comanda_id=ban[0].id, giorno=g, tipo='incasso').first() if ban else None
        add = [r for r in fam.addebiti if cam and r.descrizione == f'POS LAB {cam[0].id}/1 {A.CAMERA_POS}'] if fam else []
        s.e('Fondo cassa', 100, turno.fondo if turno else None)
        s.e('Incasso al banco', 27.50, mov.importo if mov else None)
        s.e('Addebito sulla camera dei Rossi', 30, add[0].totale if add else None)
        s.c('Incasso separato dei 30 €', 'nessuno', ('nessuno' if not MovimentoPosLab.query.filter_by(comanda_id=cam[0].id).first() else 'presente') if cam else '')
        s.doc('Comande', ('Comanda', 'Modalità', 'Totale', 'Pagamento'),
              [(f'n. {x.id}', 'al banco', eur(x.totale), mov.metodo if mov else '—') for x in ban[:1]] + [(f'n. {x.id}', f'in camera {cc(fam)}', eur(x.totale), 'sul conto, alla partenza') for x in cam[:1]])
        s.f('I 27,50 € sono già in cassa. I 30 € no: stanno sul conto dei Rossi e si incassano alla partenza.', 'La vendita è una sola anche quando il pagamento arriva dopo.')
    elif codice == 'A10':
        ts = Decimal(d['tassa']) * 2
        dati = {}
        for k in ContoPaganteLab.query.filter_by(prenotazione_id=d['uscita']).all():
            x = DocumentoPaganteLab.query.filter_by(conto_id=k.id).first()
            if x:
                dati[k.intestatario] = (x.numero, json.loads(x.snapshot))
        for nome, chi, tot, imp in (('Azienda', A.AZIENDA, Decimal(200), Decimal(0)), ('Ospite', A.OSPITE, 40 + ts, ts)):
            q = dati.get(chi, (None, {}))[1]
            v = lambda k: Decimal(q[k]) / 100 if k in q else None  # noqa: E731
            s.e(f'{nome}: totale', tot, v('totale'))
            s.e(f'{nome}: incassi attribuiti', tot, v('incassi'))
            s.e(f'{nome}: imposta di soggiorno', imp, v('tassa'))
        s.doc('Prospetti emessi', ('Prospetto', 'Intestatario', 'Totale', 'Saldo'), [(n, k, eur(Decimal(q['totale']) / 100), eur(Decimal(q['saldo']) / 100)) for k, (n, q) in dati.items()])
        s.f('Lo stesso conto è stato diviso fra due paganti: la somma dei due prospetti è il conto dei Neri.', 'Nessun nuovo ricavo e nessun nuovo incasso.')
    elif codice == 'A11':
        gr = GruppoLab.query.filter_by(nome=A.GRUPPO).first()
        rl = json.loads(r.contenuto) if gr and (r := RoomingGruppoLab.query.filter_by(gruppo_id=gr.id).first()) else []
        legate = {x.prenotazione_id for x in GruppoPrenotazioneLab.query.filter_by(gruppo_id=gr.id).all()} if gr else set()
        s.c('Referente', A.REFERENTE, gr.referente if gr else '')
        s.c('Periodo', f"{gg(d['gr_dal'])} – {gg(d['gr_al'])}", f'{gg(gr.arrivo)} – {gg(gr.partenza)}' if gr else '')
        s.c('Prenotazioni collegate', 2, len(legate & set(d['gruppo'])) if gr else '')
        s.c('Nomi nella rooming list', 2, len(rl) if gr else '')
        s.c('Stato del gruppo', 'Confermato', st(gr.stato) if gr else '', ok=bool(gr and gr.stato in ('confermato', 'chiuso')))
        s.doc('Rooming list', ('Prenotazione', 'Ospite', 'Camera', 'Importo'), [(p.codice, p.ospite.nominativo, cc(p), eur(p.importo)) for p in map(A._p, d['gruppo']) if p])
        s.f('Due prenotazioni sciolte sono diventate un gruppo con un solo referente.', 'La rooming list dice chi dorme dove: reception e piani lavorano sullo stesso elenco.')
    elif codice == 'A12':
        ns, chi = A._p(d['no_show']), ChiusuraGiornataLab.query.filter_by(giorno=g).first()
        q = json.loads(chi.snapshot) if chi else {}
        so, ca = q.get('sospesi', {}), q.get('cassa_lab', {})
        s.c('Irene Assente', 'No show', st(ns.stato) if ns else '')
        s.c('Arrivi sospesi', 0, so.get('arrivi'))
        s.c('Partenze sospese', 0, so.get('partenze'))
        s.e('Scarto di cassa', 0, ca.get('scarto'))
        s.c('Data di lavoro', f'dopo il {gg(g)}', gg(oggi_lavoro()), ok=oggi_lavoro() > g)
        s.doc(f'Chiusura del {gg(g)}', ('Voce', 'Valore'), [('Fondo', eur(ca.get('fondo'))), ('Scarto', eur(ca.get('scarto'))), ('Penale del no show', eur(ns.penale if ns else None))])
        s.f('La giornata è archiviata: i suoi numeri non cambiano più.', f'L’albergo lavora ora al {gg(oggi_lavoro())}.')


# ---------------- settimana ----------------

def _settimana(s, codice, risposta):
    d, n = S.caso(), S.CODICI.index(codice) + 1
    giorno = S._inizio(d) + timedelta(days=n - 1)
    for v in S.consegne(n, d):
        s.c(v['testo'], 'fatto', 'fatto' if v['fatto'] else '')
    if isinstance(risposta, dict):
        giusti = S.attesi(n, d)
        for k, domanda, _ in S.domande(n, d):
            if k in ('camere', 'occupazione'):
                a, r = giusti[k], _num(risposta.get(k))
                s.c('Rapporto · ' + domanda, f'{a.normalize():f}'.replace('.', ','), '' if r is None else f'{r.normalize():f}'.replace('.', ','),
                    ok=r is not None and abs(a - r) <= (Decimal('0.1') if k == 'occupazione' else Decimal('0.01')))
            else:
                s.e('Rapporto · ' + domanda, giusti[k], risposta.get(k))
    inizio = datetime.combine(giorno, datetime.min.time())
    fine = inizio + timedelta(days=1)
    entrati = Prenotazione.query.filter(Prenotazione.checkin_il >= inizio, Prenotazione.checkin_il < fine).all()
    usciti = Prenotazione.query.filter(Prenotazione.checkout_il >= inizio, Prenotazione.checkout_il < fine).all()
    chiuse = Prenotazione.query.filter(Prenotazione.cancellata_il >= inizio, Prenotazione.cancellata_il < fine).all()
    s.doc(f'Movimenti del {gg(giorno)}', ('Operazione', 'Ospite', 'Camera', 'Totale', 'Saldo'),
          [(op, p.ospite.nominativo, cc(p), eur(k['totale']), eur(k['saldo'])) for op, xs in (('Arrivo', entrati), ('Partenza', usciti)) for p in xs for k in (h.conto(p),)]
          + [(st(p.stato), p.ospite.nominativo, cc(p), eur(p.penale), '') for p in chiuse])
    per = {}
    for x in Pagamento.query.filter_by(data=giorno).all():
        per[x.metodo] = per.get(x.metodo, 0) + x.importo
    s.doc('Incassi del giorno', ('Metodo', 'Importo'), [(k.capitalize(), eur(v)) for k, v in sorted(per.items())] + [('Totale', eur(sum(per.values())))])
    s.f(f'Nel turno: {len(entrati)} arrivi, {len(usciti)} partenze, {len(chiuse)} fra cancellazioni e mancati arrivi.',
        f'A fine turno dormono in albergo gli ospiti di {Prenotazione.query.filter_by(stato="in_casa").count()} camere.')


# ---------------- Parte B ----------------

def _parte_b(s, codice, risposta):
    d = B.caso()
    dom = {'ro': _nome(PianoTariffario, d['ro']), 'bb': _nome(PianoTariffario, d['bb'])}
    tipo = _nome(TipoCamera, d['tipo'])
    x = lambda i: gg(B._giorno(d, i))  # noqa: E731
    base, evento, copia = B._stagione(B.BASE, d, 0, 7, 10), B._stagione(B.EVENTO, d, 2, 3, 20), B._stagione(B.COPIA, d, 10, 17, 10)

    def prezzo(stagione, piano):
        r = B.la.tariffa(stagione.id, d['tipo'], d[piano]) if stagione else None
        return r.prezzo if r else None

    def stagioni(*xs):
        s.doc('Stagioni', ('Stagione', 'Dal', 'Al', 'Priorità'), [(z.nome, gg(z.dal), gg(z.al), z.priorita) for z in xs if z])

    def notti(i, j, piano='ro', canale='diretto'):
        q = B._q(d, i, j, piano, canale)
        s.doc(f'Preventivo di prova {x(i)} – {x(j)}', ('Notte', 'Prezzo'), [(gg(z['data']), eur(z['prezzo'])) for z in q['notti']], f'Totale {eur(q["totale"])}')
        return q

    prove = []

    def regola(nome, atteso, q, parola=''):
        trovata = next((z for z in q['restrizioni'] if parola in z), '') if parola else '; '.join(q['restrizioni'])
        s.c(nome, atteso, trovata or 'vendibile', ok=bool(trovata) == bool(parola))
        prove.append((nome, 'rifiutata: ' + trovata if trovata else 'accettata'))

    if codice == 'B01':
        s.c('Periodo', f'{x(0)} – {x(7)}', f'{gg(base.dal)} – {gg(base.al)}' if base else '')
        s.c('Priorità', 10, base.priorita if base else '')
        stagioni(base)
        s.f('Il calendario ha un periodo con un nome. I prezzi non sono ancora cambiati: servono le tariffe.')
    elif codice == 'B02':
        q = notti(0, 1)
        s.e(f'Tariffa {dom["ro"]}', 120, prezzo(base, 'ro'))
        s.e('Preventivo di una notte', 120, q['totale'])
        s.f(f'Chi chiede {tipo} in quelle date trova 120 € a notte.')
    elif codice == 'B03':
        q, col = notti(0, 1, 'bb'), Decimal(str(d['colazione'])) * 2
        s.e(f'Tariffa {dom["bb"]}', 150, prezzo(base, 'bb'))
        s.e('Colazione per due persone', col, q['notti'][0]['colazione'])
        s.e('Preventivo di una notte', 150 + col, q['totale'])
        s.f('La colazione si somma da sola: nel listino va scritta solo la tariffa della camera.')
    elif codice == 'B04':
        q = notti(1, 5)
        s.e('Tariffa della stagione evento', 180, prezzo(evento, 'ro'))
        for z, a in zip(q['notti'], (120, 180, 180, 120)):
            s.e(f'Notte del {gg(z["data"])}', a, z['prezzo'])
        stagioni(base, evento)
        s.f('Nelle due notti dell’evento vince la stagione con priorità 20; nelle altre torna quella base.')
    elif codice == 'B05':
        k = CopiaTariffeAcademy.query.filter_by(origine_id=base.id, destinazione_id=copia.id).order_by(CopiaTariffeAcademy.id.desc()).first() if base and copia else None
        s.c('Copia confermata dall’anteprima', 'sì', 'sì' if k else '')
        s.e(f'{dom["ro"]} nella replica', 120, prezzo(copia, 'ro'))
        s.e(f'{dom["bb"]} nella replica', 150, prezzo(copia, 'bb'))
        stagioni(base, copia)
        s.f('I prezzi sono arrivati con la copia, non riscritti a mano: meno errori e una traccia di prima e dopo.')
    elif codice == 'B06':
        regola(f'Una notte dal {x(0)}', 'bloccata: minimo 2 notti', B._q(d, 0, 1), 'soggiorno minimo 2 notti')
        regola(f'Due notti dal {x(0)}', 'vendibile', B._q(d, 0, 2))
        regola(f'Arrivo il {x(1)}', 'bloccato: arrivi chiusi', B._q(d, 1, 2), 'arrivi chiusi')
        s.f(f'Chi arriva il {x(0)} deve fermarsi due notti. Il {x(1)} nessuno può arrivare, ma chi c’è già resta.')
    elif codice == 'B07':
        regola(f'Dal {x(2)} al {x(4)}', 'bloccato: partenze chiuse', B._q(d, 2, 4), 'partenze chiuse')
        regola(f'Dal {x(2)} al {x(5)}', 'vendibile', B._q(d, 2, 5))
        s.f(f'Il {x(4)} non si può partire, ma quella notte si vende: chi prolunga di un giorno prenota.')
    elif codice == 'B08':
        regola(f'{B.PORTALE}, notte {x(6)}', 'bloccato: stop sale', B._q(d, 6, 7, canale='ota'), 'stop sale sul canale')
        regola(f'Canale diretto, notte {x(6)}', 'vendibile', B._q(d, 6, 7))
        s.f('L’ultima camera si vende solo in casa: il portale non la vede più, la reception sì.')
    elif codice == 'B09':
        p = B._pren(d, B.RIF_OTA, 5, 'ota', 'Sara', 'Demo OTA')
        s.c('Prenotazioni con lo stesso riferimento', 1, Prenotazione.query.filter_by(rif_canale=B.RIF_OTA, stato='confermata').count())
        s.c('Canale', B.PORTALE, p.canale.nome if p else '')
        s.c('Arrivo', x(5), gg(p.arrivo) if p else '')
        s.e('Importo', 120, p.importo if p else None)
        s.pratica(p)
        s.f('La vendita del portale è entrata nel planner e ha tolto una camera alla disponibilità di tutti i canali.', 'Ripetere l’invio non crea un doppione.')
    elif codice == 'B10':
        s.e('Base: soggiorno lordo', 120, (B._pren(d, B.RIF_OTA, 5, 'ota', 'Sara', 'Demo OTA') or Prenotazione()).importo)
        s.e('Commissione calcolata dall’allievo', 18, risposta)
        s.doc('Calcolo', ('Voce', 'Importo'), [('Soggiorno', eur(120)), ('Commissione 15%', eur(-18)), ('Resta all’hotel', eur(102))])
        s.f('Di ogni 120 € venduti dal portale, 18 € sono un costo.', 'Questo valore torna nella C05, con il TD17.')
    elif codice == 'B11':
        from servizi_h4_h9 import disponibilita_diretta
        k = ContrattoAgenziaLab.query.filter_by(agenzia=B.AGENZIA, tipo_id=d['tipo']).first()
        s.c('Periodo', f'{x(20)} – {x(22)}', f'{gg(k.dal)} – {gg(k.al)}' if k else '')
        s.c('Camere riservate', 1, k.quota if k else '')
        s.c('Release, in giorni', 7, k.release if k else '')
        s.c('Commissione', '10%', f'{float(k.commissione_pct):g}%' if k else '')
        r = disponibilita_diretta(d['tipo'], B._giorno(d, 20), B._giorno(d, 22), oggi_lavoro())
        s.doc('Disponibilità', ('Notte', 'Camere libere', 'Riservate', 'Vendibili direttamente'), [(gg(str(z)), v['fisiche'], v['riservate'], v['vendibili']) for z, v in r.items()])
        s.f('Una camera per notte è promessa all’agenzia: c’è, ma la reception non può venderla.', 'Sette giorni prima, se l’agenzia non l’ha usata, torna libera.')
    elif codice == 'B12':
        p, o = B._pren(d, B.RIF_DIR, 6, 'diretto', 'Luca', 'Demo Diretto'), B._pren(d, B.RIF_OTA, 5, 'ota', 'Sara', 'Demo OTA')
        s.c('Canale della vendita', _nome(Canale, d['diretto']), p.canale.nome if p else '')
        s.e('Importo della vendita diretta', 120, p.importo if p else None)
        s.e('Differenza calcolata dall’allievo', 18, risposta)
        s.doc('Confronto fra i canali', ('Vendita', 'Prezzo', 'Commissione', 'Resta all’hotel'),
              [('Diretta', eur(p.importo) if p else '—', eur(0), eur(120)), ('Portale', eur(o.importo) if o else '—', eur(18), eur(102))])
        s.pratica(p)
        s.f('Stesso prezzo per l’ospite, 18 € in più per l’hotel.')
    if prove:
        s.doc(f'Regole di vendita · {tipo}', ('Richiesta di prenotazione', 'Risposta del programma'), prove)


# ---------------- Parte C ----------------

def _registro(s, codice, campi):
    r, q = C.registro(codice)
    if r:
        s.doc(f'Registro {r.numero} del {gg(r.giorno)}', ('Voce', 'Valore'), [(n, eur(q[k]) if t == 'e' else f'{float(q[k]):g}%'.replace('.', ',') if t else q[k]) for n, k, t in campi])
    return q or {}


def _parte_c(s, codice, risposta, uid):
    a, p, mov, b10, ota = C._stato(uid)
    if codice == 'C01':
        q = _registro(s, codice, (('POS', 'pos', ''), ('Registratore telematico', 'rt', ''), ('Metodo', 'metodo', ''), ('Corrispettivo', 'corrispettivo', 'e'), ('Quota elettronica', 'elettronico', 'e')))
        s.c('Collegamento POS e registratore', 'logico', q.get('collegamento'))
        s.c('Metodo di pagamento della A09', mov.metodo, q.get('metodo'))
        s.e('Corrispettivo', mov.importo, q.get('corrispettivo'))
        s.e('Quota pagata con carta', mov.importo if mov.metodo == 'carta' else 0, q.get('elettronico'))
        s.f('Il POS prova il pagamento, il registratore telematico certifica la vendita: sono due documenti.', 'Nessun nuovo incasso: è la stessa comanda della A09.')
    elif codice == 'C02':
        righe, mancano = C.campione(uid)
        case = {x.nome: ResidenzaLab.query.filter_by(alloggiato_id=x.id).first() for x in p.alloggiati}
        for nome, paese in (('Paolo', 'Italia'), ('Anna', 'Germania')):
            s.c(f'Residenza di {nome}', paese, case[nome].paese if case.get(nome) else '')
        s.c('Presenze calcolate dall’allievo', 2, (_num(risposta) or '') and f'{_num(risposta).normalize():f}')
        s.doc('Movimento del campione', ('Paese', 'Regione', 'Arrivi', 'Presenze'), [(z[0], z[1] or '—', z[2], z[3]) for z in righe])
        s.f('Una presenza è una persona per una notte: due ospiti per una notte fanno due presenze.', 'Alla statistica serve la residenza, non la cittadinanza.')
    elif codice in ('C03', 'C06'):
        doc, q, note, ok = C._documento_neri(p)
        if codice == 'C03':
            esito = EsitoFiscaleLab.query.filter_by(documento_id=doc.id).order_by(EsitoFiscaleLab.id.desc()).first() if doc else None
            s.c('Cliente', C.CLIENTE, (q.get('cliente_fiscale') or {}).get('nome'))
            s.e('Servizi fatturati', 240, q.get('servizi'))
            s.c('Esito simulato', 'Accettato', st(esito.stato) if esito else '')
            s.e('Nota di credito', 11, note[0].importo if len(note) == 1 else None)
            s.c('Motivo della nota', C.MOTIVO, note[0].motivo if note else '')
            s.doc('Documenti', ('Documento', 'Numero', 'Importo'), ([('Fattura', doc.numero, eur(q['totale']))] if doc else []) + [('Nota di credito', z.numero, eur(-z.importo)) for z in note])
            s.f('La fattura sbagliata resta dov’è: la corregge un secondo documento, la nota di credito.', 'La nota da sola non restituisce soldi al cliente.')
        else:
            tassa, totale, pagato = C._saldo_neri(p)
            s.e('Imposta calcolata dall’allievo', Decimal(a['tassa']) * 2, risposta)
            s.e('Totale del conto = totale della fattura', q.get('totale'), totale)
            s.e('Incassato = totale del conto', totale, pagato)
            s.doc('Quadratura', ('Voce', 'Importo'), [('Totale del conto', eur(totale)), ('Nota di credito', eur(-11)), ('Totale documentale', eur(totale - 11)),
                                                      ('Incassato', eur(pagato)), ('di cui imposta di soggiorno', eur(tassa))])
            s.f('La nota abbassa il totale dei documenti, non l’incasso e non l’imposta di soggiorno.')
    elif codice == 'C04':
        q = _registro(s, codice, (('Imponibile', 'imponibile', 'e'), ('Aliquota', 'aliquota', '%'), ('IVA', 'iva', 'e'), ('Totale fattura', 'totale', 'e'), ('Incassa l’albergo', 'pagamento_fornitore', 'e'), ('Versa l’ente allo Stato', 'iva_erario', 'e')))
        for n, k, v in (('IVA', 'iva', 50), ('Totale fattura', 'totale', 550), ('Pagamento all’albergo', 'pagamento_fornitore', 500), ('IVA versata dall’ente', 'iva_erario', 50)):
            s.e(n, v, q.get(k))
        s.f('L’ente paga all’albergo solo 500 €; i 50 € di IVA li versa direttamente allo Stato.')
    elif codice == 'C05':
        q = _registro(s, codice, (('Commissione del portale', 'imponibile', 'e'), ('Aliquota', 'aliquota', '%'), ('IVA integrata', 'iva', 'e'), ('Totale', 'totale', 'e'), ('Pagamento al portale', 'pagamento_fornitore', 'e')))
        for n, k, v in (('Base: la commissione della B10', 'imponibile', b10['commissione']), ('IVA al 22%', 'iva', '3.96'), ('Totale', 'totale', '21.96'), ('Pagamento al portale', 'pagamento_fornitore', b10['commissione'])):
            s.e(n, v, q.get(k))
        s.f('Il portale è estero e fattura senza IVA italiana: la aggiunge l’albergo con il TD17.', 'La base è la commissione di 18 €, non i 120 € della camera.')


# ---------------- Parte E ----------------

def _parte_e(s, codice, risposta):
    d = E.caso()
    p, sito, srv = E.prenotazione(d), E.oo.sito(), E.servizio()
    if codice == 'E01':
        s.c('Pagina di prenotazione', 'accesa', ('accesa' if sito.attivo else 'spenta') if sito else '')
        s.c('Presentazione', 'almeno 10 lettere', f'{len(sito.descrizione or "")} lettere' if sito else '', ok=bool(sito and len(sito.descrizione or '') >= 10))
        s.c('Istruzioni per la caparra', 'almeno 10 lettere', f'{len(sito.istruzioni_caparra or "")} lettere' if sito else '', ok=bool(sito and len(sito.istruzioni_caparra or '') >= 10))
        if sito:
            s.doc('Testi scritti dall’allievo', ('Campo', 'Testo'), [('Presentazione', sito.descrizione or '—'), ('Caparra', sito.istruzioni_caparra or '—')])
        s.f('L’ospite può prenotare da solo, senza portale e senza commissione.')
    elif codice == 'E02':
        x = srv or ServizioExtra.query.filter_by(nome=E.SERVIZIO).first()
        s.e('Prezzo', 12, x.prezzo if x else None)
        s.e('Costo', 2, x.costo if x else None)
        s.c('IVA', '22%', f'{x.iva_pct:g}%' if x else '')
        s.e('Margine calcolato dall’allievo', E.margine_servizio(), risposta)
        s.doc('Calcolo del margine', ('Voce', 'Importo'), [('Prezzo con IVA', eur(12)), ('Prezzo senza IVA (12 ÷ 1,22)', eur('9.84')), ('Costo', eur(-2)), ('Resta all’hotel', eur(E.margine_servizio()))])
        s.f('Di 12 € incassati, 2,16 € sono IVA: il margine si calcola sul resto.')
    elif codice == 'E03':
        t = E.co.tabella(oggi_lavoro(), 1)
        s.c('Hotel concorrenti caricati', 3, len(t['concorrenti']) if t['concorrenti'] else '')
        s.c('Indice letto dall’allievo', E.indice_stasera(), (_num(risposta) or '') and f'{_num(risposta).normalize():f}')
        if t['righe'] and t['concorrenti']:
            z = t['righe'][0]
            s.doc(f'Prezzi per la notte del {gg(z["data"])}', ('Hotel', 'Prezzo'), [('Il nostro', eur(z['nostro']))] + [(c.nome, eur(v.prezzo) if v else '—') for c, v in zip(t['concorrenti'], z['celle'])]
                  + [('Prezzo di mezzo dei concorrenti', eur(z['mediana']))], f'Nostro prezzo ÷ prezzo di mezzo × 100 = {z["indice"]}')
        s.f(f'Indice {E.indice_stasera()}: 100 è il prezzo del mercato. Sotto 100 l’hotel costa meno dei concorrenti, sopra costa di più.' if E.indice_stasera() is not None else '')
    elif codice in ('E04', 'E05'):
        q = ServizioRichiesto.query.filter_by(prenotazione_id=p.id, nome=E.SERVIZIO).first() if p else None
        if codice == 'E04':
            s.c('Ospite', 'Anna Online', f'{p.ospite.nome} {p.ospite.cognome}' if p else '', ok=bool(p))
            s.c('Ospiti e notti', '2 adulti, 1 notte', f'{p.adulti} adulti, {p.notti} notte' if p else '')
            s.c('Servizio chiesto', E.SERVIZIO, q.nome if q else '')
            s.f('La camera è bloccata, ma senza caparra tornerebbe libera.', 'La prenotazione è entrata nel planner senza che nessuno la scrivesse.')
        else:
            s.c('Stato', 'Confermata', st(p.stato) if p else '', ok=bool(p and p.stato in ('confermata', 'in_casa', 'partita')))
            s.e('Caparra incassata', p.caparra if p else None, sum(z.importo for z in p.pagamenti) if p else None)
            s.f('Arrivati i soldi, la camera passa da bloccata a confermata.', 'La caparra riduce il saldo da incassare alla partenza.')
        s.pratica(p)
        if codice == 'E05':
            s.folio(p)
    elif codice == 'E06':
        m1, m2 = E.conferma_giusta(p), E.messaggio(p, 'pre_arrivo')
        for n, m in (('Conferma, scritta dopo il pagamento', m1), ('Promemoria prima dell’arrivo', m2)):
            s.c(n, 'inviata per finta' if m is m1 else 'inviato per finta', ('inviata per finta' if m is m1 else 'inviato per finta') if m and m.stato == 'simulato' else '')
        s.doc('Messaggi', ('Oggetto', 'Testo'), [(m.oggetto, m.testo) for m in (m1, m2) if m])
        s.f('L’ospite ha per iscritto date, prezzo e condizioni, e il link per mandare i dati prima di arrivare.', 'È una simulazione: nessuna email è partita.')
    elif codice == 'E07':
        r = CheckinOnline.query.filter_by(prenotazione_id=p.id).first() if p else None
        righe = json.loads(r.dati) if r and r.stato == 'ricevuto' and r.dati else [dict(cognome=x.cognome, nome=x.nome, sesso=x.sesso, data_nascita=str(x.data_nascita)) for x in p.alloggiati] if r else []
        for v in E.PERSONE:
            z = next((y for y in righe if y['nome'].strip().capitalize() == v['nome']), None)
            s.c(f'{v["nome"]}: sesso e nascita', f'{v["sesso"]}, {gg(v["data_nascita"])}', f'{z["sesso"]}, {gg(z["data_nascita"])}' if z and z.get('data_nascita') else '')
        s.doc('Dati mandati dall’ospite', ('Ospite', 'Sesso', 'Nascita'), [(f'{z["nome"]} {z["cognome"]}', z['sesso'], gg(z['data_nascita'])) for z in righe])
        s.f('I dati sono arrivati prima degli ospiti: al banco si controllano, non si riscrivono.')
    elif codice == 'E08':
        q = ServizioRichiesto.query.filter_by(prenotazione_id=p.id, nome=E.SERVIZIO, in_conto=True).first() if p else None
        s.c('Alloggiati registrati', 2, len(p.alloggiati) if p else '')
        s.c('Parcheggio messo in conto', 'sì', 'sì' if q else '')
        s.c('Stato', 'In casa', st(p.stato) if p else '', ok=bool(p and p.stato in ('in_casa', 'partita')))
        s.folio(p)
        s.f(f'Anna e Karl sono nella camera {cc(p)}.', 'Il parcheggio chiesto online è diventato una riga del conto.')
    elif codice == 'E09':
        xs = [(z, SchedinaInviata.query.filter_by(alloggiato_id=z.id).first()) for z in (p.alloggiati if p else [])]
        for z, q in xs:
            s.c(f'Schedina di {z.nome}', 'acquisita', q.stato if q else '')
        s.doc('Invio al portale di prova', ('Ospite', 'Giorno', 'Esito'), [(f'{z.nome} {z.cognome}', gg(q.giorno), q.stato) for z, q in xs if q])
        s.f('Le schedine sono arrivate entro 24 ore dall’arrivo. Il portale è finto: nessun dato è uscito.')
    elif codice == 'E10':
        k = E.calendario(d)
        s.c('Collegamento creato', 'sì', 'sì' if k else '')
        s.c('Prenotazioni contate dall’allievo', E.arrivate(k), (_num(risposta) or '') and f'{_num(risposta).normalize():f}')
        if k:
            s.doc('Calendario', ('Portale', 'Tipologia', 'Ultimo esito'), [(k.canale.nome, k.tipo.nome, k.esito or '—')])
        s.f('Le date vendute dal portale sono occupate anche in albergo: la camera non si vende due volte.', 'Rileggere il calendario non crea doppioni.')
    elif codice == 'E11':
        o = Canale.query.filter_by(id=d['ota']).first()
        atteso = E._cent(Decimal(str(p.importo)) * Decimal(str(o.commissione_pct)) / 100) if p and o else None
        s.e('Commissione calcolata dall’allievo', atteso, risposta)
        if p and o:
            s.doc('Calcolo', ('Voce', 'Importo'), [('Soggiorno di Anna', eur(p.importo)), (f'Commissione {o.nome} {o.commissione_pct:g}%', eur(atteso)), ('Commissione pagata davvero', eur(0))])
            s.f(f'Vendendo dal proprio sito l’hotel ha tenuto {eur(atteso)} che sarebbero andati al portale.')


def scheda(uid, codice, risposta=''):
    """Confronto, documenti e spiegazione letti adesso dal PMS."""
    s = Scheda()
    if codice[0] == 'C':
        _parte_c(s, codice, risposta, uid)
    else:
        {'A': _parte_a, 'S': _settimana, 'B': _parte_b, 'E': _parte_e}[codice[0]](s, codice, risposta)
    return dict(controlli=s.controlli, documenti=s.documenti, frasi=s.frasi)


# ---------------- prima → dopo ----------------

def foto():
    """I numeri dell'albergo e lo stato delle pratiche del corso, in questo momento."""
    from sqlalchemy import or_
    somma = lambda c, **k: float(db.session.query(db.func.sum(c)).filter_by(**k).scalar() or 0)  # noqa: E731
    dentro = Prenotazione.query.filter_by(stato='in_casa').all()
    pratiche = Prenotazione.query.filter(or_(Prenotazione.rif_canale.like('ACADEMY%'), Prenotazione.rif_canale.like('SETT-%'), Prenotazione.rif_canale.like('ICAL-%'), Prenotazione.rif_canale == E.oo.RIF_SITO)).all()
    righe = {}
    for p in pratiche:
        k = h.conto(p)
        righe[str(p.id)] = dict(nome=f'{p.ospite.nominativo} · {p.codice}', v=[st(p.stato), cc(p), gg(p.arrivo), gg(p.partenza), eur(k['totale']), eur(k['pagato']), eur(k['saldo'])])
    return dict(albergo=[('Data di lavoro', gg(oggi_lavoro())), ('Camere occupate', str(len(dentro))),
                         ('Prenotazioni confermate in arrivo', str(Prenotazione.query.filter_by(stato='confermata').count())),
                         ('Camere da rifare', str(Camera.query.filter_by(attiva=True, stato='sporca').count())),
                         ('Da incassare dagli ospiti in casa', eur(sum(h.conto(p)['saldo'] for p in dentro))),
                         ('Incassi registrati sui conti', eur(somma(Pagamento.importo))),
                         ('Incassi al banco', eur(float(sum(m.importo if m.tipo == 'incasso' else -m.importo for m in MovimentoPosLab.query.all()))))],
                pratiche=righe, camere={c.numero: st(c.stato) for c in Camera.query.filter_by(attiva=True).all()})


CAMPI = ('Stato', 'Camera', 'Arrivo', 'Partenza', 'Totale del conto', 'Incassato', 'Saldo')


def confronta(prima, dopo):
    """Solo ciò che è cambiato, più il quadro dell'albergo."""
    if not prima:
        return None
    righe = []
    for k, x in dopo['pratiche'].items():
        y = prima['pratiche'].get(k)
        if not y:
            righe.append((x['nome'], 'Pratica', 'non c’era', f'{x["v"][0]} · totale {x["v"][4]}'))
        else:
            righe += [(x['nome'], c, a, b) for c, a, b in zip(CAMPI, y['v'], x['v']) if a != b]
    righe += [(f'Camera {n}', 'Pulizia', prima['camere'][n], v) for n, v in dopo['camere'].items() if prima['camere'].get(n, v) != v]
    vecchi = dict(map(tuple, prima['albergo']))
    return dict(cambiati=righe, albergo=[(n, vecchi.get(n, '—'), v) for n, v in dopo['albergo']])


def _riga_foto():
    return RelazioneAcademy.query.filter_by(codice=FOTO).first()


def fotografa():
    """Da chiamare quando si prepara un caso: diventa il «prima» della prossima operazione."""
    try:
        with db.session.begin_nested():
            r, testo = _riga_foto(), json.dumps(foto(), ensure_ascii=False)
            if r:
                r.dati = testo
            else:
                db.session.add(RelazioneAcademy(codice=FOTO, dati=testo))
    except Exception:
        current_app.logger.exception('Relazione Academy: fotografia non riuscita')


# ---------------- registrazione al superamento ----------------

def consegna(uid, codice):
    """Il testo della consegna, letto prima della verifica. None se non è l'operazione in corso."""
    try:
        if codice in S.CODICI:
            d = S.caso()
            if not d or codice in S.fatti(uid) or S.turno_corrente(d) != S.CODICI.index(codice) + 1:
                return None
            return [v['testo'] + (': ' + v['dettaglio'] if v['dettaglio'] else '') for v in S.consegne(S.CODICI.index(codice) + 1, d)]
        modulo = {'A': A, 'B': B, 'C': C, 'E': E}.get((codice or ' ')[0])
        r = modulo.guida(uid) if modulo else {}
        return list(r['passi']) if r.get('lezione') and r['lezione'].codice == codice and r.get('pronto') else None
    except Exception:
        current_app.logger.exception('Relazione Academy: consegna %s', codice)
        return None


def registra(uid, codice, passi, risposta=''):
    """Fotografa l'operazione appena superata, nella stessa transazione."""
    if passi is None or RelazioneAcademy.query.filter_by(utente_id=uid, codice=codice).first():
        return
    try:
        with db.session.begin_nested():
            r, dopo = _riga_foto(), foto()
            dati = dict(scheda(uid, codice, risposta), passi=passi, giorno=str(oggi_lavoro()), cambi=confronta(json.loads(r.dati) if r else None, dopo))
            db.session.add(RelazioneAcademy(utente_id=uid, codice=codice, dati=json.dumps(dati, ensure_ascii=False, default=str)))
            testo = json.dumps(dopo, ensure_ascii=False)
            if r:
                r.dati = testo
            else:
                db.session.add(RelazioneAcademy(codice=FOTO, dati=testo))
    except Exception:
        current_app.logger.exception('Relazione Academy: scheda %s non registrata', codice)


# ---------------- lettura ----------------

def _correnti(uid):
    """Le operazioni aperte in questo momento."""
    out = set()
    for m in (A, B, C, E):
        xs = m.progressi(uid) if m is A else m.fatti(uid)
        pronto = C.attivo() if m is C else bool(m.caso())
        x = next((l.codice for l in m.LEZIONI if l.codice not in xs), None)
        if x and pronto:
            out.add(x)
    n = S.turno_corrente()
    if n and S.CODICI[n - 1] not in S.fatti(uid):
        out.add(S.CODICI[n - 1])
    return out


def relazione(uid, docente=False, solo=''):
    """Una scheda per ogni operazione del corso. L'allievo non vede il confronto delle operazioni ancora aperte: svelerebbe la soluzione."""
    from academy_registro import ora_italiana
    fatti = {r.codice: r for r in ProgressoAcademy.query.filter_by(utente_id=uid).all()}
    salvate = {r.codice: json.loads(r.dati) for r in RelazioneAcademy.query.filter_by(utente_id=uid).all()}
    sbagli = {}
    for t in TentativoAcademy.query.filter_by(utente_id=uid, riuscito=False).order_by(TentativoAcademy.id).all():
        sbagli.setdefault(t.codice, []).append(dict(il=ora_italiana(t.il), messaggio=t.messaggio))
    aperte, schede, n = _correnti(uid), [], 0
    for _, fase, lezioni in PARTI:
        for l in lezioni:
            n += 1
            if solo and l.codice != solo:
                continue
            r, dati = fatti.get(l.codice), salvate.get(l.codice)
            sblocco = json.loads(r.evidenza).get('sblocco_docente') if r else None
            nota = ''
            if not dati and (r or (docente and l.codice in aperte)):
                try:
                    dati = scheda(uid, l.codice, _risposta_nota(l.codice, json.loads(r.evidenza)) if r else '')
                except Exception:
                    current_app.logger.exception('Relazione Academy: lettura %s', l.codice)
                    dati = {}
                if r:
                    nota = 'Scheda ricostruita dai dati di oggi: le operazioni successive possono averli cambiati.'
            if not r and not docente:
                dati = None
            finalita, atteso = TESTI[l.codice]
            stato = 'sbloccata' if sblocco else 'superata' if r else 'in corso' if l.codice in aperte else 'da fare'
            schede.append(dict(n=n, codice=l.codice, titolo=l.titolo, fase=fase, stato=stato, sblocco=sblocco, nota=nota, finalita=finalita, atteso=atteso,
                               esito={'sbloccata': f'Sbloccata dal docente. Motivo: {sblocco}', 'superata': 'Riscontro automatico nel gestionale', 'in corso': 'In corso, non ancora superata',
                                      'da fare': 'Non completata'}[stato],
                               quando=ora_italiana(r.completato_il) if r else None, giorno=r.giorno if r else None, sbagli=sbagli.get(l.codice, []), d=dati or {}))
    return schede


def _risposta_nota(codice, prove):
    """La risposta accettata, quando la prova salvata la contiene già."""
    if codice in S.CODICI:
        return prove
    chiave = {'A05': 'tassa', 'B10': 'commissione', 'B12': 'differenza', 'C02': 'presenze', 'C06': 'tassa', 'E02': 'margine', 'E03': 'indice', 'E10': 'prenotazioni', 'E11': 'commissione'}.get(codice)
    return prove.get(chiave, '') if chiave else ''


def sintesi(schede):
    fatte = [x for x in schede if x['quando']]
    return dict(totale=len(schede), fatte=len(fatte), prima=sum(not x['sbagli'] for x in fatte), sbagli=sum(len(x['sbagli']) for x in schede),
                sbloccate=sum(bool(x['sblocco']) for x in schede))
