"""Introduzioni per le nove lezioni: contenuto formativo, non nuovi passi di avanzamento."""

INTRODUZIONI = [
    ('Conosciamo il nostro hotel', 'Benvenuto all’Hotel Le Logge! Iniziamo come responsabili della struttura: prima di vendere una camera dobbiamo definire quali camere esistono, cosa offrono e quanto costa gestirle.', ['Esplorare arrivi, partenze e occupazione.', 'Personalizzare i parametri della struttura.', 'Configurare tipologie e camere.'], 'Avrai una struttura pronta per essere venduta nel PMS.'),
    ('Costruiamo le regole commerciali', 'Ora pensiamo come un revenue manager: non tutte le notti e non tutti i clienti hanno lo stesso valore. Imposteremo le condizioni che governano le vendite.', ['Definire un piano tariffario.', 'Registrare un evento che aumenta la domanda.', 'Impostare un soggiorno minimo.'], 'Saprai spiegare come le regole influenzano disponibilità, prezzo e margine.'),
    ('Dal preventivo alla prenotazione', 'Entriamo nel reparto prenotazioni. Una richiesta deve diventare una prenotazione coerente con le camere libere, anche quando riguarda più persone o più camere.', ['Preparare e confermare un preventivo.', 'Prenotare più camere per un gruppo.', 'Modificare l’assegnazione nel planner.'], 'Vedrai come le prenotazioni occupano la disponibilità reale.'),
    ('Una giornata al ricevimento', 'Adesso siamo al front office: dall’arrivo dell’ospite al conto di partenza, ogni reparto deve conoscere lo stato corretto della camera.', ['Registrare alloggiati e check-in.', 'Addebitare extra, incassare e fare check-out.', 'Gestire pulizia e cancellazioni.'], 'Saprai seguire il soggiorno completo e il passaggio delle informazioni fra reparti.'),
    ('Revenue Management e DynaPrice', 'Una camera invenduta non può essere recuperata il giorno dopo. Impareremo a leggere la domanda e a modificare i prezzi senza ignorare il margine.', ['Leggere OTB, pickup, forecast e suggerimenti.', 'Applicare prezzi nel simulatore e confrontare le vendite.', 'Valutare il rischio di cancellazione.'], 'Saprai motivare una scelta tariffaria invece di affidarti a un numero opaco.'),
    ('Misuriamo i risultati', 'Ora ragioniamo da direttori: un hotel con molte camere occupate non è necessariamente redditizio. Leggeremo gli indicatori economici su dati reali dell’esercizio.', ['Interpretare ADR, RevPAR, GOP e USALI.', 'Calcolare il RevPAR del mese scorso.', 'Confrontare il margine dei canali.'], 'Saprai spiegare quali vendite producono ricavi e quali lasciano margine.'),
    ('PMS e portali devono parlare tra loro', 'Ci spostiamo nel Channel Manager. Se disponibilità e tariffe non sono sincronizzate, rischiamo di vendere una camera due volte. Qui i portali sono simulati.', ['Sincronizzare disponibilità, tariffe e restrizioni.', 'Ricevere prenotazioni e cancellazioni OTA.', 'Controllare e recuperare un errore di sincronizzazione.'], 'Saprai seguire l’intero flusso bidirezionale senza collegamenti a portali reali.'),
    ('Il Machine Learning come assistente', 'L’algoritmo usa la storia delle vendite per fare previsioni, ma non conosce il futuro. Ti guiderò nella verifica dell’errore prima di fidarti del suggerimento.', ['Leggere la dashboard del modello.', 'Confrontare MAE e baseline sui dati di validazione.', 'Confrontare la previsione con DynaPrice.'], 'Saprai riconoscere quando il modello è utile e quando non lo è.'),
    ('La decisione del direttore', 'Un direttore deve anticipare il risultato, non limitarsi a leggere il passato. Ora costruiremo il confronto fra obiettivo e forecast dei ricavi camere.', ['Impostare orizzonte, occupazione e ADR obiettivo.', 'Leggere il budget calcolato sul tuo hotel.', 'Interpretare lo scostamento con il suo segno.'], 'Saprai usare una previsione per valutare una decisione commerciale senza applicarla automaticamente.'),
]


def introduzione(i):
    titolo, testo, obiettivi, risultato = INTRODUZIONI[i]
    return dict(titolo=titolo, testo=testo, obiettivi=obiettivi, risultato=risultato)


# Indicazioni di senso associate ai titoli (non usate per calcolare né sbloccare i passi).
PERCHE = [
    'Il cruscotto è la fotografia del lavoro di oggi e della domanda futura.',
    'I parametri identificano l’hotel e governano i calcoli economici.',
    'Tipologia, capienza, listino e costo sono alla base della vendita e del margine.',
    'Solo le camere effettivamente censite contribuiscono alla capacità disponibile.',
    'I piani tariffari collegano prezzo, servizi e regole di cancellazione.',
    'Gli eventi costituiscono un segnale di domanda utile alla previsione.',
    'Un soggiorno minimo può proteggere le notti adiacenti a un picco.',
    'Il preventivo permette di confrontare prezzo e disponibilità prima della conferma.',
    'La conferma rende impegnata la disponibilità della camera.',
    'I gruppi richiedono disponibilità coordinata su più camere e più notti.',
    'Il planner deve riflettere la camera effettivamente assegnata.',
    'Il check-in registra lo stato in casa della prenotazione; Housekeeping mantiene lo stato di pulizia della camera.',
    'Gli extra vanno attribuiti al reparto giusto per leggere ricavi e costi.',
    'Il check-out chiude il soggiorno e verifica il saldo del conto.',
    'Lo stato di pulizia permette alla reception di sapere se può assegnare la camera.',
    'La cancellazione libera disponibilità e può produrre una penale.',
    'OTB, pickup e previsione spiegano perché viene suggerita una tariffa.',
    'Applicare il suggerimento in un ambiente didattico permette di osservarne gli effetti.',
    'La simulazione rende visibile il compromesso tra occupazione e prezzo medio.',
    'Il rischio di cancellazione aiuta a stimare la domanda effettiva, non garantisce il risultato.',
    'Gli indicatori mettono in relazione ricavi, capacità, prezzi e margini.',
    'Il RevPAR confronta il ricavo con tutte le camere disponibili, non solo quelle vendute.',
    'Il canale con più prenotazioni non coincide necessariamente con quello più redditizio.',
    'I flussi ARI e le prenotazioni devono mantenere coerenti PMS e portali.',
    'Il calendario sincronizzato evita che il canale offra prezzi o camere obsoleti.',
    'Un riferimento univoco impedisce di importare due volte la stessa prenotazione.',
    'La cancellazione OTA deve liberare la capacità impegnata nel PMS.',
    'Un errore tracciato consente di individuare una sincronizzazione non conclusa.',
    'Il recupero aggiorna lo stato senza perdere traccia dell’errore precedente.',
    'Spiegare i tre flussi dimostra di aver compreso la sincronizzazione.',
    'Un modello richiede sufficienti dati storici e incorpora segnali di calendario.',
    'Un errore misurato su dati non usati per addestrare il modello permette un confronto corretto.',
    'Una previsione è un supporto alla decisione, non un comando automatico di prezzo.',
    'Definire lo stesso orizzonte rende confrontabili budget, OTB e forecast.',
    'Il budget collega capacità disponibile, occupazione obiettivo e prezzo medio netto.',
    'Lo scostamento con il suo segno indica se il forecast è sopra o sotto l’obiettivo.',
]

INTRODUZIONI.append(('Chiudiamo il soggiorno e prepariamo i dati istituzionali', 'La reception ha concluso il soggiorno; ora la direzione deve controllare i dati, non inviarli. Lavoriamo su documenti di laboratorio, con ospiti fittizi.', ['Verificare le schedine Alloggiati.', 'Distinguere residenza e cittadinanza nei flussi statistici.', 'Riconciliare documento e imposta di soggiorno.', 'Chiudere la giornata con arrivi, partenze e incassi in ordine.'], 'Avrai completato cinque verifiche operative senza trasmettere dati agli enti.'))
PERCHE.extend(['Le schedine descrivono gli ospiti effettivamente arrivati.', 'La statistica ricettiva usa la residenza e i pernottamenti trascorsi.', 'Il documento emesso congela gli importi riconciliati.', 'La quadratura confronta imposta, pernottamenti ed esenzioni.',
               'La chiusura fotografa camere vendute e incassi: funziona solo se ogni arrivo e ogni partenza sono già stati registrati.'])
