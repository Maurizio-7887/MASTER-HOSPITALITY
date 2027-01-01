"""Fatture elettroniche dell'hotel: numerazione, controlli e file XML (FPR12) da caricare sul portale dell'intermediario.

Il programma non firma e non trasmette. Vale per il regime ordinario. I codici TD e Natura sono quelli in uso; dal 1° gennaio
2027 il riferimento dell'imposta di soggiorno (N1) è l'art. 29 del Testo Unico IVA, D.Lgs. 10/2026.
"""
import json
import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from xml.etree import ElementTree as ET

import hotel as h
from academy import esterno_consentito, oggi_lavoro
from models import DatiFattura, FatturaHotel, Spazio, db

CENT = Decimal('0.01')
NS = 'http://ivaservizi.agenziaentrate.gov.it/docs/xsd/fatture/v1.2'
RIF_N1 = 'Escluso art. 29 D.Lgs. 10/2026 (imposta di soggiorno)'
METODI_PA = {'contanti': 'MP01', 'bonifico': 'MP05', 'carta': 'MP08'}
STATI = {'emessa': 'Da caricare', 'inviata': 'Caricata, in attesa', 'accettata': 'Accettata', 'scartata': 'Scartata'}
PASSAGGI = {'emessa': ('inviata',), 'inviata': ('accettata', 'scartata'), 'accettata': (), 'scartata': ()}
SOGLIA_BOLLO = Decimal('77.47')


def attive():
    from spazi import spazio_corrente
    sp = db.session.get(Spazio, spazio_corrente())
    return bool(sp and sp.tipo == 'azienda' and esterno_consentito())


def _c(v):
    return Decimal(str(v)).quantize(CENT, rounding=ROUND_HALF_UP)


# ---------------- controlli ----------------

def piva_ok(v):
    if not re.fullmatch(r'\d{11}', v or '') or v == '0' * 11:
        return False
    s = 0
    for i, ch in enumerate(v[:10]):
        n = int(ch) * (2 if i % 2 else 1)
        s += n - 9 if n > 9 else n
    return (10 - s % 10) % 10 == int(v[10])


_DISPARI = dict(zip('0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ', (1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 2, 4, 18,
                                                          20, 11, 3, 6, 8, 12, 14, 16, 10, 22, 25, 24, 23)))


def cf_ok(v):
    if re.fullmatch(r'\d{11}', v or ''):
        return piva_ok(v)
    if not re.fullmatch(r'[A-Z]{6}[0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]', v or ''):
        return False
    s = sum(_DISPARI[c] if i % 2 == 0 else int(c) if c.isdigit() else ord(c) - 65 for i, c in enumerate(v[:15]))
    return chr(65 + s % 26) == v[15]


def _t(f, k, n):
    """Testo ammesso nel file: caratteri latini, niente caratteri di controllo."""
    v = ' '.join((f.get(k) or '').split())[:n]
    return v.encode('latin-1', 'ignore').decode('latin-1')


def salva_dati(f):
    d = DatiFattura.query.first() or DatiFattura()
    d.denominazione, d.indirizzo, d.comune = _t(f, 'denominazione', 80), _t(f, 'indirizzo', 60), _t(f, 'comune', 60)
    d.partita_iva, d.codice_fiscale = _t(f, 'partita_iva', 20).replace(' ', ''), _t(f, 'codice_fiscale', 16).upper()
    d.cap, d.provincia, d.sezionale = _t(f, 'cap', 5), _t(f, 'provincia', 2).upper(), _t(f, 'sezionale', 6).upper()
    primo = int(f.get('primo_numero') or 1)
    if not (d.denominazione and d.indirizzo and d.comune):
        raise h.Errore('Completa denominazione, indirizzo e comune')
    if not piva_ok(d.partita_iva):
        raise h.Errore('Partita IVA non valida')
    if d.codice_fiscale and not cf_ok(d.codice_fiscale):
        raise h.Errore('Codice fiscale non valido')
    if not re.fullmatch(r'\d{5}', d.cap) or not re.fullmatch(r'[A-Z]{2}', d.provincia):
        raise h.Errore('CAP di 5 cifre e provincia di 2 lettere')
    if not re.fullmatch(r'[A-Z0-9]{0,6}', d.sezionale) or not 1 <= primo <= 999999:
        raise h.Errore('Serie di lettere o cifre e primo numero maggiore di zero')
    d.primo_numero = primo
    db.session.add(d)
    return d


def leggi_cliente(f):
    """Azienda o privato, italiano o estero. Ritorna i dati pronti per il file."""
    tipo, naz = f.get('tipo'), (f.get('nazione') or 'IT').strip().upper()
    if tipo not in ('azienda', 'privato') or not re.fullmatch(r'[A-Z]{2}', naz):
        raise h.Errore('Scegli il tipo di cliente e la sigla della nazione (due lettere)')
    c = {'tipo': tipo, 'nazione': naz, 'denominazione': _t(f, 'denominazione', 80), 'nome': _t(f, 'nome', 60), 'cognome': _t(f, 'cognome', 60),
         'partita_iva': re.sub(r'[\s.]', '', f.get('partita_iva') or '').upper()[:28], 'codice_fiscale': re.sub(r'\s', '', f.get('codice_fiscale') or '').upper()[:16],
         'indirizzo': _t(f, 'indirizzo', 60), 'cap': _t(f, 'cap', 5), 'comune': _t(f, 'comune', 60), 'provincia': _t(f, 'provincia', 2).upper(),
         'sdi': (f.get('sdi') or '').strip().upper(), 'pec': _t(f, 'pec', 256)}
    if tipo == 'azienda' and not c['denominazione'] or tipo == 'privato' and not (c['nome'] and c['cognome']):
        raise h.Errore('Scrivi la ragione sociale oppure nome e cognome')
    if not c['indirizzo'] or not c['comune']:
        raise h.Errore('Indirizzo e comune del cliente sono obbligatori')
    if naz == 'IT':
        if not re.fullmatch(r'\d{5}', c['cap']) or not re.fullmatch(r'[A-Z]{2}', c['provincia']):
            raise h.Errore('Cliente italiano: CAP di 5 cifre e provincia di 2 lettere')
        if tipo == 'azienda' and not piva_ok(c['partita_iva']):
            raise h.Errore('Partita IVA del cliente non valida')
        if tipo == 'privato':
            c['partita_iva'] = ''
            if not cf_ok(c['codice_fiscale']) or len(c['codice_fiscale']) != 16:
                raise h.Errore('Codice fiscale del cliente non valido')
        elif c['codice_fiscale'] and not cf_ok(c['codice_fiscale']):
            raise h.Errore('Codice fiscale del cliente non valido')
        c['sdi'] = c['sdi'] or '0000000'
        if not re.fullmatch(r'[A-Z0-9]{7}', c['sdi']):
            raise h.Errore('Il codice destinatario ha 7 caratteri (oppure lascialo vuoto)')
        if c['pec'] and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', c['pec']):
            raise h.Errore('PEC non valida')
    else:
        # Cliente estero: codice destinatario XXXXXXX, CAP e provincia non si usano.
        if c['partita_iva'].startswith(naz):
            c['partita_iva'] = c['partita_iva'][2:]
        if not re.fullmatch(r'[A-Z0-9]{2,28}', c['partita_iva']):
            raise h.Errore('Cliente estero: scrivi la partita IVA o, per un privato, il numero di un documento')
        c.update(sdi='XXXXXXX', cap='00000', provincia='', codice_fiscale='', pec='')
    return c


# ---------------- calcolo ----------------

def calcola(p):
    """Righe al netto dell'IVA e riepilogo per aliquota. Il totale è identico al conto che l'ospite ha visto."""
    conto = h.conto(p)
    per_aliquota = defaultdict(list)
    for r in conto['righe']:
        per_aliquota[_c(r['iva'] or 0)].append({'descrizione': r['descrizione'], 'quantita': Decimal(str(r['quantita'])), 'lordo': _c(r['totale'])})
    righe, riepilogo = [], []
    for ali, rr in sorted(per_aliquota.items()):
        if ali == 0:
            raise h.Errore('C’è un addebito con IVA 0%: serve un codice natura diverso dall’imposta di soggiorno. Falla preparare al commercialista.')
        lordo = sum(r['lordo'] for r in rr)
        imponibile = (lordo / (1 + ali / 100)).quantize(CENT, rounding=ROUND_HALF_UP)
        for r in rr:
            r.update(aliquota=ali, natura='', netto=(r['lordo'] / (1 + ali / 100)).quantize(CENT, rounding=ROUND_HALF_UP))
        # I centesimi di arrotondamento vanno sulla riga più grande: le righe sommano esattamente all'imponibile.
        max(rr, key=lambda r: abs(r['lordo']))['netto'] += imponibile - sum(r['netto'] for r in rr)
        righe += rr
        riepilogo.append({'aliquota': ali, 'natura': '', 'imponibile': imponibile, 'imposta': lordo - imponibile})
    tassa = _c(conto['tassa']['totale'])
    if tassa:
        righe.append({'descrizione': 'Imposta di soggiorno', 'quantita': Decimal(1), 'lordo': tassa, 'netto': tassa, 'aliquota': Decimal('0.00'), 'natura': 'N1'})
        riepilogo.append({'aliquota': Decimal('0.00'), 'natura': 'N1', 'imponibile': tassa, 'imposta': Decimal('0.00')})
    if not righe or any(r['quantita'] <= 0 for r in righe):
        raise h.Errore('Il conto è vuoto o ha quantità non valide')
    totale = sum(r['lordo'] for r in righe)
    if totale <= 0:
        raise h.Errore('Il totale della fattura deve essere maggiore di zero')
    return {'righe': righe, 'riepilogo': riepilogo, 'totale': totale, 'bollo_consigliato': tassa > SOGLIA_BOLLO}


def in_vigore(prenotazione_id):
    """La fattura che congela il conto: emessa, non scartata e non stornata."""
    for f in FatturaHotel.query.filter_by(prenotazione_id=prenotazione_id, tipo='TD01').order_by(FatturaHotel.id.desc()).all():
        nota = FatturaHotel.query.filter_by(storna_id=f.id).first()
        if f.stato != 'scartata' and (nota is None or nota.stato == 'scartata'):
            return f
    return None


def _prossimo(colonna, minimo=1, **filtro):
    ultimo = db.session.query(db.func.max(colonna)).select_from(FatturaHotel).filter_by(**filtro).filter(FatturaHotel.spazio_id == _sid()).scalar()
    return max(minimo, (ultimo or 0) + 1)


def _sid():
    from spazi import spazio_corrente
    return spazio_corrente()


def _serializza(c):
    return {'righe': [{k: str(v) if isinstance(v, Decimal) else v for k, v in r.items()} for r in c['righe']],
            'riepilogo': [{k: str(v) if isinstance(v, Decimal) else v for k, v in r.items()} for r in c['riepilogo']], 'totale': str(c['totale'])}


def _emittente():
    d = DatiFattura.query.first()
    if not d or not piva_ok(d.partita_iva):
        raise h.Errore('Prima completa i dati fiscali dell’hotel')
    return {k: getattr(d, k) for k in ('denominazione', 'partita_iva', 'codice_fiscale', 'indirizzo', 'cap', 'comune', 'provincia')}, d


def _pagamenti(p):
    """Modalità solo se tutti gli incassi hanno un codice certo e coprono il conto."""
    per = defaultdict(Decimal)
    for x in p.pagamenti:
        if x.metodo not in METODI_PA:
            return []
        per[METODI_PA[x.metodo]] += _c(x.importo)
    return [{'modo': k, 'importo': str(v)} for k, v in sorted(per.items())] if per and all(v > 0 for v in per.values()) and abs(h.conto(p)['saldo']) < .005 else []


def emetti(p, cliente, bollo=False):
    """Emette, oppure rifà una fattura scartata mantenendo numero e data."""
    if not attive():
        raise h.Errore('Le fatture vere si fanno solo negli spazi azienda')
    h.blocca_spazio()
    db.session.refresh(p)
    if p.stato != 'partita':
        raise h.Errore('La fattura si emette dopo il check-out')
    if in_vigore(p.id):
        raise h.Errore('Per questo soggiorno c’è già una fattura')
    mitt, d = _emittente()
    c = calcola(p)
    oggi = oggi_lavoro()
    dati = {**_serializza(c), 'mittente': mitt, 'cliente': cliente, 'bollo': bool(bollo), 'pagamenti': _pagamenti(p), 'codice': p.codice,
            'causale': f'Soggiorno {p.codice} dal {p.arrivo:%d/%m/%Y} al {p.partenza:%d/%m/%Y}'}
    f = FatturaHotel.query.filter_by(prenotazione_id=p.id, tipo='TD01', stato='scartata').order_by(FatturaHotel.id.desc()).first()
    if f is None:
        f = FatturaHotel(prenotazione_id=p.id, tipo='TD01', anno=oggi.year, sezionale=d.sezionale, data=oggi,
                         numero=_prossimo(FatturaHotel.numero, d.primo_numero, sezionale=d.sezionale, anno=oggi.year))
    f.progressivo = _prossimo(FatturaHotel.progressivo)
    f.stato, f.totale = 'emessa', float(c['totale'])
    f.cliente = (cliente['denominazione'] or f"{cliente['cognome']} {cliente['nome']}")[:160]
    f.dati = json.dumps(dati, ensure_ascii=False)
    f.xml = xml(f, dati)
    db.session.add(f)
    db.session.flush()
    return f


def nota_credito(f):
    """Storno totale: il conto torna modificabile e si può rifare la fattura."""
    h.blocca_spazio()
    db.session.refresh(f)
    if f.tipo != 'TD01' or f.stato != 'accettata':
        raise h.Errore('Si storna solo una fattura accettata. Se è stata scartata, rifalla.')
    vecchia = FatturaHotel.query.filter_by(storna_id=f.id).first()
    if vecchia and vecchia.stato != 'scartata':
        raise h.Errore('Nota di credito già emessa')
    dati = json.loads(f.dati)
    dati.update(causale=f'Storno totale della fattura {f.sigla} del {f.data:%d/%m/%Y}', pagamenti=[], collegata={'numero': f.sigla, 'data': f.data.isoformat()})
    oggi = oggi_lavoro()
    n = vecchia or FatturaHotel(prenotazione_id=f.prenotazione_id, tipo='TD04', anno=oggi.year, sezionale=f.sezionale, data=oggi, storna_id=f.id,
                                numero=_prossimo(FatturaHotel.numero, _emittente()[1].primo_numero, sezionale=f.sezionale, anno=oggi.year))
    n.progressivo, n.stato = _prossimo(FatturaHotel.progressivo), 'emessa'
    n.totale, n.cliente, n.dati = f.totale, f.cliente, json.dumps(dati, ensure_ascii=False)
    n.xml = xml(n, dati)
    db.session.add(n)
    db.session.flush()
    return n


def cambia_stato(f, stato):
    h.blocca_spazio()
    db.session.refresh(f)
    if stato not in PASSAGGI[f.stato]:
        raise h.Errore('Passaggio non previsto: ricarica la pagina')
    f.stato = stato


# ---------------- file ----------------

def nome_file(f):
    """IT + partita IVA + progressivo in base 36, al massimo 5 caratteri."""
    n, s = f.progressivo, ''
    while n:
        n, r = divmod(n, 36)
        s = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'[r] + s
    return f"IT{json.loads(f.dati)['mittente']['partita_iva']}_H{s.zfill(4)}.xml"


def xml(f, d):
    ET.register_namespace('p', NS)
    radice = ET.Element(f'{{{NS}}}FatturaElettronica', {'versione': 'FPR12'})

    def e(padre, nome, testo=None):
        x = ET.SubElement(padre, nome)
        if testo is not None:
            x.text = str(testo)
        return x

    def se(padre, nome, testo):
        if testo:
            e(padre, nome, testo)

    def fiscale(padre, paese, codice):
        x = e(padre, 'IdFiscaleIVA')
        e(x, 'IdPaese', paese)
        e(x, 'IdCodice', codice)

    def sede(padre, a, nazione):
        x = e(padre, 'Sede')
        e(x, 'Indirizzo', a['indirizzo'])
        e(x, 'CAP', a['cap'])
        e(x, 'Comune', a['comune'])
        se(x, 'Provincia', a['provincia'])
        e(x, 'Nazione', nazione)

    m, c = d['mittente'], d['cliente']
    testa = e(radice, 'FatturaElettronicaHeader')
    t = e(testa, 'DatiTrasmissione')
    i = e(t, 'IdTrasmittente')
    e(i, 'IdPaese', 'IT')
    e(i, 'IdCodice', m['partita_iva'])
    e(t, 'ProgressivoInvio', f'H{f.progressivo:05d}')
    e(t, 'FormatoTrasmissione', 'FPR12')
    e(t, 'CodiceDestinatario', c['sdi'])
    if c['sdi'] == '0000000':
        se(t, 'PECDestinatario', c['pec'])
    a = e(e(testa, 'CedentePrestatore'), 'DatiAnagrafici')
    fiscale(a, 'IT', m['partita_iva'])
    se(a, 'CodiceFiscale', m['codice_fiscale'])
    e(e(a, 'Anagrafica'), 'Denominazione', m['denominazione'])
    e(a, 'RegimeFiscale', 'RF01')
    sede(testa.find('CedentePrestatore'), m, 'IT')
    cc = e(testa, 'CessionarioCommittente')
    a = e(cc, 'DatiAnagrafici')
    if c['partita_iva']:
        fiscale(a, c['nazione'], c['partita_iva'])
    se(a, 'CodiceFiscale', c['codice_fiscale'])
    g = e(a, 'Anagrafica')
    if c['tipo'] == 'azienda':
        e(g, 'Denominazione', c['denominazione'])
    else:
        e(g, 'Nome', c['nome'])
        e(g, 'Cognome', c['cognome'])
    sede(cc, c, c['nazione'])
    corpo = e(radice, 'FatturaElettronicaBody')
    gen = e(corpo, 'DatiGenerali')
    doc = e(gen, 'DatiGeneraliDocumento')
    e(doc, 'TipoDocumento', f.tipo)
    e(doc, 'Divisa', 'EUR')
    e(doc, 'Data', f.data.isoformat())
    e(doc, 'Numero', f.sigla)
    if d['bollo']:
        b = e(doc, 'DatiBollo')
        e(b, 'BolloVirtuale', 'SI')
        e(b, 'ImportoBollo', '2.00')
    e(doc, 'ImportoTotaleDocumento', d['totale'])
    e(doc, 'Causale', d['causale'])
    if d.get('collegata'):
        x = e(gen, 'DatiFattureCollegate')
        e(x, 'IdDocumento', d['collegata']['numero'])
        e(x, 'Data', d['collegata']['data'])
    beni = e(corpo, 'DatiBeniServizi')
    for n, r in enumerate(d['righe'], 1):
        x = e(beni, 'DettaglioLinee')
        q, netto = Decimal(r['quantita']), Decimal(r['netto'])
        e(x, 'NumeroLinea', n)
        e(x, 'Descrizione', _t(r, 'descrizione', 1000) or 'Servizio')
        e(x, 'Quantita', f'{q:.2f}' if q == q.quantize(CENT) else f'{q:.8f}')
        e(x, 'PrezzoUnitario', f'{netto / q:.8f}')
        e(x, 'PrezzoTotale', f'{netto:.2f}')
        e(x, 'AliquotaIVA', r['aliquota'])
        se(x, 'Natura', r['natura'])
    for r in d['riepilogo']:
        x = e(beni, 'DatiRiepilogo')
        e(x, 'AliquotaIVA', r['aliquota'])
        se(x, 'Natura', r['natura'])
        e(x, 'ImponibileImporto', r['imponibile'])
        e(x, 'Imposta', r['imposta'])
        if r['natura']:
            e(x, 'RiferimentoNormativo', RIF_N1)
        else:
            e(x, 'EsigibilitaIVA', 'I')
    if d['pagamenti']:
        x = e(corpo, 'DatiPagamento')
        e(x, 'CondizioniPagamento', 'TP02')
        for r in d['pagamenti']:
            y = e(x, 'DettaglioPagamento')
            e(y, 'ModalitaPagamento', r['modo'])
            e(y, 'ImportoPagamento', r['importo'])
    return ET.tostring(radice, encoding='utf-8', xml_declaration=True).decode('utf-8')
