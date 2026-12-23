"""SIMULAZIONE DIDATTICA - NON INVIARE. Incasso netto intermediato, IVA esclusa dal raccordo."""
from decimal import Decimal
from operazioni_h4_h9 import denaro

def riconcilia(base,commissione,incasso):
    b,c,i=map(denaro,(base,commissione,incasso))
    if c>b:
        raise ValueError("Commissione superiore alla base.")
    netto=b-c
    if i>netto:
        raise ValueError("Incasso superiore al netto atteso: verificare separatamente.")
    righe=[
        dict(conto="Credito verso agenzia (raccordo lordo)",dare=b,avere=Decimal("0")),
        dict(conto="Conto transitorio pernottamenti",dare=Decimal("0"),avere=b),
        dict(conto="Commissioni agenzia",dare=c,avere=Decimal("0")),
        dict(conto="Credito verso agenzia",dare=Decimal("0"),avere=c),
        dict(conto="Banca (simulata)",dare=i,avere=Decimal("0")),
        dict(conto="Credito verso agenzia",dare=Decimal("0"),avere=i),
    ]
    dare=sum(r["dare"] for r in righe)
    avere=sum(r["avere"] for r in righe)
    return dict(base=b,commissione=c,netto=netto,incasso=i,residuo=netto-i,
                righe=righe,dare=dare,avere=avere,quadrato=dare==avere)
