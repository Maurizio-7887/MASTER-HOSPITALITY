from decimal import Decimal, InvalidOperation
import json
from models import MovimentoPosLab, Addebito
from operazioni_h4_h9 import totale_pos

def valuta(immediata,camera,risposte):
    def numero(k):
        try:
            d=Decimal(str(risposte.get(k)).replace(",","."))
            return d if d.is_finite() else None
        except (InvalidOperation,ValueError):
            return None
    r=totale_pos(json.loads(immediata.righe_json))
    mov=MovimentoPosLab.query.filter_by(comanda_id=immediata.id).all()
    addebiti=Addebito.query.filter_by(prenotazione_id=camera.prenotazione_id).all() if camera.prenotazione_id else []
    importo=sum((Decimal(str(a.totale)) for a in addebiti if a.descrizione.startswith(f"POS LAB {camera.id}/")),Decimal(0))
    esiti=[]
    def add(n,a,v,ok):
        esiti.append(dict(indicatore=n,atteso=str(a),risposta=str(v),punti=25 if ok else 0))
    add("Lordo comanda","55.00",risposte.get("lordo"),r["lordo"]==55 and numero("lordo")==55)
    add("Imponibile e IVA","50.00 / 5.00",f"{risposte.get('netto')} / {risposte.get('iva')}",r["netto"]==50 and r["iva"]==5 and numero("netto")==50 and numero("iva")==5)
    add("Incasso e storno","55 / -55",[(m.tipo,str(m.importo)) for m in mov],immediata.modalita=="immediato" and immediata.stato=="stornata" and len(mov)==2 and any(m.tipo=="incasso" and m.importo==55 and m.metodo=="contanti" for m in mov) and any(m.tipo=="storno" and m.importo==-55 for m in mov))
    add("Addebito camera senza incasso",camera.totale,importo,camera.modalita=="camera" and camera.stato=="chiusa" and camera.totale>0 and importo==camera.totale and not MovimentoPosLab.query.filter_by(comanda_id=camera.id).first())
    return dict(punti=sum(e["punti"] for e in esiti),esiti=esiti)
