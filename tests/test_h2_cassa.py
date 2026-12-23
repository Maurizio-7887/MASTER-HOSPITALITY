"""H2: apertura e quadratura HTTP, snapshot immutabile, idempotenza e vincoli."""
from datetime import date
import json
from uuid import uuid4
from decimal import Decimal
from models import db, EvidenzaAvanzataLab, Utente, TurnoCassaLab, RettificaCassaLab, ChiusuraGiornataLab, Pagamento
from test_hotel import hotel_base, tok
from test_h1_integrazione import allievo
from test_quarta_revisione import _partita

URL='/laboratorio-avanzato/cassa'


def test_h2_ciclo(allievo,hotel_base):
    p=_partita(hotel_base)
    u=Utente.query.filter_by(username='admin').one()
    t=tok(allievo,URL)
    def post(**d):
        return allievo.post(URL,data=dict(_csrf=t,giorno=date.today().isoformat(),**d))
    assert post(azione='apri',fondo='100').status_code==403
    db.session.add(EvidenzaAvanzataLab(utente_id=u.id,blocco='H1',evidenza='{}'))
    p.pagamenti[0].metodo='contanti'
    db.session.commit()
    assert post(azione='apri',fondo='100').status_code==302
    assert post(azione='apri',fondo='999').status_code==302
    turno=TurnoCassaLab.query.one()
    assert turno.fondo==100
    atteso=Decimal('100')+Decimal(str(p.pagamenti[0].importo))
    assert post(azione='chiudi',contato=str(atteso-2)).status_code==302
    assert turno.snapshot is None
    assert post(azione='chiudi',contato=str(atteso-2),motivo='Ammanco di prova').status_code==302
    snap=turno.snapshot
    assert json.loads(snap)['scarto']=='-2.00'
    chiusura=ChiusuraGiornataLab.query.one()
    originale=chiusura.snapshot
    assert json.loads(originale)['cassa_lab']['scarto']=='-2.00'
    foto=json.loads(originale)
    assert foto['partenze']==1 and foto['arrivi']==0
    assert foto['sospesi']['conti_con_saldo']==0 and 'produzione_netto_iva' in foto
    assert Decimal(foto['incassi_per_metodo']['contanti'])==atteso-Decimal('100')
    post(azione='chiudi',contato='999',motivo='Doppio clic')
    assert turno.snapshot==snap and chiusura.snapshot==originale
    token=uuid4().hex
    for _ in range(2):
        post(azione='rettifica',metodo='contanti',importo='2',motivo='Correzione LAB',token=token)
    assert RettificaCassaLab.query.count()==1 and turno.snapshot==snap and chiusura.snapshot==originale
    assert allievo.get(URL).status_code==200
    post(azione='verifica',risposta='0')
    assert EvidenzaAvanzataLab.query.filter_by(blocco='H2').count()==0
    post(azione='verifica',risposta='-2')
    assert EvidenzaAvanzataLab.query.filter_by(blocco='H2').count()==1
    assert Pagamento.query.count()==1


def test_h2_chiusura_precedente(allievo,hotel_base):
    u=Utente.query.filter_by(username='admin').one()
    db.session.add(EvidenzaAvanzataLab(utente_id=u.id,blocco='H1',evidenza='{}'))
    db.session.add(ChiusuraGiornataLab(giorno=date.today(),snapshot='{"incassi":0}'))
    db.session.commit()
    t=tok(allievo,URL)
    allievo.post(URL,data=dict(_csrf=t,azione='apri',fondo='50'))
    allievo.post(URL,data=dict(_csrf=t,azione='chiudi',contato='50'))
    assert ChiusuraGiornataLab.query.one().snapshot=='{"incassi":0}'
    assert json.loads(TurnoCassaLab.query.one().snapshot)['chiusura_precedente']


def test_h2_isolamento(allievo,hotel_base):
    from models import Spazio
    from spazi import nello_spazio
    altro=Spazio(nome='Altro corso', tipo='formazione')
    db.session.add(altro)
    db.session.flush()
    with nello_spazio(altro.id):
        db.session.add(TurnoCassaLab(giorno=date.today(),fondo=Decimal('9876.54'),aperto_da=999))
        db.session.commit()
    assert '9876.54' not in allievo.get(URL).data.decode()
    assert '9.876,54' not in allievo.get(URL).data.decode()
    assert TurnoCassaLab.query.count()==0
    t=tok(allievo,URL)
    assert allievo.post(URL,data=dict(_csrf=t,azione='chiudi',contato='50')).status_code==403
    with nello_spazio(altro.id):
        assert TurnoCassaLab.query.one().fondo==Decimal('9876.54')
        assert TurnoCassaLab.query.one().snapshot is None
