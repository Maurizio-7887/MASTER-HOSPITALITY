# Seconda revisione – correzioni e collaudo
Ramo di revisione, non produzione. Non si azzerano né si modificano i dati operativi esistenti degli allievi; nuove tabelle additive. I casi dimostrativi storici completi vengono generati solo in nuovi ambienti e, su richiesta esplicita, in nuovi casi senza sostituire soggiorni esistenti.

- H1–H2: macro con attributo form diretto, moduli fuori dalle righe della tabella, protezione contro invii incompleti anche per checkbox.
- H3–H6: importi finiti e limitati; conto congelato dal documento LAB, annullo simulato separato (non contabile); chiave di idempotenza di pagamento e lock transazionale per spazio per prenotazioni e movimenti. Intercettazione dei conflitti.
- H7: menu e tutor compatti su telefono, tabelle con scroll interno. 
- H8: storico dei nuovi hotel con ospiti e residenze fittizi completi, senza alterare la sequenza casuale delle prenotazioni. 
- H9: decima lezione con slide introduttiva Virgilio e 4 verifiche, da 36 a 40 passi, nessun reset del progresso storico.
- H10: voto, stato, commento, feedback all'allievo e CSV per docente.
- H11: aggiornamento esplicito e incrementale di casi recenti e futuri, verificando disponibilità e duplicati.
- H12: risposte con abbreviazione univoca, sinonimi e rifiuto di formule incerte/negate.
- H13: mini repertorio dichiaratamente LAB, codici esteri intenzionalmente sintetici 990...; link alle tabelle ufficiali https://alloggiatiweb.poliziadistato.it/portalealloggiati/Tabelle.aspx. NON è la tabella ufficiale completa, vietato usare i file per invii.
- H14: rimborso esplicito, motivo e limite incassato; sconto con descrizione obbligatoria.
- H15: CIN non verificato, checklist arrivi/partenze e snapshot night audit LAB (non chiusura fiscale né blocco della giornata reale).
- H16: menu raggruppato e contrasto no-show.

Suite locale: 40 test passati; controllo DOM con jsdom di tutte le 8 sezioni tabellari (FormData e proprietario dei campi). PostgreSQL locale non avviabile per socket vietati; Chromium non avviabile per binario effettivo mancante. Prima del merge collaudare su PostgreSQL **isolato** 8 prenotazioni concorrenti per 4 posti, doppi invii, documento vs movimento e spostamento simultaneo; provare salvataggio, menu e tutor in browser desktop e 390×844, senza overflow globale. Non usare dati reali.
