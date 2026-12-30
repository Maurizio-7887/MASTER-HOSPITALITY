# Blocco 2 — base PMS Academy

Base: main dopo il Blocco 1. Nessuna modifica alle 41 tappe o ai valori di avanzamento del corso storico.
Nessuna integrazione importata dal ramo gestionale-completo. Da quel ramo sono stati esaminati l'orologio operativo,
la chiusura sequenziale, XML FPR12 e note di credito; l'orologio e la chiusura sono riscritti sul codice attuale.
L'XML e le note di credito restano i componenti LAB attuali (le estensioni fiscali sono previste nel Blocco 5).

## Attivazione
In Spazi (gestore), crea un **nuovo** spazio di tipo Formazione, email vuota, dati sintetici:
- Academy — Tenuta Valdichiana: 10 alloggi (4 appartamenti, 4 camere, 2 suite); famiglia Rossi, tre notti, 22–25/06/2027.
  900 EUR alloggio + 100 extra + 24 imposta (2 adulti, 3 notti, 4 EUR; bambino di 8 anni esente) − 300 caparra = 724 EUR.
- Academy — Hotel Le Logge: 24 camere, riuso della struttura e dello storico sintetico dell'hotel urbano;
  data iniziale 22/06/2027. Non si aggiungono utenti demo condivisi.

Gli spazi preesistenti non vengono convertiti. L'assenza del record Academy equivale a interruttore spento.
Due tabelle nuove, academy_spazi e acquisizioni_academy, create da create_all; nessun ALTER relativo al blocco.
La prima conserva scenario, attivazione e data di lavoro; la seconda l'acquisizione commerciale delle prenotazioni,
distinta dal timestamp reale di creazione. Login, scadenze, abbonamenti e creazione tecnica restano reali.
Il nuovo scenario non abilita il tutor storico né i suoi reset. Il percorso A/B/C e i nuovi progressi vengono dopo.

## Chiusura e sicurezza
Dalla giornata, dopo aver completato arrivi/no show/partenze, chiudi con conferma; un turno aperto richiede chiusura
dalla cassa LAB. Entrambi i percorsi fotografano e avanzano una sola volta nella stessa transazione, con data attesa
nel modulo, vincolo univoco e confronto atomico. La cassa Academy non richiede la prova H1 del percorso precedente.
Il controllo esterno_consentito è condiviso da SMTP, Stripe, Gemini (REST e SDK), CRM (prima del thread), pagine
abbonamento e link esterni istituzionali. Niente richieste a sistemi reali; le operazioni OTA restano simulazioni locali.

## Prove manuali su un database usa-e-getta
1. Creare entrambi gli spazi Academy e uno spazio ordinario; vedere 22/06/2027 solo negli Academy, 10 e 24 alloggi separati.
2. Entra nello spazio Tenuta con l'utente allievo; aprire Rossi, verificare 724 EUR, fare check-in.
3. Dal planner premere Oggi, verificare 22 giugno; dalla cassa LAB aprire fondo 100, contare 100 e chiudere.
4. Verificare giorno 23 giugno e fotografia del 22; ripresentare il modulo del 22 (nessun ulteriore avanzamento).
5. Verificare oggi/controllo/revenue/canali; tentare abbonamento, AI, attivazione o reset del tutor storico: nessuna azione esterna o reset.
6. Verificare che un allievo del vecchio corso veda le stesse tappe e che uno spazio ordinario continui a usare la data reale.

Nessun deploy; eseguire le prove su database di test, non su dati allievi esistenti.
