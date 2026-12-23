from datetime import date
from decimal import Decimal
from models import db, PartitaAgenziaLab, IncassoAgenziaLab, Prenotazione
from servizi_h4_h9 import trova,salva,testo,prenotazioni_agenzia,prospetto_agenzia
from hotel import blocca_spazio
from operazioni_h4_h9 import denaro,commissione

def apri(contratto_id,prenotazione_id,scadenza,aliquota,fonte):
    blocca_spazio()
    p=trova(Prenotazione,prenotazione_id)
    if p.stato!="partita" or p.id not in {x.id for x in prenotazioni_agenzia(contratto_id)}:
        raise ValueError("Soggiorno concluso e attribuito obbligatorio.")
    if scadenza<p.partenza:
        raise ValueError("Scadenza antecedente alla partenza.")
    r=prospetto_agenzia(contratto_id,[p.id])[0]
    a=Decimal(str(aliquota))
    iva=commissione(r["commissione"],a)
    fonte=testo(fonte,200)
    if r["commissione"]+iva>r["base"]:
        raise ValueError("Commissione e IVA eccedono il credito.")
    old=PartitaAgenziaLab.query.filter_by(prenotazione_id=p.id).first()
    if old:
        if (old.contratto_id,old.base,old.commissione,old.iva,old.aliquota,old.scadenza,old.fonte)!=(contratto_id,r["base"],r["commissione"],iva,a,scadenza,fonte):
            raise ValueError("Partita già registrata con dati diversi.")
        return old
    return salva(PartitaAgenziaLab(contratto_id=contratto_id,prenotazione_id=p.id,
        base=r["base"],commissione=r["commissione"],iva=iva,aliquota=a,fonte=fonte,scadenza=scadenza))

def saldo(p,oggi=None):
    oggi=oggi or date.today()
    mov=IncassoAgenziaLab.query.filter_by(partita_id=p.id).order_by(IncassoAgenziaLab.data,IncassoAgenziaLab.id).all()
    netto=p.base-p.commissione-p.iva
    incassato=sum((m.importo for m in mov),Decimal("0"))
    residuo=netto-incassato
    return dict(partita=p,movimenti=mov,netto=netto,incassato=incassato,residuo=residuo,
        stato="Saldato" if residuo==0 else "Scaduto" if p.scadenza<oggi else "Aperto")

def incassa(ident,data,importo,riferimento):
    blocca_spazio()
    p=trova(PartitaAgenziaLab,ident)
    importo=denaro(importo)
    riferimento=testo(riferimento)
    old=IncassoAgenziaLab.query.filter_by(riferimento=riferimento).first()
    if old:
        if (old.partita_id,old.data,old.importo)!=(ident,data,importo):
            raise ValueError("Riferimento bancario già utilizzato.")
        return old
    pren=trova(Prenotazione,p.prenotazione_id)
    if data<pren.partenza or data>date.today() or not 0<importo<=saldo(p)["residuo"]:
        raise ValueError("Data o importo incasso non valido.")
    return salva(IncassoAgenziaLab(partita_id=ident,data=data,importo=importo,riferimento=riferimento))

def partitario(contratto_id):
    from models import ContrattoAgenziaLab
    trova(ContrattoAgenziaLab,contratto_id)
    return [saldo(p) for p in PartitaAgenziaLab.query.filter_by(contratto_id=contratto_id).order_by(PartitaAgenziaLab.scadenza).all()]
