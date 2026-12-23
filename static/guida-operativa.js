/* Guida contestuale: bersagli espliciti del corso. Non modifica valori e non avanza il tutor. */
(() => {
  const campi = {
    0: [['main h1','Osserva il cruscotto arrivi e partenze.']],
    1: [['[name=nome_struttura]','Scrivi il nome del tuo hotel.'],['form button','Salva i parametri.']],
    2: [['[form=fnuovo][name=codice]','Scrivi TRP.'],['[form=fnuovo][name=nome]','Scrivi Tripla.'],['[form=fnuovo][name=posti_base]','Imposta 2 persone nel prezzo.'],['[form=fnuovo][name=posti_max]','Imposta 3 persone.'],['[form=fnuovo][name=prezzo_base]','Inserisci 175 euro.'],['[form=fnuovo][name=supplemento_persona]','Inserisci 35 euro.'],['[form=fnuovo][name=costo_variabile]','Inserisci 28 euro.'],['button[form=fnuovo]','Premi Aggiungi.']],
    3: [['form.bar [name=tipo_id]','Scegli Tripla.'],['input[name=da]','Dal numero 401.'],['input[name=a]','Al numero 402.'],['form.bar button','Premi Crea.']],
    4: [['[form=fnuovo][name=codice]','Scrivi LS.'],['[form=fnuovo][name=nome]','Scrivi Soggiorno lungo.'],['[form=fnuovo][name=variazione_pct]','Imposta −10%.'],['[form=fnuovo][name=colazione]','Colazione inclusa.'],['[form=fnuovo][name=prezzo_colazione]','Prezzo 12 euro.'],['[form=fnuovo][name=costo_colazione]','Costo 4,50 euro.'],['[form=fnuovo][name=rimborsabile]','Lascia rimborsabile.'],['[form=fnuovo][name=giorni_cancellazione]','Inserisci 3 giorni.'],['button[form=fnuovo]','Aggiungi il piano.']],
    5: [['[form=fnuovo][name=nome]','Scrivi Congresso medico.'],['[form=fnuovo][name=dal]','Scegli una data fra un mese.'],['[form=fnuovo][name=al]','Imposta l’ultimo giorno dei tre.'],['[form=fnuovo][name=impatto_pct]','Inserisci 30%.'],['button[form=fnuovo]','Aggiungi l’evento.']],
    6: [['[form=fnuovo][name=data]','Scegli il primo giorno del congresso.'],['[form=fnuovo][name=min_notti]','Inserisci 3.'],['button[form=fnuovo]','Aggiungi la restrizione.']],
    7: [['#f-nuova [name=arrivo]','Arrivo fra due settimane.'],['#f-nuova #notti','Imposta 3 notti.'],['#f-nuova [name=adulti]','2 adulti.'],['#f-nuova [name=bambini]','1 bambino.'],['#f-nuova [name=tipo_id]','Scegli Tripla.'],['#f-nuova [name=piano_id]','Scegli Flessibile.'],['#f-nuova [name=canale_id]','Scegli Telefono.'],['#f-nuova [name=stato]','Scegli Preventivo.'],['#f-nuova [name=cognome]','Inserisci Verdi.'],['#f-nuova .riga-az button','Salva la prenotazione.']],
    8: [['main input[name=q]','Cerca la famiglia Verdi.'],['main form:has(input[value=conferma]) button','Conferma la prenotazione corretta.']],
    9: [['#f-nuova [name=arrivo]','Arrivo fra tre settimane.'],['#f-nuova #notti','Imposta 2 notti.'],['#f-nuova [name=tipo_id]','Scegli Doppia Standard.'],['#f-nuova [name=quante]','Inserisci 3 camere.'],['#f-nuova [name=gruppo]','Scrivi Coro.'],['#f-nuova [name=cognome]','Scrivi Coro di Siena.'],['#f-nuova .riga-az button','Salva le prenotazioni.']],
    10: [['main h1','Nel planner individua Verdi e trascina sulla 402.']],
    11: [['main a[href$="#alloggiati"]','Apri un arrivo di oggi.'],['#alloggiati form:has(input[value=alloggiato_da_ospite]) button','Copia i dati dell’ospite.'],['#alloggiati [name=cognome]','Registra gli altri alloggiati se presenti.'],['main form:has(input[value=check_in]) button','Esegui il check-in solo dopo aver verificato gli alloggiati.']],
    12: [['main input[name=q]','Apri una prenotazione in casa.'],['#conto [name=descrizione]','Scrivi Cena.'],['#conto [name=reparto]','Scegli Ristorante.'],['#conto [name=quantita]','Inserisci 2.'],['#conto [name=prezzo]','Inserisci 35 euro.'],['#conto [name=costo]','Inserisci 22 euro.'],['#conto form:has(input[value=addebito]) button','Registra l’addebito.']],
    13: [['main a[href$="#conto"]','Apri una partenza di oggi.'],['#conto [name=importo]','Controlla e incassa il saldo.'],['#conto form:has(input[value=pagamento]) button','Registra il pagamento.'],['main form:has(input[value=check_out]) button','Conferma il check-out.']],
    14: [['.card.sporca button[onclick*="pulita"]','Nella camera liberata, premi Pulita.']],
    15: [['main input[name=q]','Apri una prenotazione confermata futura.'],['main [name=penale]','Controlla la penale.'],['main form:has(input[value=cancella]) button','Cancella la prenotazione scelta.']],
    16: [['#dp','Osserva OTB, pickup, previsione e prezzi.']],
    17: [['#dp input[type=checkbox]','Seleziona i prossimi 14 giorni.'],['button[onclick="applica()"]','Applica i suggeriti.']],
    18: [['form[action="/revenue/simula"] select','Scegli 7 giorni.'],['form[action="/revenue/simula"] button','Simula le vendite.']],
    19: [['main h1','Leggi probabilità e motivi di cancellazione.']],
    20: [['main h1','Leggi gli indicatori del periodo.']],
    21: [['#per input[name=da]','Seleziona il mese scorso.'],['#per input[name=a]','Seleziona l’ultimo giorno del mese scorso.'],['#tu-risposta','Scrivi il RevPAR del mese scorso.']],
    22: [['#tu-risposta','Scrivi il nome completo del canale con margine per notte più basso.']],
    23: [['main h1','Osserva le informazioni scambiate.']],
    24: [['#canale','Scegli il portale.'],['button[onclick="invia(false)"]','Invia disponibilità e tariffe.']],
    25: [['#canale','Scegli il canale OTA.'],['#tipo','Scegli la tipologia.'],['#piano','Scegli il piano.'],['#arrivo','Imposta arrivo.'],['#partenza','Imposta partenza.'],['#ref','Inserisci un riferimento univoco.'],['#cognome','Inserisci un cognome fittizio.'],['button[onclick="invia(false)"]','Importa la prenotazione.']],
    26: [['#canale','Scegli lo stesso canale.'],['#ref','Inserisci lo stesso riferimento.'],['button[onclick="invia(true)"]','Ricevi cancellazione OTA.']],
    27: [['button[onclick="invia(true)"]','Simula il timeout.']],
    28: [['#registro button','Recupera la riga in errore.']],
    29: [['#tu-risposta','Descrivi i tre flussi del Channel Manager.']],
    30: [['main h1','Leggi il modello e i dati di addestramento.']],
    31: [['#tu-risposta','Spiega il significato del MAE e il periodo di validazione.']],
    32: [['#dp','Confronta le stime con il modello ML.']],
    33: [['main [name=giorni]','Scegli 7 giorni.'],['main [name=occupazione]','Inserisci 75%.'],['main [name=adr]','Inserisci 100 euro.'],['main form button','Premi Confronta.']],
    34: [['#tu-risposta','Scrivi il budget ricavi del tuo hotel.']],
    35: [['#tu-risposta','Scrivi forecast meno budget con il suo segno.']],
    36: [['main input[type=date]','Scegli un giorno con arrivi effettivi.'],['main form:has(input[type=date]) button','Premi Mostra.'],['main a[href*="formato=txt"]','Controlla le righe, poi scarica il TXT di laboratorio.'],['main a[href*="/schedine"]','Se manca un dato, correggi la schedina.']],
    37: [['main input[name=mese]','Scegli un mese di attività.'],['main select[name=ambito]','Se necessario scegli il campione didattico con schedine.'],['main form[method=get] button','Premi Mostra.'],['main a[href*="/residenze"]','Completa le residenze mancanti.'],['main a[href*="formato=istat"]','Scarica il CSV statistico.']],
    38: [['main a[href*="/documento"]','Apri una partenza da documentare.'],['main input[name=conferma]','Verifica saldo zero, IVA e schedine, poi conferma.'],['main form:has(input[name=conferma]) button','Emetti la copia LAB.']],
    39: [['main input[name=anno]','Scegli l’anno di attività.'],['main form[method=get] button','Premi Mostra.'],['main a[href*="formato=imposta"]','Scarica il prospetto annuale e confronta i trimestri.']],
    40: [['main form[action="/oggi/colleghi"] input[name=conferma]','Controlla gli arrivi e le partenze di oggi, poi spunta la casella.'],['main form[action="/oggi/colleghi"] button','Fai completare ai colleghi quelli dimostrativi.'],['main form[action="/oggi/chiusura"] input[name=conferma]','Leggi camere vendute e pratiche mancanti, poi conferma la quadratura.'],['main form[action="/oggi/chiusura"] button','Registra la chiusura giornaliera LAB.']]
  };
  let corrente = null, indice = 0, lista = [], passo = -1;
  function spegni(){if(corrente) corrente.classList.remove('mh-gl-brilla');corrente=null;}
  function visibile(e){return e && e.getClientRects().length && !e.disabled && e.type !== 'hidden';}
  function aggiorna(stato, qui){
    spegni();
    if(!stato || stato.finito || !qui){lista=[];return;}
    if(passo !== stato.indice){passo=stato.indice;indice=0;}
    if(passo===40){document.querySelectorAll('main details').forEach(d=>{if(d.querySelector('form[action="/oggi/chiusura"]'))d.open=true;});}
    if(passo===37 || passo===38){
      const selector=passo===37?'a[href*="/residenze"]':'a[href*="/documento"]';
      document.querySelectorAll('main details').forEach(d=>{if(d.querySelector(selector))d.open=true;});
    }
    lista=(campi[passo]||[]).map(([sel,testo])=>[Array.from(document.querySelectorAll(sel)).find(visibile),testo]).filter(x=>x[0]);
    indice=Math.min(indice,Math.max(0,lista.length-1));
    mostra(false);
  }
  function mostra(scroll){
    spegni();
    const box=document.getElementById('mh-gl-nota');
    if(!box)return;
    const item=lista[indice];
    box.hidden=!item;
    if(!item)return;
    corrente=item[0];corrente.classList.add('mh-gl-brilla');
    box.querySelector('span').textContent=item[1];box.querySelector('button').hidden=lista.length<=1;
    if(scroll)corrente.scrollIntoView({block:'center',behavior:'smooth'});
  }
  window.guidaOperativa={aggiorna,spegni,prossimo(){indice=(indice+1)%Math.max(1,lista.length);mostra(true);},mostra(){mostra(true);}};
})();
