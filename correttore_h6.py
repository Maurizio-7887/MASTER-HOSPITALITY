from decimal import Decimal, InvalidOperation

def valuta(m,s,risposte):
    def numero(v):
        try:
            d=Decimal(str(v).replace(",","."))
            return d if d.is_finite() else None
        except (InvalidOperation,ValueError):
            return None
    esiti=[]
    def aggiungi(nome,atteso,risposta,ok):
        esiti.append(dict(indicatore=nome,atteso=str(atteso),risposta=str(risposta),punti=25 if ok else 0))
    aggiungi("Apertura conforme","2 notti, alta, Tecnico Demo, 120 EUR",
        f"{(m.al-m.dal).days} notti, {m.priorita}, {m.assegnatario}, {m.costo}",
        (m.al-m.dal).days==2 and m.priorita=="alta" and m.assegnatario=="Tecnico Demo" and m.costo==120)
    aggiungi("Chiusura e consuntivo","135.00",risposte.get("consuntivo"),
        m.stato=="chiuso" and s is not None and s["consuntivo"]==135 and numero(risposte.get("consuntivo"))==135)
    aggiungi("Scostamento euro","15.00",risposte.get("delta"),
        s is not None and s["delta"]==15 and numero(risposte.get("delta"))==15)
    aggiungi("Scostamento percentuale","12.50",risposte.get("percentuale"),
        s is not None and s["percentuale"]==Decimal("12.50") and numero(risposte.get("percentuale"))==Decimal("12.50"))
    return dict(punti=sum(e["punti"] for e in esiti),esiti=esiti)
