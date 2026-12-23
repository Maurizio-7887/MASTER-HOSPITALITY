"""Collaudo H3: nessuna duplicazione dei ricavi o dei pagamenti."""
import json
from decimal import Decimal
import pytest
import hotel
from models import db, DocumentoPaganteLab, EvidenzaAvanzataLab, TentativoH3Lab
from test_hotel import hotel_base, tok
from test_h1_integrazione import allievo
from test_quarta_revisione import _partita
from conti_paganti import crea_conto, assegna_notte, assegna_extra, assegna_saldo, quadratura_finale, chiudi_conti

URL = '/laboratorio-avanzato/conti'

def cent(x):
    return int(Decimal(str(x))*100)

def test_h3_ciclo(allievo, hotel_base):
    p = _partita(hotel_base)
    originale = hotel.conto(p)
    a = crea_conto(p.id, 'Azienda Demo')
    b = crea_conto(p.id, 'Ospite Demo')
    for n in p.notti_vendute:
        assegna_notte(n.id, [a.id,b.id], [1,1], True)
    from models import Addebito
    for x in Addebito.query.filter_by(prenotazione_id=p.id).all():
        assegna_extra(x.id, [a.id,b.id], [1,1], True)
    r = quadratura_finale(p.id)
    tassa = r['residuo_tassa']
    servizi = [c['centesimi'] for c in r['conti']]
    assegna_saldo(p.id, [0,tassa], [servizi[0],servizi[1]+tassa])
    docs = chiudi_conti(p.id)
    db.session.commit()
    assert len(docs)==2
    assert len(chiudi_conti(p.id))==2
    assert DocumentoPaganteLab.query.count()==2
    snapshots = [json.loads(d.snapshot) for d in docs]
    assert sum(s['totale'] for s in snapshots)==cent(originale['totale'])
    assert hotel.conto(p)==originale
    from adempimenti_lab import riepilogo_fiscale
    attesi = {}
    for v in riepilogo_fiscale(p)['iva']:
        k = Decimal(str(v['aliquota']))
        a,b = attesi.get(k,(0,0))
        attesi[k] = (a+cent(v['imponibile']),b+cent(v['iva']))
    ottenuti = {}
    for s in snapshots:
        for v in s['iva']:
            k = Decimal(v['aliquota'])
            a,b = ottenuti.get(k,(0,0))
            ottenuti[k] = (a+v['imponibile'],b+v['imposta'])
    assert ottenuti == attesi
    assert all(v['imponibile']+v['imposta']==v['lordo'] for s in snapshots for v in s['iva'])
    with pytest.raises(hotel.Errore):
        hotel.aggiungi_addebito(p,'Extra non consentito',10)
    db.session.rollback()
    t = tok(allievo, URL+'?prenotazione='+str(p.id))
    dati = dict(_csrf=t, prenotazione=p.id, azione='verifica')
    for s in snapshots:
        dati['totale_'+str(s['id'])]='0'
    allievo.post(URL,data=dati)
    assert EvidenzaAvanzataLab.query.filter_by(blocco='H3').count()==0
    assert TentativoH3Lab.query.filter_by(riuscito=False).count()==1
    for s in snapshots:
        dati['totale_'+str(s['id'])]=str(Decimal(s['totale'])/100)
    assert allievo.post(URL,data=dati).status_code==302
    assert EvidenzaAvanzataLab.query.filter_by(blocco='H3').count()==1


def test_h3_isolamento(allievo, hotel_base):
    from models import Spazio, ContoPaganteLab
    from spazi import nello_spazio
    p = _partita(hotel_base)
    a = crea_conto(p.id, 'Azienda Demo')
    pid, aid = p.id, a.id
    altro = Spazio(nome='Altro corso H3', tipo='formazione')
    db.session.add(altro)
    db.session.commit()
    with nello_spazio(altro.id):
        assert ContoPaganteLab.query.filter_by(id=aid).first() is None
        with pytest.raises(ValueError):
            crea_conto(pid, 'Accesso vietato')
        db.session.rollback()
    assert ContoPaganteLab.query.filter_by(id=aid).one().intestatario == 'Azienda Demo'


def test_h3_quote_errate(hotel_base):
    p = _partita(hotel_base)
    a = crea_conto(p.id, 'Azienda Demo')
    b = crea_conto(p.id, 'Ospite Demo')
    n = p.notti_vendute[0]
    with pytest.raises(ValueError):
        assegna_notte(n.id, [a.id,b.id], [0,0], True)
    with pytest.raises(ValueError):
        assegna_notte(n.id, [a.id,b.id], [-1,1], False)
    with pytest.raises(ValueError):
        assegna_notte(n.id, [a.id,a.id], [1,1], True)
    assert not quadratura_finale(p.id)['quadrato']
    with pytest.raises(ValueError):
        chiudi_conti(p.id)
    assert DocumentoPaganteLab.query.count()==0
