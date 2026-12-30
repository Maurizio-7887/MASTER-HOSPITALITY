"""Regressioni PMS Academy B: prezzi reali, restrizioni e copia transazionale."""
from datetime import date,timedelta
from decimal import Decimal
import pytest
import hotel as h
from models import db, TipoCamera, PianoTariffario, Canale, Ospite, Prenotazione, TariffaGiorno, Impostazione
from spazi import nello_spazio
from piattaforma import crea_spazio
from academy import INIZIO
from conftest import accedi

D=INIZIO+timedelta(days=200)

@pytest.fixture
def lab(app):
    s=crea_spazio('Parte B','formazione',dati='academy_tenuta',admin=('Allievo B','allievo-b','password-test'))
    return s.id

def selezione():
    t=TipoCamera.query.filter(TipoCamera.posti_base>=2).order_by(TipoCamera.id).first()
    ro=PianoTariffario.query.filter_by(codice='RO').one()
    bb=PianoTariffario.query.filter_by(codice='FLEX').one()
    diretto=Canale.query.filter_by(tipo='diretto').first()
    ota=Canale.query.filter_by(tipo='ota').first()
    return t,ro,bb,diretto,ota

def test_prezzo_priorita_fallback_e_override(app,lab):
    import listino_academy as la
    with nello_spazio(lab):
        t,ro,bb,_,_=selezione()
        legacy=h.preventivo(t.id,ro.id,D,D+timedelta(days=1),2)['totale']
        assert not la.attivo()
        la.attiva()
        b=la.salva_stagione('Base',D,D+timedelta(days=7),10)
        la.salva_tariffa(b.id,t.id,ro.id,'120')
        la.salva_tariffa(b.id,t.id,bb.id,'150')
        a=la.salva_stagione('Evento',D+timedelta(days=2),D+timedelta(days=3),20)
        la.salva_tariffa(a.id,t.id,ro.id,'180')
        with pytest.raises(ValueError): la.salva_stagione('Ambigua',D,D+timedelta(days=2),10)
        assert h.preventivo(t.id,ro.id,D,D+timedelta(days=4),2)['totale']==600
        assert h.preventivo(t.id,bb.id,D+timedelta(days=2),D+timedelta(days=3),2)['totale']==150+2*bb.prezzo_colazione
        assert h.preventivo(t.id,ro.id,D+timedelta(days=8),D+timedelta(days=9),2)['totale']==h.prezzo_camera(t,D+timedelta(days=8))*(1+ro.variazione_pct/100)
        Impostazione.scrivi(la.FLAG,'0')
        assert h.preventivo(t.id,ro.id,D,D+timedelta(days=1),2)['totale']==legacy
        la.attiva()
        db.session.add(TariffaGiorno(tipo_id=t.id,data=D,prezzo=200,origine='manuale'));db.session.flush()
        assert h.preventivo(t.id,ro.id,D,D+timedelta(days=1),2)['totale']==round(200*(1+ro.variazione_pct/100),2)
        db.session.commit()

def test_stop_canale_ctd_e_operazioni(app,lab):
    import listino_academy as la
    from channel_manager import snapshot
    with nello_spazio(lab):
        t,ro,bb,diretto,ota=selezione()
        la.attiva()
        o=Ospite(nome='Demo',cognome='B',email='b@example.invalid');db.session.add(o)
        p=h.crea_prenotazione(o,t.id,ro.id,ota.id,D,D+timedelta(days=1),2,stato='preventivo')
        la.salva_stop(t.id,ota.id,D,True)
        assert h.preventivo(t.id,ro.id,D,D+timedelta(days=1),2,canale_id=ota.id)['restrizioni']
        assert not h.preventivo(t.id,ro.id,D,D+timedelta(days=1),2,canale_id=diretto.id)['restrizioni']
        with pytest.raises(h.Errore,match='canale'): h.conferma(p)
        with pytest.raises(h.Errore,match='canale'): h.crea_prenotazione(o,t.id,ro.id,ota.id,D,D+timedelta(days=1),2)
        p2=h.crea_prenotazione(o,t.id,ro.id,diretto.id,D,D+timedelta(days=1),2)
        la.salva_partenza(t.id,D+timedelta(days=2),True)
        with pytest.raises(h.Errore,match='partenze'): h.modifica(p2,t.id,ro.id,D,D+timedelta(days=2),2,0)
        assert not h.restrizioni(t.id,D,D+timedelta(days=3),canale_id=diretto.id)
        assert h.restrizioni(t.id,D,D+timedelta(days=2),canale_id=diretto.id)
        assert not h.restrizioni(t.id,D+timedelta(days=1),D+timedelta(days=2),solo_stop_sale=True,canale_id=ota.id)
        rr=next(x for x in snapshot(D,1,canale_id=ota.id,piano_id=ro.id) if x['tipo_id']==t.id)
        assert rr['stop_sell']
        rr=next(x for x in snapshot(D,1,canale_id=diretto.id,piano_id=ro.id) if x['tipo_id']==t.id)
        assert not rr['stop_sell']
        assert next(x for x in snapshot(D+timedelta(days=2),1,canale_id=diretto.id,piano_id=ro.id) if x['tipo_id']==t.id)['chiuso_partenza']

def test_copia_anteprima_stale_e_isolamento(app,lab):
    import listino_academy as la
    other=crea_spazio('Seconda','formazione',dati='academy_logge').id
    with nello_spazio(lab):
        t,ro,bb,_,_=selezione()
        la.attiva()
        a=la.salva_stagione('Fonte',D,D,10)
        b=la.salva_stagione('Dest',D+timedelta(days=1),D+timedelta(days=1),10)
        la.salva_tariffa(a.id,t.id,ro.id,120)
        la.salva_tariffa(b.id,t.id,ro.id,99)
        ante=la.anteprima_copia(a.id,b.id)
        assert ante['righe'][0]['prima']=='99.00' and ante['righe'][0]['dopo']=='120.00'
        assert la.tariffa(b.id,t.id,ro.id).prezzo==Decimal('99')
        la.salva_tariffa(b.id,t.id,ro.id,101)
        with pytest.raises(ValueError): la.applica_copia(ante['token'])
        ante=la.anteprima_copia(a.id,b.id)
        log=la.applica_copia(ante['token']); db.session.commit()
        assert log.id and la.tariffa(b.id,t.id,ro.id).prezzo==Decimal('120')
        with pytest.raises(ValueError): la.applica_copia(ante['token'])
        token=ante['token']
    with nello_spazio(other):
        assert not la.attivo()
        la.attiva()
        with pytest.raises(ValueError): la.applica_copia(token)

def test_accesso_b_protetto(app,lab,client):
    assert client.get('/academy/parte-b').status_code==403
    c=accedi(app.test_client(),'allievo-b')
    assert c.get('/academy/parte-b').status_code==200
    c.get('/password')
    with c.session_transaction() as s: t=s['_csrf']
    assert c.post('/academy/parte-b/prepara',data={'_csrf':t}).status_code==409
    assert c.get('/academy/listino').status_code==403


@pytest.mark.parametrize('scenario',['academy_tenuta','academy_logge'])
def test_tutte_lezioni_b(app,scenario):
    from academy_parte_b import (caso,fatti,BASE,EVENTO,COPIA,AGENZIA,RIF_OTA,RIF_DIR,PORTALE)
    from academy_parte_a import progressi as progressi_a
    from models import Utente,ProgressoAcademy,StagioneAcademy,ContrattoAgenziaLab,CopiaTariffeAcademy
    from academy import oggi_lavoro
    import listino_academy as la
    sp=crea_spazio('Intero B','formazione',dati=scenario,admin=('Allievo B','intero-b','password-test'))
    sid=sp.id
    # Prerequisito A collaudato dal test end-to-end del Blocco 3; qui si prepara solo il progresso.
    with nello_spazio(sid):
        uid=Utente.query.filter_by(username='intero-b').one().id
        for i in range(1,13):
            db.session.add(ProgressoAcademy(utente_id=uid,codice=f'A{i:02}',giorno=INIZIO,evidenza='{}'))
        db.session.commit()
    c=accedi(app.test_client(),'intero-b')
    assert c.get('/academy/parte-b').status_code==200
    with c.session_transaction() as session: token=session['_csrf']
    def post(url,**d):
        return c.post(url,data={'_csrf':token,**d})
    def verifica(codice,**dati):
        assert c.get('/academy/parte-b').status_code==200
        r=post('/academy/parte-b/verifica',codice=codice,**dati)
        assert r.status_code==302,(codice,r.status_code,r.data[:5000])
    def salva(azione,**d):
        r=post('/academy/listino',azione=azione,**d)
        assert r.status_code==302,(azione,r.status_code,r.data[:2000])
    assert c.post('/academy/parte-b/prepara',data={}).status_code==403
    assert post('/academy/parte-b/prepara').status_code==302
    with nello_spazio(sid):
        d=caso();assert la.attivo()
        ids=(Canale.query.count(),Prenotazione.query.count())
    assert post('/academy/parte-b/prepara').status_code==302
    with nello_spazio(sid):
        assert ids==(Canale.query.count(),Prenotazione.query.count())
        assert caso()==d
    g=lambda n: str(date.fromisoformat(d['dal'])+timedelta(days=n))
    assert post('/academy/parte-b/verifica',codice='B02').status_code==409
    assert post('/academy/parte-b/verifica',codice='B01').status_code==422
    salva('stagione',nome=BASE,dal=g(0),al=g(7),priorita=10)
    verifica('B01')
    with nello_spazio(sid): s=StagioneAcademy.query.filter_by(nome=BASE).one().id
    assert b'B02' in c.get('/academy/listino').data
    salva('tariffa',stagione_id=s,tipo_id=d['tipo'],piano_id=d['ro'],prezzo='120')
    verifica('B02')
    salva('tariffa',stagione_id=s,tipo_id=d['tipo'],piano_id=d['bb'],prezzo='150')
    verifica('B03')
    salva('stagione',nome=EVENTO,dal=g(2),al=g(3),priorita=20)
    with nello_spazio(sid): evento=StagioneAcademy.query.filter_by(nome=EVENTO).one().id
    salva('tariffa',stagione_id=evento,tipo_id=d['tipo'],piano_id=d['ro'],prezzo='180')
    verifica('B04')
    salva('stagione',nome=COPIA,dal=g(10),al=g(17),priorita=10)
    with nello_spazio(sid): copia=StagioneAcademy.query.filter_by(nome=COPIA).one().id
    assert post('/academy/parte-b/verifica',codice='B05').status_code==422
    from html import unescape
    import re
    r=post('/academy/listino',azione='anteprima',origine=s,destinazione=copia)
    assert r.status_code==200 and b'Conferma anteprima copia' in r.data
    t=unescape(re.search(r'name="token" value="([^"]+)"',r.data.decode()).group(1))
    with nello_spazio(sid): assert CopiaTariffeAcademy.query.count()==0 and la.tariffa(copia,d['tipo'],d['ro']) is None
    salva('copia',token=t)
    verifica('B05')
    salva('regola',tipo_id=d['tipo'],data=g(0),min_notti=2)
    salva('regola',tipo_id=d['tipo'],data=g(1),min_notti=1,chiuso_arrivo='1')
    verifica('B06')
    salva('partenza',tipo_id=d['tipo'],data=g(4),chiusa='1')
    verifica('B07')
    salva('stop',tipo_id=d['tipo'],canale_id=d['ota'],data=g(6),chiuso='1')
    verifica('B08')
    # Controllo effettivo sul normale endpoint di importazione OTA, non sul form del tutor.
    body=dict(canale_id=d['ota'],tipo_id=d['tipo'],piano_id=d['ro'],arrivo=g(6),partenza=g(7),adulti=2,bambini=0,
              riferimento=RIF_OTA,cognome='Demo OTA',nome='Sara')
    r=c.post('/api/channel-manager/prenotazione',json=body)
    assert r.status_code==400 and 'canale' in r.json['error']
    body.update(arrivo=g(5),partenza=g(6))
    r=c.post('/api/channel-manager/prenotazione',json=body)
    assert r.status_code==201,r.json
    ident=r.json['id']
    assert c.post('/api/channel-manager/prenotazione',json=body).json['duplicato']
    verifica('B09')
    assert post('/academy/parte-b/verifica',codice='B10',risposta='0').status_code==422
    verifica('B10',risposta='18,00')
    with nello_spazio(sid):
        ev=fatti(uid)['B10']
        assert ev['prenotazione_id']==ident and ev['commissione']=='18.00' and ev['portale']==PORTALE
    assert 'quota 3 camere' not in c.get('/laboratorio-avanzato/agenzie').data.decode()
    r=post('/laboratorio-avanzato/agenzie',azione='crea',agenzia=AGENZIA,tipo=d['tipo'],dal=g(20),al=g(22),quota=1,release=7,pct=10)
    assert r.status_code==302,r.data[:1500]
    verifica('B11')
    r=post('/prenotazioni/nuova',nome='Luca',cognome='Demo Diretto',email='academy-b12@example.invalid',tipo_id=d['tipo'],piano_id=d['ro'],canale_id=d['diretto'],adulti=2,bambini=0,arrivo=g(6),partenza=g(7),rif_canale=RIF_DIR,stato='confermata')
    assert r.status_code==302
    verifica('B12',risposta='18.00')
    verifica('B12',risposta='18.00')
    with nello_spazio(sid):
        assert len(fatti(uid))==12 and len(progressi_a(uid))==12
        assert ProgressoAcademy.query.count()==24
        assert Impostazione.leggi('tutor_passo') is None
        assert Impostazione.leggi('corso_ota_importazioni') is None
        assert oggi_lavoro()==INIZIO
