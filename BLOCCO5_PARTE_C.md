# Checkpoint 5 — PMS Academy, Parte C e D

Base: feature/pms-academy-parte-b (c608740a2207972636e015e15bf7711ceca0fd98).
Nessun merge/deploy. I 41 passi e gli indici del corso storico non sono stati
modificati. Le 30 nuove verifiche A01–C06 restano distinte per spazio e utente.
Parte C disponibile soltanto negli spazi Academy formazione, con ruolo
amministratore locale, dopo A e B. academy_fiscale_attivo è assente/spento per
default; preparazione POST con CSRF, ripetibile, senza reset. Si controllano
i record sorgente A06, A09 e la prenotazione/commissione B09–B10. La Parte D
e il glossario si possono consultare anche prima della fine del percorso.

## Operazioni
| Codice | Dati sintetici e controllo |
|---|---|
| C01 | Comanda A09, 27,50 EUR; identificativi LAB-POS-01 e LAB-RT-01; associazione logica e quota elettronica coerente con il movimento reale (carta o contanti). Nessun secondo incasso. |
| C02 | Neri, 2 adulti, una notte effettiva; Paolo residente in Toscana, Anna in Germania. Riusa la maschera Residenze ISTAT, un campione calcolato dall'algoritmo esistente (2 arrivi e 2 presenze), CSV LAB; chiarisce la differenza con Alloggiati Web. |
| C03 | Fattura elettronica LAB per la partenza Neri, 240 EUR servizi IVA inclusa, tassa del caso e saldo zero, esito accettato simulato, nota di credito 11 EUR al 10% (10 EUR imponibile, 1 EUR IVA). Si riusano DocumentoLab/NotaCreditoLab/DettaglioCreditoLab/EsitoFiscaleLab; nessun ulteriore incasso o rimborso automatico. Estratti XML FPR12 TD01 e TD04. |
| C04 | Caso separato Comune Esempio LAB, ipotesi split payment: 500 EUR imponibile + 50 IVA = 550 totale; fornitore 500, IVA separata 50. FPA12/TD01, esigibilità S. |
| C05 | Portale sintetico UE (Irlanda, senza stabile organizzazione IT), servizio d'intermediazione, 18 EUR commissione B10, IVA ipotizzata 22% = 3,96; importo illustrativo 21,96, dovuto al fornitore 18. TD17/FPR12. Conserva id prenotazione/canale e l'intera evidenza B10, non ricava la commissione dalla risposta dell'allievo. |
| C06 | Quadratura Neri: conto e fattura originali, incasso invariato, imposta separata, totale documentale dopo nota; collegamento al prospetto annuale dell'imposta. |

C04/C05 sono schede fiscali autonome di laboratorio: non creano prenotazioni,
scritture IVA reali, passività o nuovi costi/ricavi nel PMS. C03 riusa le
registrazioni già presenti. Gli XML sono **estratti didattici della struttura**
con identificativi volutamente fittizi, non file conformi allo schema XSD,
non invii e non ricevute SdI. L'estratto C03 include solo i servizi; l'imposta
di soggiorno resta separata nel documento del PMS. TD17 non implica piena
detraibilità né un pagamento IVA al portale. Non si presume che lo split
payment sia ancora applicabile alla data simulata 2027: è un'ipotesi dichiarata.
Non vengono inseriti termini, scadenze fiscali o identificativi reali.

## Fonti per il docente
- Agenzia delle Entrate, Guida operativa POS–RT (associazione logica): https://agenziaentrate.gov.it/portale/documents/d/guest/guidaoperativa_pos-rt
- Agenzia delle Entrate, FAQ POS–RT aggiornate al 25 marzo 2026: https://agenziaentrate.gov.it/portale/documents/d/guest/faq_collegamento_pos_rt_2503
- Guida compilazione fatturazione elettronica/esterometro aprile 2025, TD17: https://agenziaentrate.gov.it/portale/documents/d/guest/guida_compilazione-fe-esterometro-v1-10_aprile_2025
- Agenzia delle Entrate, risposta n. 210/2024 (meccanismo split payment): https://agenziaentrate.gov.it/portale/documents/20143/6458344/Risposta%2Bn.%2B210_2024.pdf/bfb5a49f-1097-71db-1d06-365c43d2385e
Questi riferimenti descrivono il meccanismo e la codifica, non certificano la
disciplina fiscale applicabile alla futura data simulata.

## Chiusura del corso
- Glossario di 23 voci, accessibile dal percorso.
- Quiz 10 domande, soglia 8/10, tentativi e feedback registrati.
- Prova pratica con 6 importi ricavati dal caso, dai registri e dal budget
  del PMS, tutti corretti. Riallinea C01–C06 allo stato del database, non basta
  copiare risposte. Quiz superato obbligatorio. Un esito superato non duplica
  i tentativi in caso di ripetizione del POST.
- Parte D collega le lezioni esistenti di DynaPrice, controllo di gestione,
  ML e budget (testi e link dal catalogo originale), senza invocare i
  validatori dei 41 passi né creare nuovi indici.
- Due tabelle additive (academy_documenti_c, academy_valutazioni_c); nessun
  ALTER, reset, o migrazione dei progressi storici. Controlli ed esiti separati.
- Tutte le pagine Academy mostrano SIMULAZIONE – NESSUN VALORE FISCALE.
  La centralizzazione del blocco di email, Stripe, Gemini, CRM e altre
  integrazioni già attuata in Blocco 2 resta invariata.

## Checklist manuale (ambiente di test, mai in produzione)
1. In entrambi gli scenari portare a termine A01–B12 da browser, poi Parte C,
   preparare il caso e verificare guida laterale / link nei moduli.
2. C01: scegliere metodo effettivo, associazione logica e corrispettivo;
   provare importi errati. C02: completare entrambe le residenze, verificare
   campione e scaricare CSV. Provare una residenza mancante.
3. C03: documento, esito, nota, XML. Provare nota prima dell'esito accettato.
   Verificare che il conto/ incasso non cambino. C04–C05: valori errati,
   corretti, ripetizione, XML con badge e formato. C06: controllare tassa e
   prospetto annuale.
4. Provare un quiz insufficiente e uno sufficiente, prova finale con un
   importo errato e poi tutti corretti, riaprire l'esito.
5. Navigare DynaPrice, ML, controllo e budget dalla Parte D; verificare il
   layout da desktop e smartphone; in altro spazio non devono risultare
   accessibili registri o progressi.
6. Verificare nuova creazione tabelle su PostgreSQL isolato, nessun invio
   esterno, nessuna variazione al percorso storico.
Test automatici E2E C su entrambi gli scenari via Flask test client: record
A06/A09/B09/B10 reali nell'archivio di prova, gli altri progressi A/B
predisposti come prerequisito (i rispettivi test collaudano A e B per intero).
Il collaudo visivo end-to-end delle nuove maschere rimane da eseguire.

Esclusi come richiesto: voce e animazioni del tutor, MASTER AGRIFOOD.
