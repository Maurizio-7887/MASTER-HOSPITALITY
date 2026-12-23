"""Funzioni pure per i nuovi laboratori. Nessuna modifica alle prenotazioni storiche."""
import csv
import io
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

def denaro(v):
    x = Decimal(str(v))
    if not x.is_finite() or x < 0:
        raise ValueError("Importo non valido")
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def intervallo(da, a):
    if type(da) is not date or type(a) is not date or a <= da or (a-da).days > 366:
        raise ValueError("Intervallo non valido")
    return [da+timedelta(days=i) for i in range((a-da).days)]

def rooming_list(testo, camere):
    lettore = csv.DictReader(io.StringIO(testo), delimiter=";")
    if lettore.fieldnames != ["camera","ospite"]:
        raise ValueError("Intestazione richiesta: camera;ospite")
    righe, visti = [], set()
    for r in lettore:
        if None in r or not r.get("camera") or not r.get("ospite"):
            raise ValueError("Riga incompleta")
        c,n = r["camera"].strip(),r["ospite"].strip()
        if c not in camere or not n or (c,n.casefold()) in visti:
            raise ValueError("Camera non assegnata o ospite duplicato")
        visti.add((c,n.casefold()))
        righe.append(dict(camera=c,ospite=n))
        if sum(x["camera"]==c for x in righe)>camere[c]:
            raise ValueError("Capienza superata")
    if not righe:
        raise ValueError("Rooming list vuota")
    return righe

def allotment(*, arrivo, partenza, oggi, release, quota, vendute, disponibili):
    giorni=intervallo(arrivo,partenza)
    if type(release) is not int or release<0 or type(quota) is not int or quota<0:
        raise ValueError("Contratto non valido")
    return {g: max(0,min(quota-vendute.get(g,0),disponibili.get(g,0)))
            if oggi <= g-timedelta(days=release) else 0 for g in giorni}

def commissione(imponibile, percentuale):
    p=Decimal(str(percentuale))
    if not p.is_finite() or not 0<=p<=100:
        raise ValueError("Commissione non valida")
    return denaro(denaro(imponibile)*p/100)

def conflitti_manutenzione(da,a,prenotazioni):
    intervallo(da,a)
    return [p["id"] for p in prenotazioni if p["stato"] in ("confermata","in_casa")
            and p["arrivo"]<a and p["partenza"]>da]

def totale_pos(righe):
    totale=Decimal("0.00")
    iva=Decimal("0.00")
    for r in righe:
        q=r["quantita"]
        p=Decimal(str(r["iva"]))
        if type(q) is not int or q<=0 or not p.is_finite() or not 0<=p<=100:
            raise ValueError("Quantità o IVA non valida")
        lordo=denaro(denaro(r["prezzo"])*q)
        totale+=lordo
        iva+=denaro(lordo*p/(100+p))
    if not righe:
        raise ValueError("Comanda vuota")
    return dict(lordo=totale,iva=iva,netto=totale-iva)

def chiave_ospite(email,nome,cognome):
    e=email.strip().casefold()
    if not e or "@" not in e or not nome.strip() or not cognome.strip():
        raise ValueError("Identità incompleta")
    return (e," ".join(nome.casefold().split())," ".join(cognome.casefold().split()))

def statistiche_giornaliere(da,a,capacita,presenze):
    righe=[]
    for g in intervallo(da,a):
        c=capacita.get(g)
        if type(c) is not int or c<0:
            raise ValueError("Capacità storica mancante")
        p=[x for x in presenze if x["giorno"]==g]
        camere=len({x["camera"] for x in p})
        if camere>c or any(x["residenza"] not in ("IT","ESTERO") for x in p):
            raise ValueError("Presenze incoerenti")
        righe.append(dict(giorno=g.isoformat(),disponibili=c,occupate=camere,
            italiani=sum(x["residenza"]=="IT" for x in p),
            stranieri=sum(x["residenza"]=="ESTERO" for x in p)))
    return righe
