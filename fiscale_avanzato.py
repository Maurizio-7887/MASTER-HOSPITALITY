"""H1: funzioni pure per documenti fiscali didattici, senza trasmissione."""
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
import re
from xml.etree.ElementTree import Element, SubElement, tostring

AVVISO = "SIMULAZIONE DIDATTICA - NON INVIARE"
TIPI = ("commerciale", "fattura", "elettronica")

def centesimi(valore):
    try:
        n = Decimal(str(valore))
        if not n.is_finite():
            raise ValueError("Importo non finito")
        return n.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValueError("Importo non valido") from exc

def dati_cliente(tipo, campi):
    if tipo not in TIPI:
        raise ValueError("Scegli il tipo di documento.")
    categoria = campi.get("categoria", "")
    if categoria not in ("privato", "azienda", "estero"):
        raise ValueError("Scegli privato, azienda o estero.")
    dati = {k: str(campi.get(k) or "").strip() for k in
            ("nome", "indirizzo", "paese", "identificativo")}
    if not dati["nome"]:
        raise ValueError("Indica il nominativo fittizio.")
    if tipo != "commerciale":
        if not dati["indirizzo"] or not re.fullmatch(r"[A-Z]{2}", dati["paese"]):
            raise ValueError("Indica indirizzo e paese a due lettere.")
        # Identificativi volutamente fittizi: non sono CF/P.IVA validati.
        if not re.fullmatch(r"LAB-[A-Z0-9]{3,30}", dati["identificativo"]):
            raise ValueError("Usa un identificativo inventato LAB- seguito da lettere o cifre.")
    if any(len(v) > 200 for v in dati.values()):
        raise ValueError("Campo troppo lungo.")
    return dict(dati, categoria=categoria)

def xml_didattico(numero, snapshot):
    """Formato proprietario semplificato, non conforme a FatturaPA."""
    root = Element("DocumentoDidattico", versione="1")
    SubElement(root, "Avviso").text = AVVISO
    SubElement(root, "Numero").text = str(numero)
    SubElement(root, "Tipo").text = snapshot["tipo_documento"]
    cliente = SubElement(root, "Cliente")
    for k, v in snapshot["cliente_fiscale"].items():
        SubElement(cliente, k).text = str(v)
    iva = SubElement(root, "RiepilogoIVA")
    for gruppo in snapshot["iva"]:
        r = SubElement(iva, "Gruppo")
        for k in ("aliquota", "imponibile", "iva", "lordo"):
            SubElement(r, k).text = str(centesimi(gruppo[k]))
    SubElement(root, "ImpostaSoggiorno").text = str(centesimi(snapshot["tassa"]["totale"]))
    SubElement(root, "Totale").text = str(centesimi(snapshot["totale"]))
    return tostring(root, encoding="utf-8", xml_declaration=True)

def importo_credito(importo, originale, gia_accreditato):
    valore = centesimi(importo)
    residuo = centesimi(originale) - centesimi(gia_accreditato)
    if valore <= 0 or valore > residuo:
        raise ValueError("La nota deve essere positiva e non superare il residuo.")
    return valore
