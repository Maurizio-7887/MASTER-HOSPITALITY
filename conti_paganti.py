"""Servizio H3 per extra; il chiamante gestisce autorizzazione, commit e rollback."""
from decimal import Decimal, ROUND_HALF_UP
from models import db, Prenotazione, Addebito, ContoPaganteLab, QuotaAddebitoLab, StornoAddebitoLab
from spazi import spazio_corrente
from hotel import blocca_spazio
from adempimenti_lab import documento_valido
from ripartizione import ripartisci, dividi_importi


def _trova(modello, ident):
    obj = modello.query.filter_by(id=ident, spazio_id=spazio_corrente()).first()
    if obj is None:
        raise ValueError('Elemento non disponibile nello spazio corrente.')
    return obj


def crea_conto(prenotazione_id, intestatario):
    blocca_spazio()
    p = _trova(Prenotazione, prenotazione_id)
    if documento_valido(p.id):
        raise ValueError('Documento originale già emesso.')
    if ContoPaganteLab.query.filter_by(prenotazione_id=p.id).filter(ContoPaganteLab.chiuso_il.isnot(None)).first():
        raise ValueError('Ripartizione già chiusa.')
    nome = (intestatario or '').strip()
    if not nome or len(nome) > 120:
        raise ValueError('Intestatario non valido.')
    conto = ContoPaganteLab.query.filter_by(prenotazione_id=p.id, intestatario=nome).first()
    if conto is None:
        conto = ContoPaganteLab(prenotazione_id=p.id, intestatario=nome)
        db.session.add(conto)
        db.session.flush()
    return conto


def _storno_di(extra_id):
    return StornoAddebitoLab.query.filter_by(storno_id=extra_id).first()


def _stornato(extra_id):
    return StornoAddebitoLab.query.filter_by(originale_id=extra_id).first()


def _quote_extra(extra_id):
    """Le rettifiche seguono le quote dell'originale, senza scrivere quote negative."""
    storno = _storno_di(extra_id)
    origine = storno.originale_id if storno else extra_id
    segno = -1 if storno else 1
    return [(q.conto_id, segno*q.centesimi) for q in QuotaAddebitoLab.query.filter_by(addebito_id=origine).all()]


def assegna_extra(addebito_id, conti_ids, valori, proporzionale=False):
    """Sostituisce integralmente le quote di un extra, senza alterarne il ricavo."""
    blocca_spazio()
    extra = _trova(Addebito, addebito_id)
    if _storno_di(extra.id) or _stornato(extra.id):
        raise ValueError('Riga stornata: le quote originali e la rettifica si compensano automaticamente.')
    if documento_valido(extra.prenotazione_id):
        raise ValueError('Documento originale già emesso.')
    ids = list(conti_ids)
    if not ids or len(set(ids)) != len(ids):
        raise ValueError('Selezionare conti distinti.')
    conti = [_trova(ContoPaganteLab, i) for i in ids]
    if any(c.prenotazione_id != extra.prenotazione_id or c.chiuso_il for c in conti):
        raise ValueError('Conto chiuso o appartenente a un altro soggiorno.')
    vecchie = QuotaAddebitoLab.query.filter_by(addebito_id=extra.id).all()
    if any(_trova(ContoPaganteLab, q.conto_id).chiuso_il for q in vecchie):
        raise ValueError('Una quota appartiene a un conto chiuso.')
    totale = int((Decimal(str(extra.totale))*100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    valori = list(valori)
    if len(valori) != len(conti):
        raise ValueError('Una quota per ciascun conto.')
    importi = ripartisci(totale, valori) if proporzionale else dividi_importi(totale, valori)
    for q in vecchie:
        db.session.delete(q)
    db.session.flush()
    for c, importo in zip(conti, importi):
        db.session.add(QuotaAddebitoLab(conto_id=c.id, addebito_id=extra.id, centesimi=importo))
    db.session.flush()
    return dict(zip(ids, importi))


def riepilogo_extra(prenotazione_id):
    """Quadratura in centesimi; segnala quote obsolete o non attribuite."""
    p = _trova(Prenotazione, prenotazione_id)
    conti = ContoPaganteLab.query.filter_by(prenotazione_id=p.id).order_by(ContoPaganteLab.id).all()
    saldi = {c.id: 0 for c in conti}
    righe = []
    for extra in Addebito.query.filter_by(prenotazione_id=p.id).order_by(Addebito.id).all():
        totale = int((Decimal(str(extra.totale))*100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        quote = _quote_extra(extra.id)
        compensato = bool(_stornato(extra.id) or _storno_di(extra.id))
        assegnato = 0
        for conto_id, quota in quote:
            if conto_id not in saldi:
                raise ValueError('Quota associata a un conto estraneo al soggiorno.')
            saldi[conto_id] += quota
            assegnato += quota
        # Senza quote preesistenti, le due righe si annullano senza assegnazioni.
        residuo = 0 if compensato and not quote else totale-assegnato
        righe.append(dict(id=extra.id, descrizione=extra.descrizione, totale=totale,
                          assegnato=assegnato, residuo=residuo,
                          quadrato=residuo==0, compensato=compensato))
    return dict(conti=[dict(id=c.id, intestatario=c.intestatario, centesimi=saldi[c.id]) for c in conti],
                righe=righe, totale=sum(r['totale'] for r in righe),
                assegnato=sum(saldi.values()), residuo=sum(r['residuo'] for r in righe),
                quadrato=all(r['quadrato'] for r in righe))


def assegna_notte(notte_id, conti_ids, valori, proporzionale=False):
    from models import NotteVenduta, QuotaNotteLab
    blocca_spazio()
    notte = _trova(NotteVenduta, notte_id)
    if documento_valido(notte.prenotazione_id):
        raise ValueError('Documento originale già emesso.')
    ids = list(conti_ids)
    valori = list(valori)
    if not ids or len(set(ids)) != len(ids) or len(ids) != len(valori):
        raise ValueError('Inserire una quota per ogni conto distinto.')
    conti = [_trova(ContoPaganteLab, i) for i in ids]
    if any(c.prenotazione_id != notte.prenotazione_id or c.chiuso_il for c in conti):
        raise ValueError('Conto chiuso o appartenente a un altro soggiorno.')
    vecchie = QuotaNotteLab.query.filter_by(notte_id=notte.id).all()
    if any(_trova(ContoPaganteLab, q.conto_id).chiuso_il for q in vecchie):
        raise ValueError('Una quota appartiene a un conto chiuso.')
    totale = int((Decimal(str(notte.prezzo))*100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    importi = ripartisci(totale, valori) if proporzionale else dividi_importi(totale, valori)
    for q in vecchie:
        db.session.delete(q)
    db.session.flush()
    for c, importo in zip(conti, importi):
        db.session.add(QuotaNotteLab(conto_id=c.id, notte_id=notte.id, centesimi=importo))
    db.session.flush()
    return dict(zip(ids, importi))


def riepilogo_conto(prenotazione_id):
    """Riconcilia notti ed extra con il conto PMS; tassa e incassi restano separati."""
    from models import NotteVenduta, QuotaNotteLab
    from hotel import conto
    p = _trova(Prenotazione, prenotazione_id)
    if p.stato in ('cancellata', 'no_show', 'preventivo') or documento_valido(p.id):
        raise ValueError('Soggiorno non disponibile per ripartizione.')
    def cent(v):
        return int((Decimal(str(v))*100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    r = riepilogo_extra(p.id)
    saldi = {c['id']: c for c in r['conti']}
    notti = []
    for n in NotteVenduta.query.filter_by(prenotazione_id=p.id).order_by(NotteVenduta.data, NotteVenduta.id).all():
        totale = cent(n.prezzo)
        assegnato = 0
        for q in QuotaNotteLab.query.filter_by(notte_id=n.id).all():
            if q.conto_id not in saldi:
                raise ValueError('Quota notte estranea al soggiorno.')
            saldi[q.conto_id]['centesimi'] += q.centesimi
            assegnato += q.centesimi
        notti.append(dict(id=n.id, data=n.data.isoformat(), totale=totale,
                          assegnato=assegnato, residuo=totale-assegnato,
                          quadrato=totale==assegnato))
    originale = conto(p)
    servizi = cent(originale['servizi'])
    tassa = cent(originale['tassa']['totale'])
    pagato = cent(originale['pagato'])
    assegnato = sum(c['centesimi'] for c in saldi.values())
    righe_totale = r['totale'] + sum(n['totale'] for n in notti)
    return dict(conti=list(saldi.values()), extra=r['righe'], notti=notti,
                servizi=servizi, tassa_non_attribuita=tassa, pagato_non_attribuito=pagato,
                totale=cent(originale['totale']), saldo=cent(originale['saldo']),
                assegnato=assegnato, residuo_servizi=servizi-assegnato,
                servizi_quadrati=(r['quadrato'] and all(n['quadrato'] for n in notti)
                                  and servizi==assegnato==righe_totale))


def assegna_saldo(prenotazione_id, tasse, incassi):
    from models import QuotaSaldoLab
    blocca_spazio()
    r = riepilogo_conto(prenotazione_id)
    conti = [_trova(ContoPaganteLab, c['id']) for c in r['conti']]
    if not conti or any(c.chiuso_il for c in conti):
        raise ValueError('Servono conti aperti.')
    tasse, incassi = list(tasse), list(incassi)
    if len(tasse) != len(conti) or len(incassi) != len(conti):
        raise ValueError('Inserire tassa e incassi per ogni conto.')
    dividi_importi(r['tassa_non_attribuita'], tasse)
    if any(type(v) is not int for v in incassi) or sum(incassi) != r['pagato_non_attribuito']:
        raise ValueError('Gli incassi netti devono coincidere con il PMS.')
    for c, t, i in zip(conti, tasse, incassi):
        q = QuotaSaldoLab.query.filter_by(conto_id=c.id).first()
        if q is None:
            q = QuotaSaldoLab(conto_id=c.id)
            db.session.add(q)
        q.tassa, q.incassi = t, i
    db.session.flush()


def quadratura_finale(prenotazione_id):
    from models import QuotaSaldoLab
    r = riepilogo_conto(prenotazione_id)
    for c in r['conti']:
        q = QuotaSaldoLab.query.filter_by(conto_id=c['id']).first()
        c['tassa'] = q.tassa if q else 0
        c['incassi'] = q.incassi if q else 0
        c['totale'] = c['centesimi'] + c['tassa']
        c['saldo'] = c['totale'] - c['incassi']
    r['residuo_tassa'] = r['tassa_non_attribuita'] - sum(c['tassa'] for c in r['conti'])
    r['residuo_incassi'] = r['pagato_non_attribuito'] - sum(c['incassi'] for c in r['conti'])
    r['quadrato'] = bool(r['conti']) and r['servizi_quadrati'] and r['residuo_tassa']==0 and r['residuo_incassi']==0 and sum(c['totale'] for c in r['conti'])==r['totale'] and sum(c['saldo'] for c in r['conti'])==r['saldo']
    return r


def chiudi_conti(prenotazione_id):
    """Emette prospetti individuali LAB, senza creare ricavi o incassi."""
    import json
    from academy import istante_lavoro
    from models import DocumentoPaganteLab, NotteVenduta, QuotaNotteLab
    from hotel import conto
    blocca_spazio()
    p = _trova(Prenotazione, prenotazione_id)
    conti = ContoPaganteLab.query.filter_by(prenotazione_id=p.id).order_by(ContoPaganteLab.id).all()
    esistenti = [DocumentoPaganteLab.query.filter_by(conto_id=c.id).first() for c in conti]
    if conti and all(esistenti):
        return esistenti
    if any(esistenti) or any(c.chiuso_il for c in conti):
        raise ValueError('Chiusura parziale incoerente.')
    r = quadratura_finale(p.id)
    if len(conti) < 2 or not r['quadrato'] or any(c['saldo'] != 0 for c in r['conti']):
        raise ValueError('Servono almeno due conti quadrati e saldati individualmente.')
    originale = conto(p)
    notti = NotteVenduta.query.filter_by(prenotazione_id=p.id).order_by(NotteVenduta.data, NotteVenduta.id).all()
    righe_notti = [x for x in originale['righe'] if x['tipo']=='notte']
    if len(notti)!=len(righe_notti):
        raise ValueError('Dettaglio notti non riconciliato.')
    documenti = []
    for c, saldo in zip(conti, r['conti']):
        righe = []
        for n, originale_notte in zip(notti, righe_notti):
            q = QuotaNotteLab.query.filter_by(conto_id=c.id, notte_id=n.id).first()
            if q and q.centesimi:
                righe.append(dict(descrizione='Pernottamento', data=n.data.isoformat(), centesimi=q.centesimi, aliquota=originale_notte['iva']))
        for x in r['extra']:
            quota = dict(_quote_extra(x['id'])).get(c.id, 0)
            if quota:
                righe.append(dict(descrizione=x['descrizione'], centesimi=quota, aliquota=_trova(Addebito, x['id']).iva_pct))
        if sum(x['centesimi'] for x in righe)!=saldo['centesimi']:
            raise ValueError('Dettaglio individuale non quadrato.')
        gruppi = {}
        for x in righe:
            aliquota = Decimal(str(x['aliquota'] or 0))
            if not aliquota.is_finite() or aliquota < 0:
                raise ValueError('Aliquota non valida.')
            gruppi[aliquota] = gruppi.get(aliquota, 0) + x['centesimi']
            x['aliquota'] = str(aliquota)
        iva = []
        for aliquota, lordo in sorted(gruppi.items()):
            netto = int((Decimal(lordo)/(1+aliquota/100)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
            iva.append(dict(aliquota=str(aliquota), imponibile=netto, imposta=lordo-netto, lordo=lordo))
        snapshot = dict(saldo, righe=righe, iva=iva, prenotazione=p.id, avviso='SIMULAZIONE DIDATTICA - NON INVIARE')
        d = DocumentoPaganteLab(conto_id=c.id, numero=f'LAB-H3-{p.id}-{c.id}', snapshot=json.dumps(snapshot, ensure_ascii=False))
        c.chiuso_il = istante_lavoro()
        db.session.add(d)
        documenti.append(d)
    # Riconcilia l'imponibile per aliquota con il riepilogo fiscale PMS.
    from adempimenti_lab import riepilogo_fiscale
    snapshots = [json.loads(d.snapshot) for d in documenti]
    gruppi_originali = {}
    for v in riepilogo_fiscale(p)['iva']:
        ali = Decimal(str(v['aliquota']))
        netto = int((Decimal(str(v['imponibile']))*100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        lordo = int((Decimal(str(v['lordo']))*100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
        a, b = gruppi_originali.get(ali, (0, 0))
        gruppi_originali[ali] = (a+netto, b+lordo)
    for ali, (netto, lordo) in gruppi_originali.items():
        quote = [v for s in snapshots for v in s['iva'] if Decimal(v['aliquota']) == ali]
        if sum(v['lordo'] for v in quote) != lordo:
            raise ValueError('Lordo per aliquota non riconciliato.')
        if lordo:
            positive = [v for v in quote if v['lordo'] > 0]
            importi = ripartisci(netto, [v['lordo'] for v in positive])
            for v, imp in zip(positive, importi):
                v['imponibile'], v['imposta'] = imp, v['lordo']-imp
    for d, s in zip(documenti, snapshots):
        d.snapshot = json.dumps(s, ensure_ascii=False)
    db.session.flush()
    return documenti
