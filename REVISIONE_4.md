# Quarta revisione (22 dicembre 2026)

Verifica delle modifiche A1-A8 e completamento del ciclo documentale. Nessun merge su main, nessun deploy.

## Accettate
- A3 guida sulla lezione 10 (selettori dei passi 37 e 41 corretti), A5 telefono, A7 passo 41.
- A2 scelta «campione didattico»: ora contano solo i soggiorni con le schedine di tutti gli ospiti.

## Sostituite
- A1: il filtro delle risposte incerte rifiutava ancora «non è». Ora si rifiuta solo chi dichiara di non sapere, e ogni
  risposta sbagliata riceve una spiegazione di che cosa manca e perché.
- A6: `vita_hotel.py` sostituisce la generazione casuale e la chiusura degli arretrati come no-show, che creava penali
  e camere vuote mai esistite. I colleghi simulati registrano arrivi e partenze dimostrativi; i nuovi soggiorni
  riempiono solo le date quasi vuote, una volta al giorno. Le prenotazioni dell'allievo non si toccano.
- A8: il menu utente si apriva fuori dallo schermo.

## Completata
- A4: annullo motivato, conto sbloccato, correzione, riemissione con numero nuovo (`-R1`, `-R2`…), originale immutabile,
  annullati esclusi dai totali e dall'imposta annuale. `documento_valido()` è l'unico punto che dice quale documento vale.

## Database
All'avvio `_aggiorna_vincoli()` toglie, se esiste, il vincolo «un documento per prenotazione» da `documenti_lab`.
Non modifica righe. La tabella non esiste ancora nella versione su main.

## Completamento (22 dicembre, sera)
- Schedine: codici veri al posto di quelli inventati (Stati, Firenze, Roma, IDENT, IDELE, PASOR). Le schedine già salvate
  con i vecchi codici restano valide: `codice_attuale()` li converte alla lettura, senza modificare i dati.
