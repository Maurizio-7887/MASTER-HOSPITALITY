# Checkpoint 3 — PMS Academy, Parte A (A01–A12)

Base: `feature/pms-academy` (Blocco 2 + rifiniture 6f30b646); nessun merge di `gestionale-completo`.
Il percorso opera solo nello spazio Academy attivo, sintetico e di tipo formazione.
Preparare il caso mediante **Virgilio Academy → Prepara e inizia A01**: il POST
è protetto da CSRF, è ripetibile e aggiunge solo i record del caso, in una
transazione. Non attivarlo negli spazi storici degli allievi. Per il corso
si consiglia uno spazio dedicato a ogni allievo: il PMS contiene record condivisi
tra gli utenti del medesimo spazio, mentre le verifiche sono individuali.

## Programma e prove manuali (su istanza di collaudo)

| Codice | Dati e operazione | Controllo effettivo |
|---|---|---|
| A01 | Richiesta Luca Corsi, due notti; pulsante con form precompilato, conferma diretta o preventivo seguito da conferma | Identità, riferimento, tipo, piano, canale, date, occupanti, prenotazione confermata, camera libera |
| A02 | Stessa prenotazione, date +1 giorno; planner con mantenimento/ricalcolo, oppure modifica scheda | Date e notti registrate; prezzo originario o nuovo preventivo |
| A03 | Una tipologia satura, OTA eccedente non assegnata; cambiare tipo o posticipare di un giorno | Nessun conflitto, inventario disponibile, camera e tipo coerenti |
| A04 | Rossi, due adulti e un bambino; tre schedine sintetiche, camera pronta, check-in | Stato, data operativa, tutti e tre gli alloggiati e date di nascita |
| A05 | Imposta di soggiorno, esenzione bambino e 3 notti | Due tassati, importo calcolato dal PMS e risposta corretta |
| A06 | Neri, 200 soggiorno + 40 extra corretti + 25 errati, acconto 100, imposta a parte | Storno di -25 tracciato, totale e saldo corretti, check-out nella data operativa |
| A07 | Camera Neri dopo checkout | Pulita oppure ispezionata |
| A08 | Intervento climatizzatore, preventivo 120, consuntivo 95 | Ticket chiuso, camera, date, tecnico, priorità, costi |
| A09 | Fondo 100; POS immediato 27,50; degustazione in camera 30 | Movimento di cassa e addebito separato, senza duplicare incasso |
| A10 | Due intestatari Neri, ripartizione pernottamento/extra/imposta/incassi | Due prospetti quadrati, zero saldi e totali individuali corretti |
| A11 | Due camere future, gruppo Toscana Meeting e CSV nominativo | Due prenotazioni collegate e confermate, rooming list coerente; non si anticipano i soggiorni |
| A12 | No show Irene Assente, altre pratiche sospese (anche aiuto colleghi per i soli demo Logge) e chiusura cassa | No show, nessun arrivo/partenza pendente, fotografia con fondo 100 e scarto zero, data avanzata |

Le date, gli ID delle camere, i saldi e i link sono ricavati dal caso nel PMS.
I testi operativi riportano i dati sintetici necessari; non serve un input del
docente. Il tutor si consulta dalla pagina indice o dal pannello destro delle
maschere; per passare alla lezione successiva si preme **Verifica nel PMS**.
La verifica legge il database, non l'apertura della pagina. Un esito negativo
non avanza il percorso. Una verifica ripetuta non duplica il progresso.

Prima di approvare:
- ripetere l'intero percorso in Tenuta Valdichiana e Hotel Le Logge, da
  browser desktop e mobile; verificare il menu/tutor, i link e la visibilità.
- provare A02 anche con il trascinamento reale, A03 con entrambe le alternative,
  A05 con imposta errata, A09 con contanti/carta, A11 importando prima/dopo la
  conferma; tentare una chiusura precoce e un conteggio con scarto.
- verificare che una sessione in uno spazio ordinario non veda né possa accedere
  alla Parte A; controllare che il tutor storico abbia i medesimi passi/indici.
- verificare PostgreSQL in ambiente di test, non sul DB reale, e controllare il
  blocco delle integrazioni esterne già introdotto nel Blocco 2.

## Aspetti architetturali e limiti

Due nuove tabelle: `academy_casi_a` e `academy_progressi`. Nessun ALTER,
nessun reset, progressi storico (41 passi) separati. Chiave unica su spazio /
utente / codice; nuovi codici B e C potranno utilizzare la stessa tabella.
I punti di chiusura del giorno sono protetti quando il caso Parte A è preparato:
prima A01–A11 verificate; A12 non accetta scarto di cassa non nullo nella sua
giornata. Negli altri giorni e spazi restano le regole precedenti.
Si riusano le normali maschere PMS e i servizi operativi esistenti; non viene
introdotto un secondo motore fittizio di prenotazioni/contabilità.
A11 è una vendita di gruppo futura con rooming list, non l'intero ciclo
check-in/out del gruppo. Un allievo può correggere gli esiti prima della verifica;
non è previsto un reset distruttivo né il rifacimento da zero nello stesso spazio.
Nessuna voce o animazione del tutor, né MASTER AGRIFOOD. Parti B e C esclusi.
