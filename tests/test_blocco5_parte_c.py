"""Parte C: test prima della correzione, documenti sintetici e verifica dal PMS."""
from datetime import date,timedelta
from decimal import Decimal
from xml.etree import ElementTree as ET
import pytest
from conftest import accedi
from models import db, Impostazione, ProgressoAcademy, Utente
from spazi import nello_spazio
from piattaforma import crea_spazio
from academy import INIZIO

def test_split_e_td17():
    from academy_fiscale import split_payment,td17,xml_lab,AVVISO
    p=split_payment('500','10')
    assert p['imponibile']=='500.00' and p['iva']=='50.00' and p['totale']=='550.00'
    assert p['pagamento_fornitore']=='500.00' and p['iva_erario']=='50.00'
    assert p['esigibilita']=='S' and p['formato']=='FPA12'
    t=td17('18','22')
    assert (t['imponibile'],t['iva'],t['totale'],t['pagamento_fornitore'])==('18.00','3.96','21.96','18.00')
    assert t['tipo']=='TD17' and t['formato']=='FPR12'
    root=ET.fromstring(xml_lab(t,'LAB-TD17',INIZIO))
    assert root.attrib['versione']=='FPR12' and AVVISO.encode() in xml_lab(t,'LAB-TD17',INIZIO)
    assert root.findtext('.//TipoDocumento')=='TD17'
    for v in ['NaN','Infinity','-1','0','1.001']:
        with pytest.raises(ValueError): td17(v,'22')

def test_accesso_e_prerequisiti(app,client):
    assert client.get('/academy/parte-c').status_code==403
    sp=crea_spazio('Parte C','formazione',dati='academy_tenuta',admin=('Allievo C','allievo-c','password-test'))
    c=accedi(app.test_client(),'allievo-c')
    assert c.get('/academy/parte-c').status_code==200
    c.get('/password')
    with c.session_transaction() as s: tok=s['_csrf']
    assert c.post('/academy/parte-c/prepara',data={'_csrf':tok}).status_code==409
    assert c.get('/academy/parte-c/fiscale').status_code==403
    assert c.get('/academy/parte-c/quiz').status_code==403
    assert c.get('/academy/parte-c/prova').status_code==403
    assert c.get('/academy/parte-d').status_code==200
    assert c.post('/academy/parte-c/prepara',data={}).status_code==403
    with nello_spazio(sp.id): assert Impostazione.leggi('academy_fiscale_attivo') is None

@pytest.mark.parametrize('scenario,metodo',[('academy_tenuta','contanti'),('academy_logge','carta')])
def test_percorso_c_e_prova(app,scenario,metodo,monkeypatch):
    import requests
    def vietata(*args,**kwargs):raise AssertionError('Chiamata esterna durante Parte C')
    monkeypatch.setattr(requests.sessions.Session,'request',vietata)
    import json,re
    from html import unescape
    import hotel as h
    import academy_parte_a as a
    import academy_parte_b as b
    import academy_parte_c as c
    from academy import avanza_giornata
    from models import (Prenotazione,ComandaLab,MovimentoPosLab,Ospite,DocumentoLab,
                        NotaCreditoLab,DocumentoAcademyC,ValutazioneAcademyC,StagioneAcademy)
    import listino_academy as la
    sp=crea_spazio('Intero C','formazione',dati=scenario,admin=('Allievo C','intero-c','password-test'))
    sid=sp.id
    cl=accedi(app.test_client(),'intero-c')
    cl.get('/password')
    with cl.session_transaction() as s: tok=s['_csrf']
    def post(url,**d):return cl.post(url,data={'_csrf':tok,**d})
    def verifica(codice,**d):
        page=cl.get('/academy/parte-c')
        assert page.status_code==200,(codice,page.status_code,page.data[:1000])
        r=post('/academy/parte-c/verifica',codice=codice,**d)
        assert r.status_code==302,(codice,r.status_code,r.data[:4000])
    # I test dei blocchi 3/4 verificano l'intero percorso A/B. Qui ricreiamo
    # i record sorgente effettivi A06/A09/B09/B10 e usiamo gli altri progressi come prerequisito.
    with nello_spazio(sid):
        uid=Utente.query.filter_by(username='intero-c').one().id
        d=a.prepara()
        usc=Prenotazione.query.filter_by(id=d['uscita']).one()
        h.storna_addebito(usc,d['errato'],'Errore sintetico')
        h.registra_pagamento(usc,h.conto(usc)['saldo'],'carta')
        h.check_out(usc);db.session.commit()
    assert post('/laboratorio-avanzato/cassa?giorno='+str(INIZIO),azione='apri',giorno=str(INIZIO),fondo='100').status_code==302
    assert post('/laboratorio-avanzato/pos',azione='crea',modalita='immediato',descrizione_1=a.BANCO,quantita_1=1,prezzo_1='27.50',iva_1=10).status_code==302
    with nello_spazio(sid): banco=ComandaLab.query.filter_by(modalita='immediato').order_by(ComandaLab.id.desc()).first().id
    assert post('/laboratorio-avanzato/pos',azione='chiudi',id=banco,metodo=metodo).status_code==302
    with nello_spazio(sid):
        mov=MovimentoPosLab.query.filter_by(comanda_id=banco).one()
        assert mov.metodo==metodo
        for i in range(1,13):
            db.session.add(ProgressoAcademy(utente_id=uid,codice=f'A{i:02}',giorno=INIZIO,evidenza=json.dumps({'banco':banco} if i==9 else {})))
        avanza_giornata(INIZIO);db.session.commit()
        bd=b.prepara(uid)
        giorno=date.fromisoformat(bd['dal'])+timedelta(days=5)
        st=la.salva_stagione(b.BASE,giorno-timedelta(days=5),giorno+timedelta(days=2),10)
        la.salva_tariffa(st.id,bd['tipo'],bd['ro'],'120');db.session.commit()
    r=cl.post('/api/channel-manager/prenotazione',json=dict(canale_id=bd['ota'],tipo_id=bd['tipo'],piano_id=bd['ro'],arrivo=str(giorno),partenza=str(giorno+timedelta(days=1)),adulti=2,bambini=0,riferimento=b.RIF_OTA,nome='Sara',cognome='Demo OTA'))
    assert r.status_code==201,r.json
    with nello_spazio(sid):
        ota_id=r.json['id']
        ok,_,ev=b.valida('B10',bd,'18.00',{'B09':{'prenotazione_id':ota_id}})
        assert ok
        for i in range(1,13):
            db.session.add(ProgressoAcademy(utente_id=uid,codice=f'B{i:02}',giorno=INIZIO,evidenza=json.dumps(ev if i==10 else {'prenotazione_id':ota_id} if i==9 else {})))
        db.session.commit()
    assert post('/academy/parte-c/prepara').status_code==302
    assert post('/academy/parte-c/prepara').status_code==302
    assert post('/academy/parte-c/verifica',codice='C02').status_code==409
    assert post('/academy/parte-c/verifica',codice='C01').status_code==422
    fiscal='/academy/parte-c/fiscale'
    assert cl.get(fiscal).status_code==200
    assert cl.post(fiscal,data={'codice':'C01'}).status_code==403
    pos=dict(codice='C01',pos='LAB-POS-01',rt='LAB-RT-01',collegamento='logico',metodo=metodo,corrispettivo='27.50',elettronico='27.50' if metodo=='carta' else '0')
    assert post(fiscal,**{**pos,'collegamento':'fisico'}).status_code==422
    assert post(fiscal,**pos).status_code==302
    assert post(fiscal,**pos).status_code==302
    verifica('C01')
    # C02: no CSV when incomplete, then real residenze records.
    assert cl.get('/academy/parte-c/istat?formato=csv').status_code==409
    with nello_spazio(sid):
        p=Prenotazione.query.filter_by(id=d['uscita']).one()
        camp={f'paese_{x.id}':('Italia' if x.nome=='Paolo' else 'Germania') for x in p.alloggiati}
        camp.update({f'regione_{x.id}':'Toscana' for x in p.alloggiati if x.nome=='Paolo'})
    assert post(f'/adempimenti/{d["uscita"]}/residenze',**camp).status_code==302
    assert 'SIMULAZIONE' in cl.get('/academy/parte-c/istat?formato=csv').data.decode()
    assert post('/academy/parte-c/verifica',codice='C02',risposta='1').status_code==422
    verifica('C02',risposta='2')
    # C03: real existing fiscal route, invoice and simulated accepted event, immutable credit note.
    url=f'/adempimenti/{d["uscita"]}/documento'
    assert post(url,tipo_documento='elettronica',categoria='privato',nome=c.CLIENTE,indirizzo=c.INDIRIZZO,paese='IT',identificativo=c.IDENT,conferma='1').status_code==302
    with nello_spazio(sid): doc=DocumentoLab.query.filter_by(prenotazione_id=d['uscita']).one(); did=doc.id
    from uuid import uuid4
    def docpost(**d):return post(url,documento_id=did,token_operazione=uuid4().hex,**d)
    assert docpost(azione='credito',motivo=c.MOTIVO,importo='11',aliquota='10').status_code==302
    with nello_spazio(sid): assert NotaCreditoLab.query.filter_by(documento_id=did).count()==0
    assert docpost(azione='esito',stato='accettato',motivo='Esito LAB C03').status_code==302
    assert docpost(azione='credito',motivo=c.MOTIVO,importo='11',aliquota='10').status_code==302
    verifica('C03')
    for codice,tipo in [('C03','TD01'),('C03-NC','TD04')]:
        rr=cl.get('/academy/parte-c/xml/'+codice);assert rr.status_code==200
        assert ET.fromstring(rr.data).findtext('.//TipoDocumento')==tipo
        assert 'NON_FISCALE' in rr.headers['Content-Disposition']
    # PA and TD17 must use the correct bases; no actual invoices are added to the folio.
    pa=dict(codice='C04',formato='FPA12',esigibilita='S',imponibile='500',aliquota='10',iva='50',totale='550',pagamento_fornitore='500',iva_erario='50')
    assert post(fiscal,**{**pa,'pagamento_fornitore':'550'}).status_code==422
    assert post(fiscal,**pa).status_code==302
    verifica('C04')
    rr=cl.get('/academy/parte-c/xml/C04'); assert ET.fromstring(rr.data).findtext('.//EsigibilitaIVA')=='S'
    td=dict(codice='C05',tipo='TD17',formato='FPR12',imponibile='18',aliquota='22',iva='3.96',totale='21.96',pagamento_fornitore='18')
    assert post(fiscal,**{**td,'imponibile':'120'}).status_code==422
    assert post(fiscal,**td).status_code==302
    verifica('C05')
    rr=cl.get('/academy/parte-c/xml/C05');assert ET.fromstring(rr.data).findtext('.//TipoDocumento')=='TD17'
    with nello_spazio(sid):
        _,tdsnap=c.registro('C05')
        assert tdsnap['prenotazione_id']==ota_id and tdsnap['evidenza_b10']==ev
        assert DocumentoAcademyC.query.count()==3
        assert DocumentoLab.query.count()==1
        assert len(a.progressi(uid))==len(b.fatti(uid))==12
        assert c.fatti(uid).keys()=={f'C{i:02}' for i in range(1,6)}
        assert Impostazione.leggi('tutor_passo') is None
        tassa=str(Decimal(d['tassa'])*2)
    verifica('C06',risposta=tassa)
    assert cl.get('/academy/glossario').status_code==200
    dp=cl.get('/academy/parte-d')
    assert dp.status_code==200 and b'DynaPrice' in dp.data and b'Machine Learning' in dp.data and b'forecast' in dp.data
    quizurl='/academy/parte-c/quiz';provaurl='/academy/parte-c/prova'
    assert cl.get(quizurl).status_code==200
    assert cl.get(provaurl).status_code==403
    wrong={k:(sol+1)%len(opz) for k,_,opz,sol,_ in c.QUIZ}
    right={k:sol for k,_,_,sol,_ in c.QUIZ}
    assert post(quizurl,**wrong).status_code==302
    assert cl.get(provaurl).status_code==403
    assert post(quizurl,**right).status_code==302
    assert cl.get(provaurl).status_code==200
    with nello_spazio(sid): risposte={k:str(v) for k,_,v in c.prova_dati(uid)}
    assert post(provaurl,**{**risposte,'iva_td17':'0'}).status_code==302
    assert post(provaurl,**risposte).status_code==302
    assert post(provaurl,**risposte).status_code==302
    with nello_spazio(sid):
        assert c.valutazione(uid,'quiz').superata and c.valutazione(uid,'prova').superata
        assert ValutazioneAcademyC.query.count()==4
        assert ProgressoAcademy.query.count()==30
        assert not Impostazione.leggi('tutor_passo')
    # Cross-space users cannot fetch fiscal XML or progress.
    other=crea_spazio('Altro C','formazione',dati='academy_tenuta',admin=('Altro','altro-c','password-test'))
    otherclient=accedi(app.test_client(),'altro-c')
    assert otherclient.get('/academy/parte-c/xml/C04').status_code==403
    with nello_spazio(other.id):
        assert DocumentoAcademyC.query.count()==ValutazioneAcademyC.query.count()==0
