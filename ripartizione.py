"""Ripartizione didattica esatta in centesimi, senza effetti sul database."""
from fractions import Fraction


def ripartisci(totale: int, quote):
    """Distribuisce centesimi per pesi positivi, con residui maggiori e ordine stabile."""
    if type(totale) is not int or totale < 0:
        raise ValueError('Totale non valido: usare centesimi interi non negativi.')
    try:
        pesi = [Fraction(str(q)) for q in quote]
    except (ValueError, ZeroDivisionError, TypeError) as exc:
        raise ValueError('Quote non valide.') from exc
    if not pesi or any(q <= 0 for q in pesi):
        raise ValueError('Inserire quote positive per ogni pagante.')
    somma = sum(pesi)
    esatti = [totale * q / somma for q in pesi]
    importi = [int(q) for q in esatti]
    ordine = sorted(range(len(pesi)), key=lambda i: (-(esatti[i]-importi[i]), i))
    for i in ordine[:totale-sum(importi)]:
        importi[i] += 1
    return importi


def dividi_importi(totale: int, importi):
    """Valida una ripartizione manuale senza arrotondamenti impliciti."""
    valori = list(importi)
    if type(totale) is not int or totale < 0 or not valori or any(type(v) is not int or v < 0 for v in valori):
        raise ValueError('Usare importi in centesimi interi non negativi.')
    if sum(valori) != totale:
        raise ValueError('La somma dei conti deve coincidere con il totale originale.')
    return valori
