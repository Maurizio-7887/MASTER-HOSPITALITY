from academy import oggi_lavoro
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import csv
import io
from models import db, Prenotazione, ResidenzaLab, CapacitaStorica, ExportIstatLab
from operazioni_h4_h9 import intervallo
from hotel import blocca_spazio

CAMPI=("giorno","disponibili","occupate","arrivi","partenze","italiani","stranieri","non_rilevati","occupazione_pct","capacita_stimata")

def giornaliero(dal,al,oggi=None):
    oggi=oggi or oggi_lavoro()
    giorni=intervallo(dal,al)
    if al>oggi:
        raise ValueError("Selezionare solo giornate concluse (fine esclusa).")
    ps=Prenotazione.query.filter(Prenotazione.checkin_il.isnot(None),Prenotazione.stato.in_(("in_casa","partita"))).all()
    capacita=CapacitaStorica.query.order_by(CapacitaStorica.dal.desc()).all()
    righe=[]
    for d in giorni:
        cap=next((x for x in capacita if x.dal<=d),None)
        if cap is None:
            raise ValueError("Capacità storica mancante per "+d.isoformat())
        camere=set()
        r=dict(giorno=d.isoformat(),disponibili=cap.camere,occupate=0,arrivi=0,partenze=0,italiani=0,stranieri=0,non_rilevati=0,capacita_stimata=int(cap.stimata))
        for p in ps:
            arr=p.checkin_il.date()
            fine=min(p.partenza,p.checkout_il.date() if p.checkout_il else oggi)
            if arr==d:
                r["arrivi"]+=p.persone
            if p.checkout_il and p.checkout_il.date()==d:
                r["partenze"]+=p.persone
            if not arr<=d<fine:
                continue
            if not p.camera_id or p.camera_id in camere:
                raise ValueError("Camera storica mancante o sovrapposta.")
            camere.add(p.camera_id)
            if len(p.alloggiati)>p.persone:
                raise ValueError("Numero alloggiati incoerente.")
            r["non_rilevati"]+=p.persone-len(p.alloggiati)
            for x in p.alloggiati:
                rs=ResidenzaLab.query.filter_by(alloggiato_id=x.id).first()
                paese=(rs.paese or "").strip().casefold() if rs else ""
                k="italiani" if paese in ("italia","it","ita") else "stranieri" if paese and paese not in ("non rilevata","non rilevato") else "non_rilevati"
                r[k]+=1
        r["occupate"]=len(camere)
        if r["occupate"]>cap.camere or cap.camere<0:
            raise ValueError("Occupazione superiore alla capacità.")
        r["occupazione_pct"]=str((Decimal(r["occupate"])*100/cap.camere).quantize(Decimal(".01"),rounding=ROUND_HALF_UP)) if cap.camere else "0.00"
        righe.append(r)
    return righe

def esporta(dal,al):
    blocca_spazio()
    righe=giornaliero(dal,al)
    if any(r["non_rilevati"] for r in righe):
        raise ValueError("Completare le residenze mancanti prima dell'export.")
    out=io.StringIO()
    w=csv.DictWriter(out,fieldnames=CAMPI,delimiter=";",lineterminator="\n")
    w.writeheader()
    w.writerows(righe)
    contenuto=out.getvalue()
    old=ExportIstatLab.query.filter_by(dal=dal,al=al,contenuto_csv=contenuto).first()
    if old:
        return old
    x=ExportIstatLab(dal=dal,al=al,contenuto_csv=contenuto)
    db.session.add(x)
    db.session.flush()
    return x
