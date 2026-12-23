from decimal import Decimal
from xml.etree import ElementTree
import pytest
from fiscale_avanzato import dati_cliente, importo_credito, xml_didattico, AVVISO

def cliente():
    return dict(categoria="azienda", nome="Demo", indirizzo="Via Esempio 1",
                paese="IT", identificativo="LAB-DEMO001")

def test_cliente_fattura():
    assert dati_cliente("fattura", cliente())["categoria"] == "azienda"

@pytest.mark.parametrize("campo,valore", [("nome",""), ("paese","Italia"), ("identificativo","123")])
def test_cliente_errato(campo, valore):
    with pytest.raises(ValueError):
        dati_cliente("elettronica", dict(cliente(), **{campo: valore}))

def test_credito_residuo():
    assert importo_credito("30.01", "100.00", "69.99") == Decimal("30.01")

@pytest.mark.parametrize("importo", ["30.02", "0", "-1", "NaN", "Infinity", "abc"])
def test_credito_non_valido(importo):
    with pytest.raises(ValueError):
        importo_credito(importo, "100.00", "69.99")

def test_xml_didattico():
    snapshot = dict(tipo_documento="elettronica", cliente_fiscale=cliente(),
                    iva=[dict(aliquota=10, imponibile=100, iva=10, lordo=110)],
                    tassa=dict(totale=5), totale=115)
    root = ElementTree.fromstring(xml_didattico("LAB-1", snapshot))
    assert root.findtext("Avviso") == AVVISO
    assert root.findtext("Totale") == "115.00"
    assert root.findtext("RiepilogoIVA/Gruppo/iva") == "10.00"
