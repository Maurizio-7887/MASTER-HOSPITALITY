"""Verifica HTTP e persistenza H1 su database di test separato."""
import json
from decimal import Decimal
from uuid import uuid4
from xml.etree import ElementTree
import pytest
from adempimenti_lab import documento_valido
from models import (db, Spazio, Utente, NotaCreditoLab, DettaglioCreditoLab,
                    EsitoFiscaleLab, EvidenzaAvanzataLab, OperazioneFiscaleLab, Pagamento)
from test_hotel import hotel_base, tok
from test_quarta_revisione import _partita


@pytest.fixture
def allievo(hotel_base, client):
    db.session.get(Spazio, 1).tipo = 'formazione'
    Utente.query.filter_by(username='admin').one().gestore = False
    db.session.commit()
    return client


def emetti(c, p, tipo='elettronica', categoria='azienda', paese='IT'):
    url = f'/adempimenti/{p.id}/documento'
    t = tok(c, url)
    r = c.post(url, data=dict(_csrf=t, conferma='on', tipo_documento=tipo, categoria=categoria,
                             nome='Cliente Demo', indirizzo='Via Esempio 1', paese=paese, identificativo='LAB-A001'))
    assert r.status_code == 302
    d = documento_valido(p.id)
    assert d is not None
    return url, t, d


def azione(c, url, t, d, az, token=None, **data):
    return c.post(url, data=dict(_csrf=t, azione=az, documento_id=d.id, token_operazione=token or uuid4().hex,
                                 motivo='Caso di prova', **data))


@pytest.mark.parametrize('tipo,categoria,paese', [('commerciale','privato','IT'), ('fattura','azienda','IT'), ('elettronica','estero','FR')])
def test_documento_tipi(allievo, hotel_base, tipo, categoria, paese):
    p = _partita(hotel_base)
    url, t, d = emetti(allievo, p, tipo, categoria, paese)
    s = json.loads(d.snapshot)
    assert s['cliente_fiscale']['categoria'] == categoria
    assert s['tipo_documento'] == tipo
    assert allievo.get(url).status_code == 200
    xml = allievo.get(url + '?formato=xml')
    if tipo == 'elettronica':
        assert ElementTree.fromstring(xml.data).findtext('Cliente/paese') == paese
    else:
        assert xml.status_code == 400


def test_ciclo_fiscale(allievo, hotel_base):
    p = _partita(hotel_base)
    url, t, d = emetti(allievo, p)
    originale = d.snapshot
    snap = json.loads(originale)
    ali = snap['iva'][0]['aliquota']
    pagato = sum(x.importo for x in Pagamento.query.all())
    azione(allievo,url,t,d,'credito',importo='11',aliquota=ali)
    assert NotaCreditoLab.query.count() == 0
    token = uuid4().hex
    azione(allievo,url,t,d,'esito',token,stato='scartato')
    azione(allievo,url,t,d,'esito',token,stato='scartato')
    assert EsitoFiscaleLab.query.count() == 1
    azione(allievo,url,t,d,'esito',stato='accettato')
    azione(allievo,url,t,d,'esito',stato='scartato')
    assert EsitoFiscaleLab.query.count() == 2
    token = uuid4().hex
    azione(allievo,url,t,d,'credito',token,importo='11',aliquota=ali)
    azione(allievo,url,t,d,'credito',token,importo='11',aliquota=ali)
    assert NotaCreditoLab.query.count() == DettaglioCreditoLab.query.count() == 1
    azione(allievo,url,t,d,'credito',importo='99999',aliquota=ali)
    assert NotaCreditoLab.query.count() == 1
    assert allievo.get(url).status_code == 200
    assert allievo.get('/adempimenti').status_code == 200
    assert d.snapshot == originale
    assert sum(x.importo for x in Pagamento.query.all()) == pagato
    t2 = tok(allievo,'/laboratorio-avanzato')
    form = dict(_csrf=t2, documento=d.id, risposta='0')
    assert allievo.post('/laboratorio-avanzato',data=form).status_code == 400
    form['risposta'] = str(Decimal(str(snap['totale']))-Decimal('11'))
    assert allievo.post('/laboratorio-avanzato',data=form).status_code == 302
    assert allievo.post('/laboratorio-avanzato',data=form).status_code == 302
    assert EvidenzaAvanzataLab.query.count() == 1
    assert OperazioneFiscaleLab.query.count() == 3
    assert 'H1 confermato' in allievo.get('/laboratorio-avanzato').data.decode()


def test_stale_e_conservazione(allievo, hotel_base):
    p = _partita(hotel_base)
    url,t,d = emetti(allievo,p)
    allievo.post(url,data=dict(_csrf=t,azione='rettifica',documento_id=d.id,motivo='errore'))
    assert documento_valido(p.id) is None
    _,_,nuovo = emetti(allievo,p)
    azione(allievo,url,t,d,'esito',stato='accettato')
    assert EsitoFiscaleLab.query.count() == 0
    assert documento_valido(p.id).id == nuovo.id


def test_no_azienda(hotel_base,client):
    p = _partita(hotel_base)
    assert client.get('/laboratorio-avanzato').status_code == 403
    url=f'/adempimenti/{p.id}/documento'
    t=tok(client,url)
    assert client.post(url,data=dict(_csrf=t,conferma='on',tipo_documento='elettronica')).status_code == 403
    assert documento_valido(p.id) is None
