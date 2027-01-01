# MASTER HOSPITALITY

Gestionale per hotel, B&B e case vacanza, con il modulo di revenue management **DynaPrice**. Parte della MASTER SUITE di Maurizio Gustinicchi Consulting: software di nostra produzione e proprietà.

## Cosa fa

| Pagina | Funzione |
|---|---|
| **Oggi** `/oggi` | Arrivi, partenze, ospiti in casa, camere da rifare, occupazione dei prossimi 14 giorni, opzioni in scadenza, mese a oggi. |
| **Planner** `/planner` | Camere × giorni; si trascinano i soggiorni per cambiare camera o date; clic su una casella libera per prenotare. |
| **Prenotazioni** `/prenotazioni` | Preventivo, opzione con scadenza, conferma, gruppi (più camere in un colpo), modifica con ricalcolo, cancellazione con penale secondo il piano, no show. |
| **Scheda prenotazione** | Conto (notti, extra, imposta di soggiorno, IVA), pagamenti e rimborsi, alloggiati, check-in e check-out, stampa del conto, testo della conferma per l'ospite, rischio di cancellazione. |
| **Ospiti** `/ospiti` | Schede con storico, documenti, consenso al marketing (export per newsletter) e anonimizzazione (GDPR). |
| **Housekeeping** `/housekeeping` | Camere per piano: da rifare, pulita, ispezionata, fuori servizio; partenze, fermate e arrivi. Si usa anche dal telefono. |
| **Alloggiati e imposta** `/alloggiati`, `/imposta-soggiorno` | File con il tracciato Alloggiati Web e riepilogo mensile dell'imposta di soggiorno (massimo di notti, età esenti, esenzioni). |
| **DynaPrice** `/revenue` | OTB, pickup, previsione dell'occupazione (curva delle prenotazioni + storico + eventi), prezzo suggerito con soglia di margine, overbooking, rischio di cancellazione, simulatore dei canali, commento dell'AI. |
| **Controllo** `/controllo` | Occupazione, ADR, RevPAR, TRevPAR, GOP, GOPPAR, CPOR, conto economico per reparti (USALI) fino all'EBITDA, margine per canale e per prenotazione (CSV). |
| **Struttura** `/struttura` | Parametri, tipologie, camere, piani tariffari, stagioni, canali e commissioni, eventi, restrizioni (soggiorno minimo, arrivi chiusi, stop vendite), costi fissi per reparto. |
| **Spazi** `/spazi` | Per il gestore: un hotel cliente o un allievo per spazio, con i dati separati, scadenza, classi del corso con credenziali generate, richieste di attivazione con bonifico. |

Ruoli: direzione (tutto), revenue manager, reception (senza DynaPrice, controllo e struttura), governante/piani (solo housekeeping).

## Corso con tutor

Ogni allievo riceve l'Hotel Le Logge (Firenze, 24 camere, storico e prenotazioni future) e un tutor laterale con 41 passi in 10 lezioni: struttura, tariffe e regole di vendita, prenotazioni e planner, front office, DynaPrice, controllo di gestione, Channel Manager OTA, Machine Learning, budget e forecast camere. Il tutor verifica da solo i dati dell'allievo; le domande finali si controllano sui numeri calcolati nel suo spazio.

## Variabili (Railway)

| Variabile | Uso |
|---|---|
| `DATABASE_URL` | PostgreSQL (Railway la imposta da solo) |
| `SECRET_KEY` | chiave delle sessioni |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD` | primo amministratore e gestore della piattaforma |
| `DEMO_DATA` | `1` (predefinito) carica l'Hotel Le Logge al primo avvio; `0` per partire vuoti |
| `DEMO_PASSWORD` | crea gli utenti di prova `reception.demo`, `governante.demo`, `revenue.demo` |
| `IBAN`, `INTESTATARIO_CONTO`, `PREZZO_TESTO` | attivazione con bonifico da `/abbonati` |
| `CORSO_CHIAVE` | ingresso diretto degli iscritti al corso online: stesso valore in MasterLedger Academy, almeno 32 caratteri casuali; vuota = ingresso spento |
| `MAIL_AVVISI` | predefinito info@mauriziogustinicchiconsulting.it |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | invio email (465 = SSL) |
| `GEMINI_API_KEY` (o `GOOGLE_API_KEY`) | commenti dell'AI in DynaPrice e Controllo |

## Avvio in locale

```
pip install -r requirements.txt
ADMIN_USERNAME=admin ADMIN_PASSWORD=password-locale COOKIE_SICURO=0 flask --app app run
python -m pytest -q
```

## OTA Lab (simulazione didattica)

- **/channel-manager**: disponibilita, prezzi e stop sell provenienti dal PMS; importazioni e cancellazioni simulate di prenotazioni OTA, con controllo delle referenze duplicate. Le prenotazioni di esercizio **modificano i dati nello spazio selezionato**: usare spazi didattici dedicati, non un hotel in produzione.
- **/ota-lab**: simulazione dell'invio ARI (Availability, Rates, Inventory) per canali di tipo `ota`, timeout voluto, registro delle sincronizzazioni e pulsante di recupero. Non si connette a Booking.com/Expedia.
- **/revenue/ml**: regressione ridge addestrata su storico del singolo spazio, con MAE su periodo temporale di validazione e confronto con baseline. Non modifica i prezzi automaticamente.
- Tutor: nuove lezioni pratiche 7 e 8. In caso di corso non aggiornato, utilizzare il tutor dello spazio didattico dopo il redeploy.

**Confine sandbox**: `/ota-lab` e `/channel-manager` sono ambienti didattici proprietari, non sandbox ufficiali dei provider. I nomi commerciali identificano solo canali fittizi configurati dal docente; nessuna credenziale di provider e nessun invio esterno. Le API dei provider sono disabilitate finche non saranno disponibili autorizzazioni e specifiche ufficiali.

**Database**: Railway utilizza `DATABASE_URL` PostgreSQL; una tabella `ota_eventi` viene creata con `db.create_all()`. Per il deployment in ambienti regolati adottare migrazioni versionate e backup prima del rilascio. Test in `tests/test_channel_ml.py` e workflow GitHub Actions.

## Academy 5.0 — accesso e aggiornamenti didattici

- Nuovo ingresso responsive con immagine originale locale e una sola azione di login.
- Channel Manager: Tutor sempre presente e calendario ARI con stop sell, arrivi chiusi e minimo notti.
- Il modello ML calcola anche le feature della baseline esclusivamente sul training, prima della validazione temporale; riaddestra sui dati completi solo per la previsione futura.
- Controllo → Budget e forecast camere: scenario su 7/14/28/60 giorni, ADR netto ipotizzato uguale tra budget e forecast. Non modifica prenotazioni o prezzi.
- Tre passi finali nel tutor, con due domande numeriche ricalcolate sullo spazio corrente. I precedenti 33 indici non cambiano.
- Il ripristino è limitato al proprio spazio didattico amministrato e richiede la parola RIPRISTINA. Nessun reset automatico al rilascio.

Restano distinti il forecast didattico e un vero budget aziendale approvato. Le OTA sono simulate; per connessioni reali occorrono accordi e test autorizzati.

### Virgilio, il tutor didattico

Le nove lezioni iniziano con una slide di presentazione (contesto, obiettivi, risultato atteso). Al primo ingresso nel blocco si apre automaticamente nella sessione; la guida laterale permette di rivederla. Ogni passo spiega il perché, l'azione e come avviene la verifica. Le introduzioni non sono nuovi passi e non cambiano l'avanzamento del corso.

### Revisione indipendente – dicembre 2026
- Guida Virgilio laterale, campi evidenziati e navigazione corretta nelle schede;
  collegamenti ad Alloggiati e Imposta di soggiorno.
- Monitor docente (solo gestore): avanzamento, risposte registrate da ora e
  tempo di attività osservato, non certificazione delle ore di presenza.
- Capacità camera registrata per data, non retroattiva; prima registrazione
  per gli hotel già avviati stimata e segnalata. ML esclude il periodo prima
  della prima vendita nota. Penali non negative; check-in solo in camera
  pronta; durata soggiorno modificabile senza riscrivere le notti trascorse.
- Se mancano arrivi o partenze per il passo operativo odierno, il solo spazio
  formazione può creare esplicitamente un caso fittizio aggiuntivo; non si
  alterano i dati di esercizio esistenti. Occorre una camera disponibile.
  Non è un meccanismo generale di riallineamento di tutto il calendario.
- In produzione impostare una SECRET_KEY casuale e persistente. Limitazione
  tentativi di login. Usare dati fittizi. Collegamenti OTA simulati; invii
  istituzionali, fiscalizzazione, ISTAT e compliance non certificati.
- I test del corso percorrono tutti i 41 passi e verificano l'accesso al monitor.

### Seconda revisione – laboratorio istituzionale e fiscale (dicembre 2026)
- Ritratto originale di Virgilio nelle slide, nel tutor e negli adempimenti.
- Menu Adempimenti: verifica schedine Alloggiati a 168 caratteri (controllo
  dei campi e dei codici su un estratto delle tabelle ufficiali); estrazione in
  ASCII con CRLF tra righe. Le schedine incomplete non producono un TXT.
  Correzione individuale dei campi, nessuna trasmissione.
- ISTAT: arrivi effettivi e pernottamenti trascorsi per residenza; la regione
  italiana si registra esplicitamente, non si inferisce dalla cittadinanza.
  Dati storici mancanti restano dichiarati NON RILEVATI. CSV di lavoro, non
  formato di inoltro regionale MOV/C.
- Conti chiusi e saldati: documento LAB con IVA per aliquota, tassa separata e
  incassi, numerazione univoca per prenotazione, snapshot immutabile e registro
  CSV. Non è fattura elettronica o documento commerciale, non trasmette a SdI;
  note di credito, split payment e casistiche fiscali reali non sono implementati.
- Imposta annuale per trimestre sui check-out effettivi: stime alle tariffe
  correnti quando manca un documento; nessuna quietanza o dichiarazione ufficiale.
- Accesso al laboratorio anche dal tutor al termine dei 36 passi, senza modificare
  il progresso già conseguito dagli allievi. Le sole tabelle nuove sono create
  dall'applicazione; nessun reset automatizzato.

### Quarta revisione
- Corso di 41 passi: l'ultimo è la chiusura della giornata. Chi aveva finito riprende dal passo nuovo, senza perdere nulla.
- Documento LAB annullabile e riemettibile con un numero nuovo; vedi `REVISIONE_4.md`.
- «Aggiorna l'hotel a oggi» (`vita_hotel.py`) riporta in vita uno spazio fermo da settimane.

## Sito e messaggi (vendita diretta)

Menu Ricevimento → **Sito e messaggi**. Pagina di prenotazione pubblica (italiano e inglese, spenta finché la direzione non la accende),
preventivo da accettare online, check-in online e messaggi agli ospiti. I dati dei documenti restano in attesa della reception e si svuotano
appena registrati. Negli spazi di corso e demo i link si aprono solo a chi è collegato e nessuna email parte. Nei soli spazi azienda l'invio usa
le variabili `SMTP_*`; senza, si usa «Apri nella mia posta». Codice: `ospite_online.py`, `blueprints/sito.py`, `blueprints/messaggi.py`.

**Concorrenti** (`concorrenti.py`): prezzi rilevati a mano o incollati da Excel, mediana, indice e posizione; non cambia le tariffe da solo.
**Servizi extra**: proposti dal sito, messi in conto dalla reception. **Calendari portali** (`calendari.py`): scambio iCal delle sole date
occupate, lettura a richiesta, solo verso Airbnb, Booking, Vrbo e Tripadvisor; nei corsi solo da file. Il sito è in cinque lingue e il gestionale
si può aggiungere alla schermata Home del telefono.

**Hotel veri (solo spazi azienda).** `fatture.py`: numerazione, controlli e file XML FPR12 da caricare sul portale dell'intermediario (nessuna firma,
nessun invio), nota di credito a storno totale, regime ordinario. `alloggiati_web.py`: web service ufficiale della Polizia di Stato (controllo, invio,
ricevuta, tabelle); credenziali richieste ogni volta e mai salvate. Caparra online: link alla pagina di pagamento dell'hotel; nei corsi è simulata.

**Academy, Parte E — L'hotel online** (`academy_parte_e.py`, `blueprints/academy_e.py`): 11 lezioni guidate E01–E11 dopo la Parte A, con campi illuminati
anche nelle pagine dell'ospite e controllo docente. Pagamento, messaggi, portale della Questura (`questura_prova.py`) e calendari sono simulati.
