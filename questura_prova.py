"""Portale della Questura finto, per corsi e demo: stesse regole e stessi passaggi del vero, nessun collegamento."""
from datetime import datetime

import hotel as h
from adempimenti_lab import CODICI_LAB_COMUNI, CODICI_LAB_STATI
from academy import oggi_lavoro

CREDENZIALI = {'utente': 'LAB001', 'password': 'prova-lab', 'wskey': 'CHIAVE-LAB'}


def token(cred):
    if not all(cred.get(k) for k in CREDENZIALI):
        raise h.Errore('Scrivi utente, password e chiave web service')
    if any(cred[k] != v for k, v in CREDENZIALI.items()):
        raise h.Errore('Accesso rifiutato dal portale di prova: usa le credenziali di esercizio scritte nella pagina')
    return 'TOKEN-LAB'


def righe(elenco):
    """Un esito per riga, come fa il portale: lunghezza e data di arrivo (oggi o ieri)."""
    out = []
    for r in elenco:
        errore = ''
        if len(r) != 168:
            errore = 'SCHEDINA_FORMATO_NON_CORRETTO · Dimensione riga errata'
        else:
            giorni = (oggi_lavoro() - datetime.strptime(r[2:12], '%d/%m/%Y').date()).days
            if giorni not in (0, 1):
                errore = 'SCHEDINA_CAMPO_NON_CORRETTO · Data di arrivo errata: si accettano solo oggi e ieri'
        out.append((not errore, errore))
    return out


def luoghi():
    return ('Codice;Descrizione;Provincia;DataFineVal\n' + ''.join(f'{c};{n};ES;\n' for n, c in CODICI_LAB_STATI.items())
            + ''.join(f'{c};{n};{p};\n' for n, (c, p) in CODICI_LAB_COMUNI.items()))


def ricevuta(giorno, quante):
    return (f'SIMULAZIONE DIDATTICA - NON È UNA RICEVUTA DELLA POLIZIA DI STATO\r\n\r\nAlloggiati Web di prova\r\nGiorno di arrivo: {giorno:%d/%m/%Y}\r\n'
            f'Schedine acquisite: {quante}\r\n')
