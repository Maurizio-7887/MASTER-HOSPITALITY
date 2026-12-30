"""Parte B — listini, restrizioni e distribuzione: Virgilio verifica i record del PMS."""
from datetime import date,timedelta
from decimal import Decimal
import json
import hotel as h
import listino_academy as la
from academy import academy_attiva,oggi_lavoro
from academy_parte_a import Lezione,progressi as progressi_a,_denaro
from models import (db,CasoAcademyB,ProgressoAcademy,StagioneAcademy,CopiaTariffeAcademy,TipoCamera,
                    PianoTariffario,Canale,Restrizione,TariffaGiorno,Prenotazione,ContrattoAgenziaLab)
from operazioni_h4_h9 import commissione

BASE='Academy B01 Stagione base'
EVENTO='Academy B04 Evento'
COPIA='Academy B05 Replica'
PORTALE='Portale estero LAB B'
AGENZIA='Academy B11 Tour operator'
RIF_OTA='ACADEMY-B09'
RIF_DIR='ACADEMY-B12'
LEZIONI=(
    Lezione('B01','Stagione commerciale','Crea una stagione con intervallo e priorità.'),
    Lezione('B02','Listino per camera e piano','Imposta una tariffa per il solo pernottamento.'),
    Lezione('B03','Piano con colazione','Distingui la tariffa camera dal servizio colazione.'),
    Lezione('B04','Stagioni sovrapposte','Usa una stagione più prioritaria per un evento.'),
    Lezione('B05','Copia tariffe con anteprima','Copia le tariffe su una nuova stagione controllando prima e dopo.'),
    Lezione('B06','Minimo soggiorno e chiusura arrivi','Distingui soggiorno minimo (MLOS) da chiusura arrivi (CTA).'),
    Lezione('B07','Chiusura partenze','Blocca la data di check-out senza chiudere tutte le notti.'),
    Lezione('B08','Stop sale per canale','Chiudi una vendita OTA mantenendo aperto il canale diretto.'),
    Lezione('B09','Prenotazione OTA simulata','Importa una vendita nella data aperta senza duplicarla.'),
    Lezione('B10','Commissione del portale estero','Calcola commissione e ricavo dopo il costo del canale; base per C05.'),
    Lezione('B11','Allotment e release','Riserva una camera a un tour operator e confronta disponibilità fisica e commerciale.'),
    Lezione('B12','Vendita diretta e confronto canali','Registra la vendita sulla data chiusa all’OTA e confronta gli incassi al netto delle commissioni.'),
)
INDICE={l.codice:l for l in LEZIONI}


def fatti(uid):
    return {r.codice:json.loads(r.evidenza) for r in ProgressoAcademy.query.filter_by(utente_id=uid).filter(ProgressoAcademy.codice.in_(tuple(INDICE))).all()}


def caso():
    r=CasoAcademyB.query.first()
    return json.loads(r.dati) if r else None


def disponibile(uid):
    return len(progressi_a(uid))==12


def prepara(uid):
    if not academy_attiva() or not disponibile(uid):
        raise ValueError('Completa prima tutte le lezioni A01–A12.')
    h.blocca_spazio()
    d=caso()
    if d: return d
    ro=PianoTariffario.query.filter_by(codice='RO',attivo=True).first()
    bb=PianoTariffario.query.filter_by(codice='FLEX',attivo=True).first()
    diretto=Canale.query.filter_by(tipo='diretto',attivo=True,commissione_pct=0).first()
    if not (ro and bb and bb.colazione and diretto):
        raise ValueError('Occorrono i piani RO e FLEX con colazione e un canale diretto senza commissione.')
    # Un intervallo futuro libero: non sovrascrivere prezzi, restrizioni o prenotazioni preesistenti.
    g=oggi_lavoro()
    scelta=None
    for i in range(12):
        dal=g+timedelta(days=180+i*28); al=dal+timedelta(days=23)
        for t in TipoCamera.query.filter(TipoCamera.posti_base>=2).order_by(TipoCamera.id):
            if (not h.camere_attive(t.id) or any(x<=0 for x in h.disponibili_per_notte(t.id,dal,al).values()) or
                h.restrizioni(t.id,dal,al) or
                TariffaGiorno.query.filter(TariffaGiorno.tipo_id==t.id,TariffaGiorno.data>=dal,TariffaGiorno.data<al).first() or
                Restrizione.query.filter(Restrizione.data>=dal,Restrizione.data<al,
                     (Restrizione.tipo_id==t.id)|(Restrizione.tipo_id.is_(None))).first() or
                ContrattoAgenziaLab.query.filter(ContrattoAgenziaLab.tipo_id==t.id,
                    ContrattoAgenziaLab.dal<al,ContrattoAgenziaLab.al>dal).first()):
                continue
            scelta=(dal,t);break
        if scelta:break
    if not scelta:
        raise ValueError('Nessuna tipologia con un intervallo libero per i dati del caso B.')
    dal,t=scelta
    if Canale.query.filter_by(nome=PORTALE).first():
        raise ValueError('Il canale sintetico B esiste già senza un caso: verifica lo spazio.')
    ota=Canale(nome=PORTALE,tipo='ota',commissione_pct=15,attivo=True,colore='#4975a4')
    db.session.add(ota);db.session.flush()
    d=dict(giorno=str(g),dal=str(dal),tipo=t.id,ro=ro.id,bb=bb.id,diretto=diretto.id,ota=ota.id,
           colazione=bb.prezzo_colazione,commissione=15)
    la.attiva()
    db.session.add(CasoAcademyB(dati=json.dumps(d,ensure_ascii=False)));db.session.flush()
    return d


def _giorno(d,n=0): return date.fromisoformat(d['dal'])+timedelta(days=n)


def _stagione(nome,d,i,j,priorita):
    x=StagioneAcademy.query.filter_by(nome=nome).first()
    return x if x and (x.dal,x.al,x.priorita)==(_giorno(d,i),_giorno(d,j),priorita) else None


def _prezzo(s,d,piano,atteso):
    r=la.tariffa(s.id,d['tipo'],d[piano]) if s else None
    return bool(r and _denaro(r.prezzo)==_denaro(atteso))


def _q(d,i,j,piano='ro',canale='diretto'):
    return h.preventivo(d['tipo'],d[piano],_giorno(d,i),_giorno(d,j),2,0,canale_id=d[canale])


def _pren(d,rif,i,canale,nome,cognome):
    xs=Prenotazione.query.filter_by(rif_canale=rif,stato='confermata').all()
    p=xs[0] if len(xs)==1 else None
    if not p or (p.tipo_id,p.piano_id,p.canale_id,p.arrivo,p.partenza,p.adulti,p.bambini)!=(d['tipo'],d['ro'],d[canale],_giorno(d,i),_giorno(d,i+1),2,0):
        return None
    if p.ospite.nome!=nome or p.ospite.cognome!=cognome or not p.camera or p.camera.tipo_id!=p.tipo_id or not _denaro(p.importo)==Decimal('120.00'):
        return None
    return p


def valida(codice,d,risposta='',evidenze=None):
    evidenze=evidenze or {}
    s=_stagione(BASE,d,0,7,10); event=_stagione(EVENTO,d,2,3,20)
    clone=_stagione(COPIA,d,10,17,10)
    def esito(ok,msg,**details):
        return bool(ok),'Operazione riscontrata nel PMS.' if ok else msg,{'codice':codice,**details}
    if codice=='B01':
        return esito(s,'Salva la stagione base con nome, date e priorità esatti.',stagione=s.id if s else None)
    if codice=='B02':
        ok=_prezzo(s,d,'ro',120) and _denaro(_q(d,0,1)['totale'])==120
        return esito(ok,'Salva il prezzo RO da 120 € e verifica il preventivo reale.',tariffa='120.00')
    if codice=='B03':
        q=_q(d,0,1,'bb'); col=_denaro(Decimal(str(d['colazione']))*2)
        ok=_prezzo(s,d,'bb',150) and _denaro(q['totale'])==150+col and _denaro(q['notti'][0]['colazione'])==col
        return esito(ok,'Imposta 150 € per FLEX e verifica che la colazione di 2 adulti sia aggiunta.',totale=q['totale'])
    if codice=='B04':
        q=_q(d,1,5)
        ok=_prezzo(event,d,'ro',180) and _prezzo(s,d,'ro',120) and [round(x['prezzo'],2) for x in q['notti']]==[120,180,180,120]
        return esito(ok,'La stagione evento deve vincere solo nelle due notti di sovrapposizione (120, 180, 180, 120 €).',notti=q['notti'])
    if codice=='B05':
        copia=CopiaTariffeAcademy.query.filter_by(origine_id=s.id,destinazione_id=clone.id).order_by(CopiaTariffeAcademy.id.desc()).first() if s and clone else None
        righe=json.loads(copia.snapshot)['righe'] if copia else []
        ok=copia and _prezzo(clone,d,'ro',120) and _prezzo(clone,d,'bb',150) and {(r['tipo_id'],r['piano_id'],r['dopo']) for r in righe}.issuperset({(d['tipo'],d['ro'],'120.00'),(d['tipo'],d['bb'],'150.00')}) and _denaro(_q(d,10,11)['totale'])==120
        return esito(ok,'Crea la stagione replica, genera e conferma l’anteprima di copia: non basta inserire manualmente i prezzi.',copia_id=copia.id if copia else None)
    if codice=='B06':
        q1,q2=_q(d,0,1),_q(d,0,2); q3=_q(d,1,2)
        ok=any('soggiorno minimo 2 notti' in x for x in q1['restrizioni']) and not q2['restrizioni'] and any('arrivi chiusi' in x for x in q3['restrizioni'])
        return esito(ok,'Il primo arrivo deve richiedere 2 notti e il secondo giorno deve vietare gli arrivi, ma non il soggiorno già iniziato.')
    if codice=='B07':
        ok=any('partenze chiuse' in x for x in _q(d,2,4)['restrizioni']) and not _q(d,2,5)['restrizioni']
        return esito(ok,'Il check-out nel giorno indicato deve risultare chiuso; il soggiorno prolungato di una notte deve essere vendibile.')
    if codice=='B08':
        from channel_manager import snapshot
        q1,q2=_q(d,6,7,canale='ota'),_q(d,6,7)
        ari=next((x for x in snapshot(_giorno(d,6),1,canale_id=d['ota'],piano_id=d['ro']) if x['tipo_id']==d['tipo']),{})
        ok=any('stop sale sul canale' in x for x in q1['restrizioni']) and not q2['restrizioni'] and ari.get('stop_sell')
        return esito(ok,'Chiudi la vendita esclusivamente sul portale estero: il preventivo diretto deve restare aperto e ARI OTA in STOP SELL.')
    if codice=='B09':
        p=_pren(d,RIF_OTA,5,'ota','Sara','Demo OTA')
        return esito(p and 'Importata dal Channel Manager simulato' in (p.note or ''),'Importa dal Channel Manager la prenotazione sintetica B09, senza duplicati.',prenotazione_id=p.id if p else None)
    if codice=='B10':
        p=_pren(d,RIF_OTA,5,'ota','Sara','Demo OTA')
        if not p:return esito(False,'La prenotazione B09 deve essere ancora confermata e coerente.')
        lordo=_denaro(p.importo); pct=Decimal(str(p.canale.commissione_pct)); costo=commissione(lordo,pct)
        return esito(p.id==evidenze.get('B09',{}).get('prenotazione_id') and pct==15 and _denaro(risposta)==costo,
                     'Calcola il 15% sul soggiorno lordo della prenotazione B09, senza tassa di soggiorno.',
                     prenotazione_id=p.id,canale_id=p.canale_id,portale=p.canale.nome,base=str(lordo),
                     commissione_pct=str(pct),commissione=str(costo),netto=str(lordo-costo))
    if codice=='B11':
        from servizi_h4_h9 import disponibilita_diretta
        xs=ContrattoAgenziaLab.query.filter_by(agenzia=AGENZIA,tipo_id=d['tipo'],dal=_giorno(d,20),al=_giorno(d,22),quota=1,release=7,commissione_pct=10).all()
        r=disponibilita_diretta(d['tipo'],_giorno(d,20),_giorno(d,22),oggi_lavoro())
        ok=len(xs)==1 and all(x['riservate']==1 and x['fisiche']==x['vendibili']+1 for x in r.values())
        return esito(ok,'Crea il contratto con quota 1, release 7, commissione 10%; la vendita diretta deve perdere una camera per notte.',contratto_id=xs[0].id if len(xs)==1 else None)
    if codice=='B12':
        p=_pren(d,RIF_DIR,6,'diretto','Luca','Demo Diretto')
        o=_pren(d,RIF_OTA,5,'ota','Sara','Demo OTA')
        if not p or not o:return esito(False,'Registra la vendita diretta B12 e mantieni confermata la vendita OTA B09.')
        delta=_denaro(p.importo)-commissione(p.importo,p.canale.commissione_pct)-(_denaro(o.importo)-commissione(o.importo,o.canale.commissione_pct))
        ok=bool(p.canale.commissione_pct==0 and evidenze.get('B10',{}).get('prenotazione_id')==o.id and _denaro(risposta)==delta and
                any('stop sale sul canale' in x for x in _q(d,6,7,canale='ota')['restrizioni']))
        return esito(ok,'Verifica il ricavo dopo il costo del canale e scrivi la differenza diretto meno OTA, in euro.',diretta_id=p.id,ota_id=o.id,differenza=str(delta))
    return esito(False,'Lezione non disponibile.')


def verifica(uid,codice,risposta=''):
    if not academy_attiva() or not disponibile(uid):
        return 409,'Completa prima la Parte A.'
    h.blocca_spazio()
    d=caso(); xs=fatti(uid)
    if not d or not la.attivo(): return 409,'Prepara il caso B.'
    if codice in xs: return 200,'Lezione già verificata.'
    l=next((x for x in LEZIONI if x.codice not in xs),None)
    if not l or codice!=l.codice:return 409,'Completa prima la lezione corrente.'
    ok,msg,prove=valida(codice,d,risposta,xs)
    if not ok:return 422,msg
    db.session.add(ProgressoAcademy(utente_id=uid,codice=codice,giorno=oggi_lavoro(),evidenza=json.dumps(prove,ensure_ascii=False)))
    db.session.flush()
    return 200,msg


def guida(uid):
    from flask import url_for
    d=caso(); xs=fatti(uid); l=next((x for x in LEZIONI if x.codice not in xs),None)
    r=dict(parte='B',verifica_endpoint='academy_b.verifica_lezione',lezione=l,fatti=xs,codici=LEZIONI,
           pronto=bool(d) and la.attivo(),sbloccata=disponibile(uid),passi=[],link=[],risposta=False,pending=[])
    if not r['pronto'] or not l:return r
    t=TipoCamera.query.filter_by(id=d['tipo']).first()
    ro=PianoTariffario.query.filter_by(id=d['ro']).first()
    bb=PianoTariffario.query.filter_by(id=d['bb']).first()
    diretto=Canale.query.filter_by(id=d['diretto']).first()
    def f(i):return _giorno(d,i).strftime('%d/%m/%Y')
    def para(*p):r['passi'].extend(p)
    def link(label,endpoint='academy_b.listino',**kwargs): r['link'].append((label,url_for(endpoint,**kwargs)))
    def stagione(nome,i,j,priorita):
        para(f'Nome esatto: {nome}; Dal {f(i)}, Al (compreso) {f(j)}; priorità {priorita}.')
    if l.codice=='B01':
        stagione(BASE,0,7,10)
        para('Apri Listino e salva la stagione. Un numero più alto indica precedenza maggiore. La stagione da sola non cambia nessun prezzo.')
    elif l.codice=='B02':
        para(f'In Tariffe seleziona {BASE}, tipologia {t.nome} (ID {t.id}), piano {ro.nome} ({ro.codice}). Tariffa camera per notte 120,00 €, IVA inclusa, per 2 adulti.',
             f'Controlla un preventivo per {f(0)}–{f(1)}: 120 €, imposta di soggiorno esclusa.')
        link('Preventivo RO','front.nuova',tipo_id=t.id,piano_id=ro.id,canale_id=diretto.id,arrivo=str(_giorno(d,0)),partenza=str(_giorno(d,1)),adulti=2)
    elif l.codice=='B03':
        col=Decimal(str(d['colazione']))
        para(f'Seleziona {BASE}, {t.nome}, piano {bb.nome} ({bb.codice}). Tariffa camera 150,00 €; la colazione aggiunge {col:.2f} € per persona a notte.',
             f'Preventivo per {f(0)}–{f(1)}, 2 adulti: totale {150+2*col:.2f} €, colazione inclusa nel totale, imposta a parte. Non inserire la colazione due volte.')
        link('Preventivo FLEX','front.nuova',tipo_id=t.id,piano_id=bb.id,canale_id=diretto.id,arrivo=str(_giorno(d,0)),partenza=str(_giorno(d,1)),adulti=2)
    elif l.codice=='B04':
        stagione(EVENTO,2,3,20)
        para(f'Salva la tariffa RO {t.nome}: 180,00 €. Controlla soggiorno dal {f(1)} al {f(5)}: 120 + 180 + 180 + 120 = 600 €. La priorità 20 prevale su 10 nei giorni con tariffa specifica.')
        link('Controlla quattro notti','front.nuova',tipo_id=t.id,piano_id=ro.id,canale_id=diretto.id,arrivo=str(_giorno(d,1)),partenza=str(_giorno(d,5)),adulti=2)
    elif l.codice=='B05':
        stagione(COPIA,10,17,10)
        para(f'In Copia tariffa imposta origine {BASE} e destinazione {COPIA}. Genera anteprima: controlla RO 120 € e FLEX 150 € per {t.nome}. Conferma copia; le altre tariffe non vengono cancellate.')
    elif l.codice=='B06':
        para(f'In Regole vendita, tipologia {t.nome}, data {f(0)}, minimo 2 notti; lascia arrivo e vendita aperti. Salva.',
             f'Seconda regola: {f(1)}, minimo 1, chiudi solo gli arrivi. Salva. Un soggiorno già iniziato il {f(0)} può occupare anche il giorno successivo.')
    elif l.codice=='B07':
        para(f'In Chiusura partenze, tipologia {t.nome}, data {f(4)}, imposta Chiusa. Una prenotazione con arrivo {f(2)} e check-out {f(4)} è bloccata; fino al {f(5)} è permessa. Non chiudere la notte del {f(4)}.')
    elif l.codice=='B08':
        para(f'In Stop sale canale, tipologia {t.nome}, canale {PORTALE}, notte {f(6)}, stato Chiuso. Lascia aperto il diretto {diretto.nome}.',
             'Nel Channel Manager seleziona il portale e il piano RO: la vendita deve risultare STOP SELL solo su quel portale.')
        link('ARI per il portale','channel.pagina',da=str(_giorno(d,6)),canale_id=d['ota'],piano_id=d['ro'])
    elif l.codice=='B09':
        para(f'Importa dal Channel Manager: {PORTALE}, tipologia {t.nome}, RO, arrivo {f(5)}, partenza {f(6)}, 2 adulti senza bambini, Sara Demo OTA, riferimento {RIF_OTA}. Totale soggiorno 120 €.',
             'Premi Importa prenotazione. Ripeti lo stesso riferimento: deve comparire Evento già elaborato senza una seconda prenotazione. Nessun invio al portale.')
        link('Importa OTA precompilata','channel.pagina',canale_id=d['ota'],tipo_id=d['tipo'],piano_id=d['ro'],arrivo=str(_giorno(d,5)),partenza=str(_giorno(d,6)),riferimento=RIF_OTA,nome='Sara',cognome='Demo OTA')
    elif l.codice=='B10':
        para(f'Prenotazione {RIF_OTA}, portale sintetico estero {PORTALE}, valore soggiorno lordo 120,00 €, commissione 15%; escludi tassa di soggiorno. Calcola commissione = 120 × 15% e netto commerciale = 120 − commissione.',
             'Inserisci la sola commissione in euro. La verifica salva la base, il costo e il collegamento alla prenotazione per la simulazione TD17 C05. Non è un documento fiscale.')
        r.update(risposta=True,etichetta_risposta='Commissione in euro')
        link('Prenotazioni OTA','front.prenotazioni',q=RIF_OTA)
    elif l.codice=='B11':
        para(f'Nel laboratorio Agenzie crea il contratto {AGENZIA}; tipologia {t.nome} (ID {t.id}); dal {f(20)} al {f(22)} (escluso); quota 1 camera; release 7 giorni; commissione 10%.',
             'Non creare ancora una vendita agenzia: confronta le disponibilità fisiche e vendibili direttamente. Fino alla release una camera per notte è riservata.')
        link('Contratto agenzia','laboratorio_avanzato.agenzie')
    elif l.codice=='B12':
        para(f'Registra una vendita diretta confermata: Luca Demo Diretto, email academy-b12@example.invalid, 2 adulti, {t.nome}, RO, {diretto.nome}, riferimento {RIF_DIR}, arrivo {f(6)}, partenza {f(7)}; 120 € e commissione 0%. Non incassare caparra.',
             'L’OTA è chiusa su questa notte ma la vendita diretta è aperta. Confronta la vendita con B09: ricavo dopo commissioni diretto meno ricavo dopo commissioni OTA. Scrivi la differenza in euro.')
        link('Nuova diretta precompilata','front.nuova',nome='Luca',cognome='Demo Diretto',email='academy-b12@example.invalid',tipo_id=t.id,piano_id=ro.id,canale_id=diretto.id,adulti=2,bambini=0,arrivo=str(_giorno(d,6)),partenza=str(_giorno(d,7)),rif_canale=RIF_DIR,stato='confermata')
        r.update(risposta=True,etichetta_risposta='Differenza di ricavo dopo commissione (€)')
    if l.codice in ('B01','B02','B03','B04','B05','B06','B07','B08'):
        link('Apri listino e regole')
    return r
