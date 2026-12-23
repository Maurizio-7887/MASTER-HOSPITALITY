from datetime import date
from decimal import Decimal
import pytest
from operazioni_h4_h9 import (rooming_list, allotment, commissione,
    conflitti_manutenzione, totale_pos, chiave_ospite, statistiche_giornaliere)

D=date(2027,4,10)
A=date(2027,4,12)

def test_h4_rooming():
    assert len(rooming_list("camera;ospite\n101;Mario\n101;Anna",{"101":2}))==2
    with pytest.raises(ValueError):
        rooming_list("camera;ospite\n101;Mario\n101;Anna",{"101":1})

def test_h5_release():
    args=dict(arrivo=D,partenza=A,release=3,quota=5,vendute={D:2},disponibili={D:2})
    assert allotment(oggi=date(2027,4,7),**args)[D]==2
    assert allotment(oggi=date(2027,4,8),**args)[D]==0
    assert commissione(800,15)==Decimal("120")

def test_h6_conflitti():
    assert conflitti_manutenzione(D,A,[dict(id=1,stato="confermata",arrivo=D,partenza=A),
        dict(id=2,stato="confermata",arrivo=A,partenza=date(2027,4,13))])==[1]

def test_h7_pos():
    assert totale_pos([dict(quantita=2,prezzo=11,iva=10)])==dict(lordo=22,iva=2,netto=20)
    with pytest.raises(ValueError):
        totale_pos([dict(quantita=-1,prezzo=11,iva=10)])

def test_h8_identita():
    assert chiave_ospite(" A@B.IT ","Mario"," Rossi ")==chiave_ospite("a@b.it","mario","rossi")

def test_h9_giorni_zero():
    g=date(2027,4,11)
    r=statistiche_giornaliere(D,A,{D:10,g:10},[dict(giorno=D,camera=1,residenza="IT"),
        dict(giorno=D,camera=1,residenza="ESTERO")])
    assert r[0]["occupate"]==1 and r[0]["italiani"]==r[0]["stranieri"]==1
    assert r[1]["occupate"]==0
