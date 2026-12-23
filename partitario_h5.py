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


def registra_banca(data,riferimento,importo):
    from models import MovimentoBancaH5Lab
    blocca_spazio()
    riferimento=testo(riferimento)
    importo=denaro(importo)
    if data>date.today() or importo<=0:
        raise ValueError("Movimento bancario non valido.")
    old=MovimentoBancaH5Lab.query.filter_by(riferimento=riferimento).first()
    if old:
        if (old.data,old.importo)!=(data,importo):
            raise ValueError("Riferimento bancario duplicato con dati diversi.")
        return old
    return salva(MovimentoBancaH5Lab(data=data,riferimento=riferimento,importo=importo))

def abbina_banca(movimento_id,incasso_id,contratto_id):
    from models import MovimentoBancaH5Lab,AbbinamentoBancaH5Lab
    blocca_spazio()
    m=trova(MovimentoBancaH5Lab,movimento_id)
    i=trova(IncassoAgenziaLab,incasso_id)
    p=trova(PartitaAgenziaLab,i.partita_id)
    if p.contratto_id!=contratto_id:
        raise ValueError("Incasso di altro contratto.")
    if (m.data,m.riferimento,m.importo)!=(i.data,i.riferimento,i.importo):
        raise ValueError("Data, riferimento o importo non coincidono.")
    old=AbbinamentoBancaH5Lab.query.filter_by(movimento_id=m.id).first()
    if old and old.incasso_id==i.id:
        return old
    if old or AbbinamentoBancaH5Lab.query.filter_by(incasso_id=i.id).first():
        raise ValueError("Movimento o incasso già riconciliato.")
    return salva(AbbinamentoBancaH5Lab(movimento_id=m.id,incasso_id=i.id))

def stato_banca(contratto_id):
    from models import MovimentoBancaH5Lab,AbbinamentoBancaH5Lab
    righe=partitario(contratto_id)
    incassi=[i for r in righe for i in r["movimenti"]]
    ids={x.incasso_id for x in AbbinamentoBancaH5Lab.query.all()}
    usati={x.movimento_id for x in AbbinamentoBancaH5Lab.query.all()}
    return dict(incassi=[dict(i=i,riconciliato=i.id in ids) for i in incassi],
        banca=[m for m in MovimentoBancaH5Lab.query.order_by(MovimentoBancaH5Lab.data).all() if m.id not in usati],
        riconciliato=sum((i.importo for i in incassi if i.id in ids),Decimal("0")),
        sospeso=sum((i.importo for i in incassi if i.id not in ids),Decimal("0")))


def importa_banca(raw):
    import csv,io
    if len(raw)>1000000:
        raise ValueError("CSV troppo grande.")
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")),delimiter=";")
    if reader.fieldnames!=["data","riferimento","importo"]:
        raise ValueError("Intestazione richiesta: data;riferimento;importo")
    n=0
    with db.session.begin_nested():
        for r in reader:
            n+=1
            if n>1000 or None in r or any(v is None for v in r.values()):
                raise ValueError("CSV non valido o oltre 1000 righe.")
            registra_banca(date.fromisoformat(r["data"]),r["riferimento"],r["importo"].replace(",","."))
    return n

def storna_banca(incasso_id,contratto_id,motivo,utente_id):
    from models import AbbinamentoBancaH5Lab,StornoBancaH5Lab
    blocca_spazio()
    i=trova(IncassoAgenziaLab,incasso_id)
    if trova(PartitaAgenziaLab,i.partita_id).contratto_id!=contratto_id:
        raise ValueError("Incasso di altro contratto.")
    a=AbbinamentoBancaH5Lab.query.filter_by(incasso_id=i.id).first()
    if not a:
        raise ValueError("Incasso non riconciliato.")
    salva(StornoBancaH5Lab(movimento_id=a.movimento_id,incasso_id=i.id,motivo=testo(motivo,500),utente_id=utente_id))
    db.session.delete(a)
    db.session.flush()

def giornale_partita(r):
    p=r["partita"]
    z=Decimal("0")
    from models import AbbinamentoBancaH5Lab
    riconciliati={x.incasso_id for x in AbbinamentoBancaH5Lab.query.all()}
    banca=sum((i.importo for i in r["movimenti"] if i.id in riconciliati),z)
    sospesi=r["incassato"]-banca
    righe=[("Credito agenzia",p.base,z),("Transitorio pernottamenti",z,p.base),
           ("Commissioni",p.commissione,z),("IVA a credito (ipotesi detraibile)",p.iva,z),
           ("Credito agenzia",z,p.commissione+p.iva),
           ("Banca",banca,z),("Incassi da riconciliare",sospesi,z),("Credito agenzia",z,r["incassato"])]
    return dict(righe=righe,dare=sum(x[1] for x in righe),avere=sum(x[2] for x in righe))
