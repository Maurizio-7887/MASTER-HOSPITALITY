"""Laboratorio istituzionale e fiscale: nessun canale esterno, solo dati di esercizio."""
from academy import oggi_lavoro
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import re
import unicodedata

import hotel as h
from models import Prenotazione, ResidenzaLab, DocumentoLab, RettificaDocumentoLab


# Estratto delle tabelle Alloggiati Web (Stati, Comuni, Documenti): bastano per i casi del corso.
# Stati: 100000 + codice ISTAT dello Stato. Le tabelle complete si scaricano dal portale, senza credenziali.
CODICI_LAB_STATI = {'Italia': '100000100', 'Germania': '100000216', 'Stati Uniti': '100000536', 'Francia': '100000215',
    'Regno Unito': '100000219', 'Spagna': '100000239', 'Giappone': '100000326', 'Austria': '100000203',
    'Belgio': '100000206', 'Paesi Bassi': '100000232', 'Polonia': '100000233', 'Svizzera': '100000241',
    'Cina': '100000314', 'Canada': '100000509', 'Brasile': '100000605', 'Australia': '100000701'}
CODICI_LAB_COMUNI = {'Firenze': ('409048017', 'FI'), 'Roma': ('412058091', 'RM')}
CODICI_LAB_DOCUMENTI = {'Carta di identità': 'IDENT', 'Carta di identità elettronica': 'IDELE', 'Passaporto ordinario': 'PASOR'}
# Codici inventati delle versioni precedenti: le schedine già salvate restano valide e si leggono con il codice vero.
CODICI_PRECEDENTI = {'990000001': '100000216', '990000002': '100000536', '990000003': '100000215',
    '990000004': '100000219', '990000005': '100000239', '990000006': '100000326', '100048017': '409048017', 'PASSL': 'PASOR'}


def codice_attuale(v):
    return CODICI_PRECEDENTI.get(v, v)


def compila_codici_demo(a, paese):
    stato=CODICI_LAB_STATI.get(paese)
    if not stato:
        return
    a.stato_nascita=a.cittadinanza=stato
    a.luogo_nascita, a.provincia_nascita = CODICI_LAB_COMUNI['Firenze'] if paese=='Italia' else ('','')
    if a.tipo in ('16','17','18'):
        a.tipo_documento='IDENT' if paese=='Italia' else 'PASOR'
        a.luogo_rilascio=CODICI_LAB_COMUNI['Firenze'][0] if paese=='Italia' else stato


def _ascii(s):
    return unicodedata.normalize("NFKD", (s or "").upper()).encode("ascii", "ignore").decode()


def schedine(pren, giorno):
    """Tracciato 168 caratteri (DM 2021 Tabella 1), codici controllati sul repertorio del laboratorio."""
    from flask import g, has_request_context
    lab = has_request_context() and g.get('spazio') and g.spazio.tipo in ('formazione','demo')
    righe, errori = [], []
    def pad(s, n):
        return _ascii(s)[:n].ljust(n)
    for p in pren:
        before = len(errori)
        if len(p.alloggiati) != p.persone:
            errori.append((p.id, p.codice, "Numero schedine diverso dagli ospiti."))
        tipo_capo = None
        for a in p.alloggiati:
            e=[]
            luogo_nascita, stato_nascita, cittadinanza, tipo_documento, luogo_rilascio = (codice_attuale(v) for v in (
                a.luogo_nascita, a.stato_nascita, a.cittadinanza, a.tipo_documento, a.luogo_rilascio))
            if a.tipo not in ('16','17','18','19','20'):
                e.append('tipo alloggiato')
            elif a.tipo in ('16','17','18'):
                tipo_capo = a.tipo
            elif (a.tipo, tipo_capo) not in (('19','17'), ('20','18')):
                e.append('familiare/gruppo senza capofamiglia o capogruppo')
            if not (a.cognome and a.nome and len(_ascii(a.cognome)) <= 50 and len(_ascii(a.nome)) <= 30):
                e.append('nome/cognome')
            if a.sesso not in ('M','F') or not a.data_nascita or a.data_nascita > giorno:
                e.append('sesso/data nascita')
            if not re.fullmatch(r'\d{9}',stato_nascita or '') or not re.fullmatch(r'\d{9}',cittadinanza or ''):
                e.append('codici Stato nascita/cittadinanza a 9 cifre')
            if lab and any(v not in CODICI_LAB_STATI.values() for v in (stato_nascita,cittadinanza)):
                e.append('Stato fuori dal repertorio LAB')
            if lab and stato_nascita == '100000100' and (luogo_nascita,a.provincia_nascita) not in CODICI_LAB_COMUNI.values():
                e.append('Comune fuori dal repertorio LAB')
            if lab and a.tipo in ('16','17','18') and (tipo_documento not in CODICI_LAB_DOCUMENTI.values() or luogo_rilascio not in set(CODICI_LAB_STATI.values()) | {c[0] for c in CODICI_LAB_COMUNI.values()}):
                e.append('Documento/rilascio fuori dal repertorio LAB')
            # Stato Italia 100000100: comune e provincia obbligatori.
            if stato_nascita == '100000100' and (not re.fullmatch(r'\d{9}',luogo_nascita or '') or not re.fullmatch(r'[A-Za-z]{2}',a.provincia_nascita or '')):
                e.append('comune italiano (9 cifre) e provincia')
            if a.tipo in ('16','17','18'):
                if not re.fullmatch(r'[A-Z0-9]{5}',_ascii(tipo_documento)) or not a.numero_documento or len(_ascii(a.numero_documento)) > 20 or not re.fullmatch(r'\d{9}',luogo_rilascio or ''):
                    e.append('codice documento (5), numero e codice rilascio (9)')
            if any(not c.isprintable() for c in ''.join(str(v or '') for v in (a.cognome,a.nome,a.numero_documento))):
                e.append('caratteri di controllo')
            if e:
                errori.append((p.id,p.codice,', '.join(e)))
            n = min(max((p.partenza-giorno).days,1),30)
            r=pad(a.tipo,2)+giorno.strftime('%d/%m/%Y')+str(n).zfill(2)+pad(a.cognome,50)+pad(a.nome,30)
            r+=('1' if a.sesso=='M' else '2' if a.sesso=='F' else ' ')+(a.data_nascita.strftime('%d/%m/%Y') if a.data_nascita else ' '*10)
            r+=pad(luogo_nascita,9)+pad(a.provincia_nascita,2)+pad(stato_nascita,9)+pad(cittadinanza,9)
            r+=pad(tipo_documento,5)+pad(a.numero_documento,20)+pad(luogo_rilascio,9) if a.tipo in ('16','17','18') else ' '*34
            righe.append(r)
        if not p.alloggiati and before==len(errori):
            errori.append((p.id,p.codice,'Nessuna schedina'))
    return righe,errori


def documenti_di(prenotazione_id):
    """[(documento, annullo o None)] dal primo all'ultimo emesso: la catena documentale completa."""
    return [(d, RettificaDocumentoLab.query.filter_by(documento_id=d.id).first())
            for d in DocumentoLab.query.filter_by(prenotazione_id=prenotazione_id).order_by(DocumentoLab.id).all()]


def documento_valido(prenotazione_id):
    """L'unico documento in vigore, cioè emesso e non annullato; None se il conto è libero."""
    return next((d for d, annullo in reversed(documenti_di(prenotazione_id)) if annullo is None), None)


def statistiche(da, a, oggi=None, solo_schedine=False, prenotazioni_ids=None):
    """ISTAT laboratorio: arrivi effettivi e pernottamenti trascorsi, per residenza, non cittadinanza."""
    oggi = oggi or oggi_lavoro()
    out = defaultdict(lambda: [0,0])
    incompleti = []
    pren = Prenotazione.query.filter(Prenotazione.stato.in_(('in_casa','partita')),
                                     Prenotazione.checkin_il.is_not(None), Prenotazione.partenza > da,
                                     Prenotazione.arrivo < a)
    if prenotazioni_ids is not None:
        pren=pren.filter(Prenotazione.id.in_(tuple(prenotazioni_ids)))
    for p in pren.all():
        if solo_schedine and len(p.alloggiati) < p.persone:
            continue
        arr = p.checkin_il.date()
        fine = min(p.partenza, p.checkout_il.date() if p.checkout_il else oggi, a)
        notti = max(0,(fine-max(arr,da)).days)
        arrivi = int(da <= arr < a and arr <= oggi)
        if not arrivi and not notti:
            continue
        n=0
        for x in p.alloggiati:
            rs = ResidenzaLab.query.filter_by(alloggiato_id=x.id).first()
            chiave=(rs.paese,rs.regione or '') if rs else ('NON RILEVATA','')
            n+=int(rs is not None)
            v=out[chiave]; v[0]+=arrivi; v[1]+=notti
        mancanti=max(0,p.persone-len(p.alloggiati))
        if mancanti:
            v=out[('NON RILEVATA','')]; v[0]+=arrivi*mancanti; v[1]+=notti*mancanti
        if n < p.persone:
            incompleti.append(p)
    return sorted((paese,regione,v[0],v[1]) for (paese,regione),v in out.items()), incompleti


def riepilogo_fiscale(p):
    """Snapshot didattico, IVA per aliquota arrotondata per gruppo, tassa separata, saldo riconciliato."""
    c = h.conto(p)
    gruppi = defaultdict(Decimal)
    for r in c['righe']:
        gruppi[str(r['iva'] or 0)] += Decimal(str(r['totale']))
    dett=[]
    cent=Decimal('.01')
    for ali, lordo in sorted(gruppi.items(),key=lambda x:Decimal(x[0])):
        imp=(lordo/(1+Decimal(ali)/100)).quantize(cent,rounding=ROUND_HALF_UP)
        dett.append(dict(aliquota=float(ali),imponibile=float(imp),iva=float(lordo-imp),lordo=float(lordo)))
    return dict(codice=p.codice, ospite=p.ospite.nominativo, arrivo=p.arrivo.isoformat(), partenza=p.partenza.isoformat(),
                struttura=h.par('nome_struttura'), righe=c['righe'], iva=dett, servizi=c['servizi'], tassa=c['tassa'],
                totale=c['totale'], pagato=c['pagato'], saldo=c['saldo'])


def imposta_annua(anno):
    """Per cassa didattica al check-out; usare snapshot emessi, altrimenti stima dichiarata."""
    from datetime import datetime
    out = [dict(trimestre=i+1, pernottamenti=0, tassati=0, esenti=0, importo=0., stimati=0) for i in range(4)]
    pren = Prenotazione.query.filter(Prenotazione.stato=='partita',
            Prenotazione.checkout_il >= datetime(anno,1,1), Prenotazione.checkout_il < datetime(anno+1,1,1)).all()
    import json
    for p in pren:
        r=out[(p.checkout_il.month-1)//3]
        doc=documento_valido(p.id)
        t=json.loads(doc.snapshot)['tassa'] if doc else h.tassa(p)
        r['pernottamenti']+=p.persone*p.notti
        r['tassati']+=t['persone']*t['notti']
        r['esenti']+=max(0,p.persone-t['persone'])
        r['importo']+=t['totale']
        r['stimati']+=int(not doc)
    for r in out: r['importo']=round(r['importo'],2)
    return out
