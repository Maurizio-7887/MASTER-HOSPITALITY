"""Percorso A Academy: TDD, scenari sintetici, isolamento e verifica dello stato PMS."""
from datetime import date, timedelta
import json
from decimal import Decimal
import pytest
from conftest import accedi
from models import db, Prenotazione, Camera, Spazio, Utente, Impostazione
from spazi import nello_spazio
from piattaforma import crea_spazio
from academy import INIZIO, oggi_lavoro
import hotel as h

@pytest.fixture
def tenuta(app):
    sp = crea_spazio('Parte A', 'formazione', dati='academy_tenuta',
                     admin=('Allievo', 'parte-a', 'password-test'))
    return sp.id

def token(c):
    c.get('/academy/parte-a')
    with c.session_transaction() as s:
        return s['_csrf']

def post(c, url, **data):
    return c.post(url, data={'_csrf': token(c), **data})

def test_separazione_e_preparazione_idempotente(app, tenuta, client):
    from academy_parte_a import LEZIONI, caso, progressi
    assert [l.codice for l in LEZIONI] == [f'A{i:02}' for i in range(1,13)]
    assert client.get('/academy/parte-a').status_code == 403
    c = accedi(app.test_client(), 'parte-a')
    assert c.get('/academy/parte-a').status_code == 200
    with nello_spazio(tenuta):
        assert caso() is None
        before=Prenotazione.query.count()
    assert c.post('/academy/parte-a/prepara', data={}).status_code == 403
    assert post(c, '/academy/parte-a/prepara').status_code == 302
    with nello_spazio(tenuta):
        ctx = caso()
        assert ctx and ctx['giorno'] == str(INIZIO)
        assert Prenotazione.query.count() > before
        n=Prenotazione.query.count()
        uid=Utente.query.filter_by(username='parte-a').one().id
        assert progressi(uid) == {}
        assert Impostazione.leggi('tutor_passo') is None
    assert post(c, '/academy/parte-a/prepara').status_code == 302
    with nello_spazio(tenuta):
        assert caso()==ctx and Prenotazione.query.count()==n
    assert c.get('/oggi').status_code==200
    assert b'A01' in c.get('/oggi').data
    assert client.get('/oggi').status_code==200
    assert b'Academy Parte A' not in client.get('/oggi').data

def test_verifica_non_autocertificata_e_ordine(app, tenuta):
    from academy_parte_a import caso, progressi
    c = accedi(app.test_client(), 'parte-a')
    post(c, '/academy/parte-a/prepara')
    assert post(c, '/academy/parte-a/verifica', codice='A02').status_code==409
    assert post(c, '/academy/parte-a/verifica', codice='A01').status_code==422
    with nello_spazio(tenuta):
        ctx=caso()
        assert not progressi(Utente.query.filter_by(username='parte-a').one().id)
        assert ctx['a01']['rif']=='ACADEMY-A01'
    f=ctx['a01']
    # Percorso operativo normale, non una endpoint di simulazione che assegna punti.
    r=post(c,'/prenotazioni/nuova', **{k:str(v) for k,v in f.items() if k != 'rif'}, rif_canale=f['rif'], stato='preventivo')
    assert r.status_code==302
    with nello_spazio(tenuta):
        p=Prenotazione.query.filter_by(rif_canale=f['rif']).one()
        pid=p.id
    assert post(c,'/academy/parte-a/verifica',codice='A01').status_code==422
    assert post(c,f'/prenotazioni/{pid}',azione='conferma').status_code==302
    assert post(c,'/academy/parte-a/verifica',codice='A01').status_code==302
    assert post(c,'/academy/parte-a/verifica',codice='A01').status_code==302
    with nello_spazio(tenuta):
        uid=Utente.query.filter_by(username='parte-a').one().id
        assert set(progressi(uid))=={'A01'}
        assert Impostazione.leggi('tutor_passo') is None

def test_scenario_logge_preparabile(app):
    from academy_parte_a import caso, prepara
    sp=crea_spazio('Citta A', 'formazione', dati='academy_logge')
    with nello_spazio(sp.id):
        ctx=prepara()
        db.session.commit()
        assert ctx==caso()
        assert Camera.query.count()==24
        assert Prenotazione.query.filter_by(id=ctx['famiglia']).one().persone==3
        assert Prenotazione.query.filter_by(id=ctx['overbooking']).one().camera_id is None

def test_camera_distinta_e_chiusura_non_prematura(app,tenuta):
    from academy_parte_a import caso
    c=accedi(app.test_client(),'parte-a')
    post(c,'/academy/parte-a/prepara')
    with nello_spazio(tenuta):
        d=caso(); fam=Prenotazione.query.filter_by(id=d['famiglia']).one(); p=Prenotazione.query.filter_by(id=d['uscita']).one()
        assert p.camera_id!=fam.camera_id
        h.check_in(fam)
        h.storna_addebito(p,d['errato'],'Errore test')
        h.registra_pagamento(p,h.conto(p)['saldo'])
        h.check_out(p)
        h.no_show(Prenotazione.query.filter_by(id=d['no_show']).one())
        db.session.commit()
    assert post(c,'/oggi/chiusura',giorno=str(INIZIO),conferma='1').status_code==302
    with nello_spazio(tenuta):
        assert oggi_lavoro()==INIZIO

@pytest.mark.parametrize('scenario', ['academy_tenuta', 'academy_logge'])
def test_percorso_intero(app, scenario):
    from academy_parte_a import (caso, progressi, _schedina, _camere, TICKET, BANCO, CAMERA_POS,
                                  AZIENDA, OSPITE, EXTRA, GRUPPO, REFERENTE)
    from models import ManutenzioneLab, ComandaLab, Addebito
    from conti_paganti import crea_conto, assegna_notte, assegna_extra, assegna_saldo, chiudi_conti
    from servizi_h4_h9 import crea_gruppo, collega_gruppo, conferma_gruppo, importa_rooming
    from vita_hotel import in_sospeso
    from cassa_avanzata import totali_metodi
    sp=crea_spazio('Intero A', 'formazione', dati=scenario, admin=('Allievo', 'intero', 'password-test'))
    sid=sp.id
    c=accedi(app.test_client(),'intero')
    t=token(c)
    def submit(url, **data):
        return c.post(url,data={'_csrf':t,**data})
    def verifica(codice, **extra):
        page=c.get('/academy/parte-a')
        assert page.status_code==200, codice
        r=submit('/academy/parte-a/verifica',codice=codice,**extra)
        assert r.status_code==302, (codice,r.status_code,r.data[:4000])
    def p(i):
        return Prenotazione.query.filter_by(id=i).one()
    assert submit('/academy/parte-a/prepara').status_code==302
    with nello_spazio(sid):
        d=caso(); f=d['a01']; g=date.fromisoformat(d['giorno'])
    assert submit('/prenotazioni/nuova', **{k:str(v) for k,v in f.items() if k!='rif'}, rif_canale=f['rif'], stato='confermata').status_code==302
    verifica('A01')
    with nello_spazio(sid):
        x=Prenotazione.query.filter_by(rif_canale=f['rif']).one()
        dal=x.arrivo+timedelta(days=1); al=x.partenza+timedelta(days=1)
        if scenario=='academy_tenuta':
            h.sposta(x,arrivo=dal,scelta_prezzo='mantieni')
        else:
            h.modifica(x,x.tipo_id,x.piano_id,dal,al,x.adulti,x.bambini)
        db.session.commit()
    verifica('A02')
    assert submit('/academy/parte-a/verifica',codice='A03').status_code==422
    with nello_spazio(sid):
        ob=p(d['overbooking'])
        assert min(h.disponibili_per_notte(ob.tipo_id,ob.arrivo,ob.partenza).values())<0
        if scenario=='academy_tenuta':
            cam=next(x for x in _camere(ob.arrivo,ob.partenza) if x.tipo_id!=ob.tipo_id)
            h.sposta(ob,camera_id=cam.id)
        else:
            h.modifica(ob,ob.tipo_id,ob.piano_id,ob.arrivo+timedelta(days=1),ob.partenza+timedelta(days=1),1,0)
        db.session.commit()
    verifica('A03')
    with nello_spazio(sid):
        fam=p(d['famiglia'])
        if not fam.alloggiati:
            _schedina(fam,'Marco','Rossi',date(1985,5,10),'17')
            _schedina(fam,'Giulia','Rossi',date(1987,4,5),'19')
            _schedina(fam,'Leo','Rossi',date(2019,3,8),'19')
        fam.camera.stato='pulita'
        h.check_in(fam)
        db.session.commit()
    verifica('A04')
    assert submit('/academy/parte-a/verifica',codice='A05',risposta='0').status_code==422
    verifica('A05',risposta=str(Decimal(d['tassa'])*6))
    with nello_spazio(sid):
        usc=p(d['uscita'])
        h.storna_addebito(usc,d['errato'],'Addebito duplicato per errore')
        h.registra_pagamento(usc,h.conto(usc)['saldo'],'carta')
        h.check_out(usc)
        cid=usc.camera_id
        db.session.commit()
    verifica('A06')
    with nello_spazio(sid):
        assert p(d['uscita']).camera.stato=='sporca'
    r=c.post(f'/api/camere/{cid}/stato',json={'stato':'pulita' if scenario=='academy_tenuta' else 'ispezionata'},headers={'X-CSRF-Token':t})
    assert r.status_code==200, r.data
    verifica('A07')
    murl='/laboratorio-avanzato/manutenzione'
    assert submit(murl,azione='crea',camera=cid,dal=str(g+timedelta(days=1)),al=str(g+timedelta(days=2)),descrizione=TICKET,assegnatario='Tecnico Demo',priorita='alta',costo='120').status_code==302
    with nello_spazio(sid):
        mid=ManutenzioneLab.query.filter_by(descrizione=TICKET).one().id
    assert submit(murl,azione='chiudi',id=mid,costo='95').status_code==302
    verifica('A08')
    ca='/laboratorio-avanzato/cassa?giorno='+str(g)
    assert submit(ca,azione='apri',giorno=str(g),fondo='100').status_code==302
    pos='/laboratorio-avanzato/pos'
    for mode,desc,prezzo in [('immediato',BANCO,'27.50'),('camera',CAMERA_POS,'30')]:
        assert submit(pos,azione='crea',modalita=mode,prenotazione=d['famiglia'],descrizione_1=desc,quantita_1=1,prezzo_1=prezzo,iva_1=10).status_code==302
        with nello_spazio(sid):
            ident=ComandaLab.query.filter_by(modalita=mode).order_by(ComandaLab.id.desc()).first().id
        assert submit(pos,azione='chiudi',id=ident,metodo='contanti' if scenario=='academy_tenuta' else 'carta').status_code==302
    verifica('A09')
    with nello_spazio(sid):
        usc=p(d['uscita'])
        a=crea_conto(usc.id,AZIENDA); b=crea_conto(usc.id,OSPITE)
        assegna_notte(usc.notti_vendute[0].id,[a.id,b.id],[20000,0])
        extra=Addebito.query.filter_by(prenotazione_id=usc.id,descrizione=EXTRA).one()
        assegna_extra(extra.id,[a.id,b.id],[0,4000])
        tassa=int(Decimal(d['tassa'])*200)
        assegna_saldo(usc.id,[0,tassa],[20000,4000+tassa])
        chiudi_conti(usc.id); db.session.commit()
    verifica('A10')
    with nello_spazio(sid):
        gr=crea_gruppo(GRUPPO,REFERENTE,date.fromisoformat(d['gr_dal']),date.fromisoformat(d['gr_al']),g+timedelta(days=1))
        for ident in d['gruppo']: collega_gruppo(gr.id,ident)
        csv='camera;ospite\n'+'\n'.join(f'{p(i).camera_id};{p(i).ospite.nominativo}' for i in d['gruppo'])
        if scenario=='academy_tenuta':
            conferma_gruppo(gr.id,g); importa_rooming(gr.id,csv)
        else:
            importa_rooming(gr.id,csv); conferma_gruppo(gr.id,g)
        db.session.commit()
    verifica('A11')
    with nello_spazio(sid):
        ar,pa=in_sospeso(g,True)
        for x in ar: h.no_show(x)
        for x in pa:
            saldo=h.conto(x)['saldo']
            if saldo: h.registra_pagamento(x,saldo,'carta','Saldo/Rimborso LAB A12')
            h.check_out(x)
        db.session.commit()
        contato=Decimal(100)+totali_metodi(g)['contanti']
    # A12 richiede cassa quadrata: una chiusura con scarto non deve consumare il giorno.
    submit(ca,azione='chiudi',giorno=str(g),contato=str(contato+1),motivo='Errore di conteggio')
    with nello_spazio(sid):
        assert oggi_lavoro()==g
    assert submit(ca,azione='chiudi',giorno=str(g),contato=str(contato)).status_code==302
    verifica('A12')
    with nello_spazio(sid):
        uid=Utente.query.filter_by(username='intero').one().id
        assert set(progressi(uid))=={f'A{i:02}' for i in range(1,13)}
        assert oggi_lavoro()==g+timedelta(days=1)
        assert Impostazione.leggi('tutor_passo') is None

def test_istruzioni_laboratori_non_contraddittorie(app,tenuta):
    crea_spazio('Formazione storica','formazione',admin=('Allievo storico','storico','password-test'))
    client=accedi(app.test_client(),'storico')
    c=accedi(app.test_client(),'parte-a')
    post(c,'/academy/parte-a/prepara')
    for path,vecchio in [('manutenzione','135 euro di costo consuntivo'),
                        ('pos','Registra due menu da 22 euro'),
                        ('conti','Crea due intestatari fittizi, Azienda Demo e Ospite Demo'),
                        ('gruppi','Alla partenza fai check-out collettivo')]:
        url='/laboratorio-avanzato/'+path
        assert vecchio in client.get(url).data.decode()
        response=c.get(url)
        assert response.status_code==200
        assert vecchio not in response.data.decode(), path
        assert 'Segui Virgilio Academy' in response.data.decode()
