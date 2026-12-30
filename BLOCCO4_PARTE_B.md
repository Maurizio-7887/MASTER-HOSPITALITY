# Checkpoint 4 — PMS Academy, Parte B (B01–B12)
Base: feature/pms-academy-parte-a (31acabe0992edc846a0724152a9d4c905b693033).
Nessun merge/deploy. Nessun cambio ai 41 passi storici né ai loro indici.
Solo spazi Academy di tipo formazione; preparazione dopo A01–A12, con un allievo
amministratore locale per spazio. La guida del docente è di sola lettura.
La preparazione sceglie una tipologia con due posti base e un intervallo futuro
libero; aggiunge unicamente dati sintetici e attiva academy_listino_attivo.
Il flag è assente/spento per default per ciascuno spazio.

## Motore prezzi e vincoli
- La tariffa manuale/giornaliera DynaPrice prevale. Altrimenti prezzo per notte
  per combinazione stagione (date inclusive), tipologia e piano tariffario.
  Vince la stagione di maggiore priorità che contiene quella combinazione.
  Sovrapposizioni di uguale priorità sono rifiutate. In assenza di prezzo
  specifico si mantiene esattamente il motore precedente. Non si applica
  due volte la variazione percentuale del piano; supplementi e colazione si
  aggiungono. Le prenotazioni vendute non sono ricalcolate automaticamente.
- CTD riguarda il giorno di partenza, non la notte; stop sale per canale riguarda
  le notti. Verifiche nel preventivo, nella vendita, nella modifica, nello
  spostamento e quando si conferma un preventivo; le opzioni già riservate
  seguono le regole del Blocco 1. Estensioni in casa: solo gli stop sale delle
  notti aggiunte. Non si annullano prenotazioni già vendute.
- Channel Manager ARI: selezione canale e piano; prezzo effettivo, inventario
  diretto/OTA al netto delle camere riservate, stop sale, CTA, CTD e minimo notti.
  Nessuna chiamata a portali esterni. Gli altri spazi conservano lo snapshot
  ARI storico. DynaPrice resta il gestore BAR/tariffa giornaliera, non l'editor
  dei prezzi stagionali per piano.
- Copia: anteprima non mutante di prezzi prima/dopo, firma temporanea (15 min),
  legata allo spazio e allo stato di origine/destinazione. Conferma atomica
  sotto lock dello spazio; rifiuta modifiche intermedie e replay, registra
  lo storico. Le righe di destinazione non comprese nella copia restano intatte.

## Programma e verifica nel PMS
| Lezione | Operazione |
|---|---|
| B01 | Stagione di 8 notti, priorità 10. |
| B02 | RO, prezzo 120 EUR/camera/notte. |
| B03 | FLEX, prezzo camera 150 EUR + colazione effettiva per 2 adulti. |
| B04 | Evento di due notti, priorità 20, RO 180. Preventivo di quattro notti 600 EUR. |
| B05 | Nuova stagione replica, copia RO/FLEX da anteprima confermata. |
| B06 | Minimo due notti il primo giorno, CTA il giorno successivo. |
| B07 | CTD sulla data di partenza, non chiusura dell'intera notte. |
| B08 | Stop sale per il solo portale sintetico estero; diretto aperto. |
| B09 | Importazione OTA sintetica 120 EUR, riferimento univoco. |
| B10 | Commissione 15% = 18 EUR, ricavo dopo commissione 102 EUR, imposta esclusa. |
| B11 | Tour operator sintetico, allotment una camera, release 7 giorni, commissione 10%. |
| B12 | Vendita diretta 120 EUR su giorno chiuso al portale; differenza dopo commissione 18 EUR. |

Virgilio mostra date effettive, tipologia, piano, canale, importi, riferimenti
e link contestuali. Usa i record reali, non un flag impostato dal browser.
B10 salva ID prenotazione/canale, base, commissione e netto in ProgressoAcademy;
C05 dovrà riutilizzare questa evidenza, senza invii fiscali. C05 non è ancora
implementata. Progressi A e B distinti per codice; nessun contatore OTA del
vecchio corso viene mosso negli spazi Academy.

## Dati e verifiche
Sei nuove tabelle: academy_stagioni_listino, academy_tariffe_listino,
academy_chiusure_partenza, academy_stop_canale, academy_copie_listino,
academy_casi_b. Nessun ALTER o reset. FK/unique/check constraint su nuove
tabelle. Riutilizzate Restrizione e ProgressoAcademy senza modifiche strutturali.
Test mirati: motore prezzi/default spento, vincoli e canali, copia/stale/replay/
spazio, protezione accesso/CSRF, flussi B01–B12 su entrambi gli scenari (test
integra le maschere con Flask test client; A completata come precondizione).

## Checklist browser prima del via libera
- Su copia di collaudo di Tenuta Valdichiana e Hotel Le Logge: completare A,
  aprire Parte B, preparare il caso, seguire tutte le schermate B01–B12.
- Controllare editor stagioni, preventivo a più notti, confronto prima/dopo,
  modifica anteprima scaduta, filtri ARI, importazione ripetuta OTA, vendita
  diretta sulla data chiusa al canale OTA, guida laterale desktop e mobile.
- Verificare che un altro spazio non veda i dati, che il vecchio corso abbia
  gli stessi 41 passi e che non siano inviate email, CRM, AI o pagamenti.
- Prove PostgreSQL solo su database isolato; nessun database di produzione.

Esclusi: Parte C e D, glossario/quiz/prova finale, voce/animazioni del tutor,
MASTER AGRIFOOD. L'interfaccia è quella nativa di MASTER HOSPITALITY.
