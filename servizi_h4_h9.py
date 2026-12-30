"""Servizi dei laboratori: il chiamante gestisce commit e rollback."""
from academy import oggi_lavoro
import json
from datetime import datetime
from models import (db, GruppoLab, GruppoPrenotazioneLab, ContrattoAgenziaLab,
    ManutenzioneLab, ComandaLab, ProfiloOspiteLab, ExportIstatLab,
    Prenotazione, Camera, TipoCamera, Ospite)
from spazi import spazio_corrente
from hotel import blocca_spazio
from operazioni_h4_h9 import (intervallo, denaro, commissione, totale_pos,
    conflitti_manutenzione, statistiche_giornaliere)
import csv
import io

def trova(modello, ident):
    x=modello.query.filter_by(id=ident,spazio_id=spazio_corrente()).first()
    if x is None:
        raise ValueError("Record non disponibile nello spazio corrente.")
    return x

def salva(x):
    db.session.add(x)
    db.session.flush()
    return x

def testo(v, limite=120):
    v=(v or "").strip()
    if not v or len(v)>limite:
        raise ValueError("Testo obbligatorio o troppo lungo.")
    return v

def crea_gruppo(nome,referente,arrivo,partenza,opzione):
    blocca_spazio()
    intervallo(arrivo,partenza)
    if opzione is None or opzione>arrivo:
        raise ValueError("Scadenza opzione non valida.")
    return salva(GruppoLab(nome=testo(nome),referente=testo(referente),
        arrivo=arrivo,partenza=partenza,opzione_fino=opzione))

def collega_gruppo(gruppo_id,prenotazione_id):
    blocca_spazio()
    g=trova(GruppoLab,gruppo_id)
    p=trova(Prenotazione,prenotazione_id)
    if g.stato!="opzione" or p.stato!="confermata" or p.arrivo!=g.arrivo or p.partenza!=g.partenza or not p.camera_id:
        raise ValueError("Serve una prenotazione confermata, con camera e date coincidenti.")
    old=GruppoPrenotazioneLab.query.filter_by(prenotazione_id=p.id).first()
    if old:
        if old.gruppo_id!=g.id:
            raise ValueError("Prenotazione già collegata a un altro gruppo.")
        return old
    return salva(GruppoPrenotazioneLab(gruppo_id=g.id,prenotazione_id=p.id))

def conferma_gruppo(gruppo_id,oggi):
    blocca_spazio()
    g=trova(GruppoLab,gruppo_id)
    if g.stato=="confermato":
        return g
    links=GruppoPrenotazioneLab.query.filter_by(gruppo_id=g.id).all()
    if g.stato!="opzione" or oggi>g.opzione_fino or not links:
        raise ValueError("Opzione scaduta o gruppo senza prenotazioni.")
    ps=[trova(Prenotazione,l.prenotazione_id) for l in links]
    if any(p.stato!="confermata" or not p.camera_id or p.arrivo!=g.arrivo or p.partenza!=g.partenza for p in ps) or len({p.camera_id for p in ps})!=len(ps):
        raise ValueError("Prenotazioni del gruppo incoerenti.")
    g.stato="confermato"
    return g

def crea_contratto(agenzia,tipo_id,dal,al,quota,release,pct):
    blocca_spazio()
    trova(TipoCamera,tipo_id)
    intervallo(dal,al)
    if type(quota) is not int or quota<1 or type(release) is not int or not 0<=release<=365:
        raise ValueError("Quota o release non valida.")
    commissione(100,pct)
    from hotel import camere_attive
    nome=testo(agenzia)
    capacita=len(camere_attive(tipo_id))
    esistenti=ContrattoAgenziaLab.query.filter(
        ContrattoAgenziaLab.tipo_id==tipo_id,
        ContrattoAgenziaLab.dal<al,ContrattoAgenziaLab.al>dal).all()
    for d in intervallo(dal,al):
        attivi=[x for x in esistenti if x.dal<=d<x.al]
        if any(x.agenzia.strip().casefold()==nome.casefold() for x in attivi):
            raise ValueError("Contratto sovrapposto per la stessa agenzia e tipologia.")
        if quota+sum(x.quota for x in attivi)>capacita:
            raise ValueError("Contingenti contrattuali superiori alla capacità della tipologia.")
    return salva(ContrattoAgenziaLab(agenzia=testo(agenzia),tipo_id=tipo_id,
        dal=dal,al=al,quota=quota,release=release,commissione_pct=pct))

def crea_manutenzione(camera_id,dal,al,descrizione,assegnatario,priorita,costo):
    blocca_spazio()
    trova(Camera,camera_id)
    intervallo(dal,al)
    if priorita not in ("bassa","media","alta"):
        raise ValueError("Priorità non valida.")
    ps=Prenotazione.query.filter_by(camera_id=camera_id).all()
    conflitti=conflitti_manutenzione(dal,al,[dict(id=p.id,stato=p.stato,arrivo=p.arrivo,partenza=p.partenza) for p in ps])
    m=salva(ManutenzioneLab(camera_id=camera_id,dal=dal,al=al,
        descrizione=testo(descrizione,500),assegnatario=testo(assegnatario),priorita=priorita,costo=denaro(costo)))
    return m,conflitti

def crea_comanda(righe,modalita,prenotazione_id=None):
    blocca_spazio()
    if modalita=="camera":
        p=trova(Prenotazione,prenotazione_id)
        if p.stato!="in_casa":
            raise ValueError("Ospite non presente.")
    elif modalita!="immediato" or prenotazione_id is not None:
        raise ValueError("Modalità incoerente.")
    r=totale_pos(righe)
    return salva(ComandaLab(righe_json=json.dumps(righe,default=str),totale=r["lordo"],
        modalita=modalita,prenotazione_id=prenotazione_id))

def aggiorna_profilo(ospite_id,preferenze,consenso):
    blocca_spazio()
    trova(Ospite,ospite_id)
    if type(consenso) is not bool or preferenze not in ("","camera silenziosa","piano alto","letto matrimoniale","letti separati"):
        raise ValueError("Preferenza o consenso non valido.")
    p=ProfiloOspiteLab.query.filter_by(ospite_id=ospite_id).first()
    if not p:
        p=ProfiloOspiteLab(ospite_id=ospite_id)
        db.session.add(p)
    if p.consenso_marketing!=consenso:
        p.consenso_il=datetime.utcnow()
    p.consenso_marketing=consenso
    p.preferenze=preferenze
    db.session.flush()
    return p

def archivia_statistiche(dal,al,capacita,presenze):
    blocca_spazio()
    righe=statistiche_giornaliere(dal,al,capacita,presenze)
    out=io.StringIO()
    w=csv.DictWriter(out,fieldnames=["giorno","disponibili","occupate","italiani","stranieri"],delimiter=";")
    w.writeheader()
    w.writerows(righe)
    return salva(ExportIstatLab(dal=dal,al=al,contenuto_csv=out.getvalue()))


def chiudi_comanda(ident,metodo=None):
    from hotel import aggiungi_addebito
    blocca_spazio()
    c=trova(ComandaLab,ident)
    if c.stato=="chiusa":
        return c
    if c.stato!="aperta":
        raise ValueError("Comanda non aperta.")
    righe=json.loads(c.righe_json)
    if totale_pos(righe)["lordo"]!=c.totale:
        raise ValueError("Comanda non quadrata.")
    if c.modalita=="camera":
        p=trova(Prenotazione,c.prenotazione_id)
        if p.stato!="in_casa":
            raise ValueError("Ospite non presente.")
        for i,r in enumerate(righe,1):
            aggiungi_addebito(p,f"POS LAB {c.id}/{i} "+testo(r.get("descrizione"),80),
                float(denaro(r["prezzo"])),r["quantita"],reparto="ristorante",iva=float(r["iva"]))
    if c.modalita=="immediato":
        registra_movimento_pos(c,metodo,"incasso")
    c.stato="chiusa"
    db.session.flush()
    return c

def storna_comanda(ident,motivo):
    from hotel import aggiungi_addebito, spazio_formazione, storna_addebito
    from models import Addebito
    blocca_spazio()
    c=trova(ComandaLab,ident)
    if c.stato=="stornata":
        return c
    if c.stato!="chiusa":
        raise ValueError("Chiudere prima la comanda.")
    motivo=testo(motivo,500)
    if spazio_formazione() and not motivo:
        raise ValueError("Indica il motivo dello storno.")
    if c.modalita=="camera":
        p=trova(Prenotazione,c.prenotazione_id)
        if p.stato!="in_casa":
            raise ValueError("Storno camera consentito soltanto durante il soggiorno.")
        for i,r in enumerate(json.loads(c.righe_json),1):
            if spazio_formazione():
                descrizione = f"POS LAB {c.id}/{i} "+testo(r.get("descrizione"),80)
                a = Addebito.query.filter_by(prenotazione_id=p.id, descrizione=descrizione).one_or_none()
                if not a:
                    raise ValueError("Riga originale POS non disponibile: controlla il conto.")
                storna_addebito(p, a.id, motivo, da_pos=True)
            else:
                aggiungi_addebito(p,f"STORNO POS LAB {c.id}/{i}",-float(denaro(r["prezzo"])),
                    r["quantita"],reparto="ristorante",iva=float(r["iva"]))
    if c.modalita=="immediato":
        from models import MovimentoPosLab
        originale=MovimentoPosLab.query.filter_by(comanda_id=c.id,tipo="incasso").first()
        if not originale:
            raise ValueError("Incasso originale mancante.")
        registra_movimento_pos(c,originale.metodo,"storno")
    c.stato="stornata"
    c.motivo_storno=motivo
    db.session.flush()
    return c

def riepilogo_pos():
    righe=ComandaLab.query.filter_by(stato="chiusa").all()
    return {m:sum((c.totale for c in righe if c.modalita==m),denaro(0))
            for m in ("camera","immediato")}

def storico_ospite(ospite_id):
    from hotel import conto
    trova(Ospite,ospite_id)
    ps=Prenotazione.query.filter_by(ospite_id=ospite_id,stato="partita").order_by(Prenotazione.arrivo).all()
    return dict(soggiorni=len(ps),notti=sum(p.notti for p in ps),
        spesa=sum((denaro(conto(p)["totale"]) for p in ps),denaro(0)),
        prenotazioni=[p.codice for p in ps])

def prospetto_agenzia(ident,prenotazioni_ids):
    from hotel import conto
    c=trova(ContrattoAgenziaLab,ident)
    if len(set(prenotazioni_ids))!=len(prenotazioni_ids):
        raise ValueError("Prenotazioni duplicate.")
    righe=[]
    for pid in prenotazioni_ids:
        p=trova(Prenotazione,pid)
        if p.tipo_id!=c.tipo_id or p.arrivo<c.dal or p.partenza>c.al or p.stato!="partita":
            raise ValueError("Soggiorno non compatibile con il contratto.")
        # Base didattica: pernottamenti lordi, esclusi extra e tassa.
        base=sum((denaro(n.prezzo) for n in p.notti_vendute),denaro(0))
        provv=commissione(base,c.commissione_pct)
        righe.append(dict(codice=p.codice,base=base,commissione=provv,netto=base-provv))
    return righe


def alternative_manutenzione(ident):
    from hotel import camere_libere
    m=trova(ManutenzioneLab,ident)
    if m.stato!="aperto":
        return []
    ps=Prenotazione.query.filter_by(camera_id=m.camera_id).all()
    ids=conflitti_manutenzione(m.dal,m.al,[dict(id=p.id,stato=p.stato,arrivo=p.arrivo,partenza=p.partenza) for p in ps])
    return [dict(prenotazione=p.codice,id=p.id,alternative=[c.id for c in camere_libere(p.tipo_id,p.arrivo,p.partenza,p.id) if c.id!=m.camera_id]) for p in ps if p.id in ids]

def chiudi_manutenzione(ident,costo):
    blocca_spazio()
    m=trova(ManutenzioneLab,ident)
    if m.stato=="chiuso":
        return m
    if m.stato!="aperto":
        raise ValueError("Intervento non aperto.")
    from models import ConsuntivoManutenzioneLab
    salva(ConsuntivoManutenzioneLab(intervento_id=m.id,costo=denaro(costo)))
    m.stato="chiuso"
    db.session.flush()
    return m


def scostamento_manutenzione(m):
    from models import ConsuntivoManutenzioneLab
    c=ConsuntivoManutenzioneLab.query.filter_by(intervento_id=m.id).first()
    if not c:
        return None
    delta=c.costo-m.costo
    return dict(preventivo=m.costo,consuntivo=c.costo,delta=delta,
        percentuale=round(delta*100/m.costo,2) if m.costo else None)


def registra_movimento_pos(c,metodo,tipo):
    from datetime import date
    from models import MovimentoPosLab, TurnoCassaLab, ChiusuraGiornataLab, METODI
    oggi=oggi_lavoro()
    turno=TurnoCassaLab.query.filter_by(giorno=oggi).first()
    if not turno or turno.snapshot or ChiusuraGiornataLab.query.filter_by(giorno=oggi).first():
        raise ValueError("Serve un turno di cassa aperto e giornata non chiusa.")
    if metodo not in METODI or c.totale<=0 or tipo not in ("incasso","storno"):
        raise ValueError("Movimento POS non valido.")
    return salva(MovimentoPosLab(comanda_id=c.id,giorno=oggi,metodo=metodo,tipo=tipo,
        importo=c.totale if tipo=="incasso" else -c.totale))


def prenotazioni_gruppo(ident):
    trova(GruppoLab,ident)
    return [trova(Prenotazione,l.prenotazione_id) for l in GruppoPrenotazioneLab.query.filter_by(gruppo_id=ident).all()]

def importa_rooming(ident,csv_testo):
    from models import RoomingGruppoLab
    from operazioni_h4_h9 import rooming_list
    blocca_spazio()
    g=trova(GruppoLab,ident)
    if g.stato not in ("opzione","confermato") or len(csv_testo or "")>50000:
        raise ValueError("Rooming list non modificabile o troppo grande.")
    ps=prenotazioni_gruppo(ident)
    if any(p.stato!="confermata" or not p.camera_id for p in ps):
        raise ValueError("Importare prima del check-in, con camere assegnate.")
    camere={str(p.camera_id):p.persone for p in ps}
    righe=rooming_list(csv_testo,camere)
    if any(sum(r["camera"]==c for r in righe)!=n for c,n in camere.items()):
        raise ValueError("La lista deve coprire tutti gli ospiti prenotati.")
    r=RoomingGruppoLab.query.filter_by(gruppo_id=ident).first()
    if not r:
        r=RoomingGruppoLab(gruppo_id=ident)
        db.session.add(r)
    r.contenuto=json.dumps(righe,ensure_ascii=False)
    db.session.flush()
    return r

def movimento_gruppo(ident,azione):
    from models import RoomingGruppoLab
    from hotel import check_in,check_out,verifica_checkout,spazio_formazione
    blocca_spazio()
    g=trova(GruppoLab,ident)
    if azione=="checkout" and g.stato=="chiuso":
        return g
    if g.stato!="confermato":
        raise ValueError("Confermare il gruppo prima delle operazioni.")
    ps=prenotazioni_gruppo(ident)
    if not ps or not RoomingGruppoLab.query.filter_by(gruppo_id=ident).first():
        raise ValueError("Rooming list obbligatoria.")
    if azione=="checkin":
        for p in ps:
            if p.stato!="in_casa":
                check_in(p)
    elif azione=="checkout":
        # Prima valida tutti i conti: nessun componente del gruppo parte in caso di errore.
        if spazio_formazione():
            for p in ps:
                if p.stato!="partita":
                    verifica_checkout(p)
        for p in ps:
            if p.stato!="partita":
                check_out(p)
        g.stato="chiuso"
    else:
        raise ValueError("Operazione sconosciuta.")
    db.session.flush()
    return g

def conto_gruppo(ident):
    from decimal import Decimal
    from hotel import conto
    righe=[]
    for p in prenotazioni_gruppo(ident):
        c=conto(p)
        righe.append(dict(prenotazione=p.codice,camera=p.camera_id,
            totale=denaro(c["totale"]),pagato=Decimal(str(c["pagato"])),saldo=Decimal(str(c["saldo"]))))
    return dict(righe=righe,totale=sum(r["totale"] for r in righe),
        pagato=sum(r["pagato"] for r in righe),saldo=sum(r["saldo"] for r in righe))


def ripartizione_gruppo(ident):
    from hotel import conto
    from decimal import Decimal
    g=trova(GruppoLab,ident)
    master=Decimal("0.00")
    personali=[]
    totale=Decimal("0.00")
    for p in prenotazioni_gruppo(ident):
        c=conto(p)
        lordo=denaro(c["totale"])
        quota= sum((denaro(r["totale"]) for r in c["righe"] if r["tipo"]=="notte"),Decimal("0.00"))
        master+=quota
        totale+=lordo
        personali.append(dict(codice=p.codice,camera=p.camera_id,importo=lordo-quota))
    return dict(intestatario=g.nome,master=master,personali=personali,totale=totale,
        quadrato=master+sum(x["importo"] for x in personali)==totale)


def documenti_gruppo(ident):
    from models import DocumentoGruppoLab
    trova(GruppoLab,ident)
    return DocumentoGruppoLab.query.filter_by(gruppo_id=ident).order_by(DocumentoGruppoLab.id).all()

def contabilizza_gruppo(ident):
    from models import DocumentoGruppoLab
    from hotel import conto
    from decimal import Decimal
    blocca_spazio()
    g=trova(GruppoLab,ident)
    vecchi=documenti_gruppo(ident)
    if vecchi:
        return vecchi
    ps=prenotazioni_gruppo(ident)
    if g.stato!="chiuso" or not ps or any(p.stato!="partita" or Decimal(str(conto(p)["saldo"]))!=0 for p in ps):
        raise ValueError("Occorre chiudere e saldare tutte le prenotazioni.")
    r=ripartizione_gruppo(ident)
    if not r["quadrato"] or any(x["importo"]<0 for x in r["personali"]):
        raise ValueError("Ripartizione non quadrata.")
    avviso="SIMULAZIONE DIDATTICA - NON INVIARE"
    master=dict(intestatario=g.nome,totale=str(r["master"]),tipo="master",
        prenotazioni=[p.codice for p in ps],avviso=avviso)
    docs=[salva(DocumentoGruppoLab(gruppo_id=ident,numero=f"LAB-H4-{ident}-M",snapshot=json.dumps(master)))]
    for p,x in zip(ps,r["personali"]):
        snap=dict(intestatario=f"Ospite prenotazione {p.codice}",totale=str(x["importo"]),
            tipo="personale",prenotazione=p.codice,avviso=avviso)
        docs.append(salva(DocumentoGruppoLab(gruppo_id=ident,numero=f"LAB-H4-{ident}-P{p.id}",snapshot=json.dumps(snap))))
    return docs


def prenotazioni_agenzia(ident):
    from models import PrenotazioneAgenziaLab
    trova(ContrattoAgenziaLab,ident)
    return [trova(Prenotazione,x.prenotazione_id) for x in PrenotazioneAgenziaLab.query.filter_by(contratto_id=ident).all()]

def disponibilita_agenzia(ident,oggi):
    from hotel import disponibili_per_notte
    from operazioni_h4_h9 import allotment
    c=trova(ContrattoAgenziaLab,ident)
    ps=prenotazioni_agenzia(ident)
    giorni=intervallo(c.dal,c.al)
    vendute={d:sum(p.arrivo<=d<p.partenza and p.stato in ('confermata','in_casa','partita') for p in ps) for d in giorni}
    disponibili=disponibili_per_notte(c.tipo_id,c.dal,c.al)
    return allotment(arrivo=c.dal,partenza=c.al,oggi=oggi,release=c.release,quota=c.quota,vendute=vendute,disponibili=disponibili)

def collega_agenzia(ident,prenotazione_id,oggi):
    from models import PrenotazioneAgenziaLab
    from datetime import timedelta
    blocca_spazio()
    c=trova(ContrattoAgenziaLab,ident)
    p=trova(Prenotazione,prenotazione_id)
    old=PrenotazioneAgenziaLab.query.filter_by(prenotazione_id=p.id).first()
    if old:
        if old.contratto_id!=ident:
            raise ValueError("Prenotazione già attribuita ad altra agenzia.")
        return old
    if p.tipo_id!=c.tipo_id or p.arrivo<c.dal or p.partenza>c.al or p.stato!="confermata":
        raise ValueError("Prenotazione incompatibile con il contratto.")
    ps=prenotazioni_agenzia(ident)
    for d in intervallo(p.arrivo,p.partenza):
        if oggi>d-timedelta(days=c.release) or sum(x.arrivo<=d<x.partenza and x.stato in ('confermata','in_casa','partita') for x in ps)>=c.quota:
            raise ValueError("Release scaduta o contingente esaurito.")
    return salva(PrenotazioneAgenziaLab(contratto_id=ident,prenotazione_id=p.id))

def rendiconto_agenzia(ident):
    from decimal import Decimal
    c=trova(ContrattoAgenziaLab,ident)
    righe=prospetto_agenzia(ident,[p.id for p in prenotazioni_agenzia(ident) if p.stato=='partita'])
    base=sum((Decimal(str(r['base'])) for r in righe),Decimal(0))
    provv=sum((Decimal(str(r['commissione'])) for r in righe),Decimal(0))
    netto=sum((Decimal(str(r['netto'])) for r in righe),Decimal(0))
    teorica=commissione(base,c.commissione_pct)
    return dict(righe=righe,base=base,commissione=provv,netto=netto,
        commissione_aggregata=teorica,scarto_arrotondamento=provv-teorica,
        quadrato=base==provv+netto and all(r['base']==r['commissione']+r['netto'] for r in righe))


def duplicati_ospite(ident):
    from operazioni_h4_h9 import chiave_ospite
    o=trova(Ospite,ident)
    chiave=chiave_ospite(o.email or "",o.nome or "",o.cognome or "")
    return [x for x in Ospite.query.filter(Ospite.id!=o.id).all()
        if chiave_ospite(x.email or "",x.nome or "",x.cognome or "")==chiave
        or ((o.nome or "").strip().casefold(),o.cognome.strip().casefold())==
           ((x.nome or "").strip().casefold(),x.cognome.strip().casefold())]

def consenso_ospite_lab(ident,preferenza,consenso,utente_id):
    from models import EventoConsensoH8Lab, Utente
    blocca_spazio()
    trova(Utente,utente_id)
    o=trova(Ospite,ident)
    precedente=ProfiloOspiteLab.query.filter_by(ospite_id=ident).first()
    cambiato=precedente is None or precedente.consenso_marketing!=consenso
    p=aggiorna_profilo(ident,preferenza,consenso)
    if cambiato:
        p.consenso_il=datetime.utcnow()
        salva(EventoConsensoH8Lab(ospite_id=ident,utente_id=utente_id,consenso=consenso))
    return p


def disponibilita_diretta(tipo_id,dal,al,oggi,escludi_id=None):
    """Disponibilità fisica al netto dei contingenti non ancora rilasciati."""
    from hotel import disponibili_per_notte
    from datetime import timedelta
    fisiche=disponibili_per_notte(tipo_id,dal,al,escludi_id)
    contratti=ContrattoAgenziaLab.query.filter(
        ContrattoAgenziaLab.tipo_id==tipo_id,
        ContrattoAgenziaLab.dal<al,ContrattoAgenziaLab.al>dal).all()
    riservate={d:0 for d in fisiche}
    for c in contratti:
        ps=prenotazioni_agenzia(c.id)
        for d in riservate:
            if c.dal<=d<c.al and oggi<=d-timedelta(days=c.release):
                vendute=sum(p.arrivo<=d<p.partenza and p.stato in ("confermata","in_casa","partita") for p in ps)
                riservate[d]+=max(0,c.quota-vendute)
    return {d:dict(fisiche=max(0,n),riservate=riservate[d],
                   vendibili=max(0,n-riservate[d]),deficit=max(0,riservate[d]-n))
            for d,n in fisiche.items()}


def verifica_modifica_agenzia(p,tipo_id,dal,al,oggi):
    from models import PrenotazioneAgenziaLab
    from datetime import timedelta
    blocca_spazio()
    link=PrenotazioneAgenziaLab.query.filter_by(prenotazione_id=p.id).first()
    if not link:
        return
    c=trova(ContrattoAgenziaLab,link.contratto_id)
    if tipo_id!=c.tipo_id or dal<c.dal or al>c.al:
        raise ValueError("Nuovo soggiorno fuori dal contratto agenzia.")
    altri=[x for x in prenotazioni_agenzia(c.id) if x.id!=p.id]
    for d in intervallo(dal,al):
        if p.arrivo<=d<p.partenza:
            continue
        if oggi>d-timedelta(days=c.release) or sum(x.arrivo<=d<x.partenza and x.stato in ("confermata","in_casa","partita") for x in altri)>=c.quota:
            raise ValueError("Nuove notti oltre release o contingente agenzia.")
