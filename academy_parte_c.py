"""Parte C: fiscalità, adempimenti e accertamento finale su dati del PMS Academy."""
from datetime import date,timedelta
from decimal import Decimal
import json
import hotel as h
import academy_fiscale as f
from academy import academy_attiva,oggi_lavoro
from academy_parte_a import Lezione,caso as caso_a,progressi as progressi_a
from academy_parte_b import fatti as fatti_b,caso as caso_b
from adempimenti_lab import documento_valido,statistiche,riepilogo_fiscale
from models import (db,Impostazione,ProgressoAcademy,DocumentoAcademyC,ValutazioneAcademyC,
                    Prenotazione,MovimentoPosLab,ComandaLab,ResidenzaLab,NotaCreditoLab,DettaglioCreditoLab,EsitoFiscaleLab)

FLAG='academy_fiscale_attivo'
CLIENTE='Paolo Neri LAB'
INDIRIZZO='Via Esempio 1'
IDENT='LAB-NERI001'
MOTIVO='Rettifica tariffa LAB C03'
LEZIONI=(
    Lezione('C01','Documento commerciale e POS–RT','Distingui incasso, certificazione del corrispettivo e collegamento logico.'),
    Lezione('C02','Alloggiati e movimento ISTAT','Registra le residenze, conta arrivi e presenze effettive e consulta il campione.'),
    Lezione('C03','Fattura elettronica e nota di credito','Emetti un documento dal conto chiuso, simula l’esito e conserva la nota separata.'),
    Lezione('C04','Fattura alla PA e split payment','Distingui totale fattura, corrispettivo e IVA nel caso ipotetico di scissione dei pagamenti.'),
    Lezione('C05','TD17: commissione del portale estero','Integra il documento del prestatore UE collegato alla commissione B10.'),
    Lezione('C06','Imposta di soggiorno e quadratura','Riconcilia il conto, i documenti e l’imposta, senza duplicare incassi.'),
)
INDICE={l.codice:l for l in LEZIONI}

def fatti(uid):
    return {r.codice:json.loads(r.evidenza) for r in ProgressoAcademy.query.filter_by(utente_id=uid).filter(ProgressoAcademy.codice.in_(tuple(INDICE))).all()}

def disponibile(uid):
    return len(progressi_a(uid))==12 and len(fatti_b(uid))==12

def attivo():
    return academy_attiva() and Impostazione.leggi(FLAG)=='1'

def _p(ident):
    return Prenotazione.query.filter_by(id=ident).first()

def _stato(uid):
    a=caso_a(); b=caso_b()
    if not (a and b and disponibile(uid)):
        raise ValueError('Completa prima A01–A12 e B01–B12 nei rispettivi casi.')
    usc=_p(a['uscita'])
    pos=progressi_a(uid).get('A09',{})
    banco=ComandaLab.query.filter_by(id=pos.get('banco'),modalita='immediato',stato='chiusa').first()
    mov=MovimentoPosLab.query.filter_by(comanda_id=banco.id,tipo='incasso').first() if banco else None
    storno=MovimentoPosLab.query.filter_by(comanda_id=banco.id,tipo='storno').first() if banco else None
    b10=fatti_b(uid).get('B10',{})
    ota=_p(b10.get('prenotazione_id'))
    if (not usc or usc.stato!='partita' or not usc.checkout_il or len(usc.alloggiati)!=2 or
        f.denaro(h.conto(usc)['saldo'])!=0 or not mov or storno or f.denaro(mov.importo)!=Decimal('27.50') or
        mov.metodo not in ('carta','contanti') or not ota or ota.rif_canale!='ACADEMY-B09' or ota.canale_id!=b10.get('canale_id') or
        b10.get('portale')!='Portale estero LAB B' or f.denaro(b10.get('base'))!=120 or f.denaro(b10.get('commissione'))!=18 or
        f.denaro(b10.get('commissione_pct'))!=15):
        raise ValueError('I record sorgente A06, A09 e B10 non sono coerenti. Verifica le operazioni prima di proseguire.')
    return a,usc,mov,b10,ota

def prepara(uid):
    if not academy_attiva():raise ValueError('Percorso disponibile solo in Academy.')
    h.blocca_spazio()
    _stato(uid)
    Impostazione.scrivi(FLAG,'1')

def registro(codice):
    r=DocumentoAcademyC.query.filter_by(codice=codice).first()
    return (r,json.loads(r.snapshot)) if r else (None,None)

def _saldo_neri(p):
    s=riepilogo_fiscale(p)
    return f.denaro(s['tassa']['totale']),f.denaro(s['totale']),f.denaro(s['pagato'])

def campione(uid):
    a,p,*_=_stato(uid)
    arr=p.checkin_il.date()
    return statistiche(arr,p.checkout_il.date()+timedelta(days=1),oggi=oggi_lavoro(),prenotazioni_ids=[p.id])

def _documento_neri(p):
    d=documento_valido(p.id)
    snap=json.loads(d.snapshot) if d else {}
    cli=snap.get('cliente_fiscale',{})
    notes=NotaCreditoLab.query.filter_by(documento_id=d.id).all() if d else []
    esito=EsitoFiscaleLab.query.filter_by(documento_id=d.id).order_by(EsitoFiscaleLab.id.desc()).first() if d else None
    det=DettaglioCreditoLab.query.filter_by(nota_id=notes[0].id).first() if len(notes)==1 else None
    ok=(d and snap.get('tipo_documento')=='elettronica' and cli==dict(nome=CLIENTE,indirizzo=INDIRIZZO,paese='IT',identificativo=IDENT,categoria='privato')
        and f.denaro(snap['servizi'])==240 and f.denaro(snap['saldo'])==0 and
        f.denaro(snap['tassa']['totale'])==f.denaro(h.tassa(p)['totale']) and
        f.denaro(snap['totale'])==f.denaro(snap['pagato']) and esito and esito.stato=='accettato')
    nota_ok=ok and det and notes[0].motivo==MOTIVO and f.denaro(notes[0].importo)==11 and det.aliquota==10 and det.imponibile==10 and det.iva==1
    return d,snap,notes, bool(nota_ok)

def _corrente(uid):
    xs=fatti(uid)
    return next((l for l in LEZIONI if l.codice not in xs),None)

def _registra(codice,snap):
    r,prima=registro(codice)
    if r:
        if prima!=snap:raise ValueError('Documento LAB già registrato; non può essere riscritto.')
        return r
    r=DocumentoAcademyC(codice=codice,numero=f'ACADEMY-{codice}-001',giorno=oggi_lavoro(),snapshot=json.dumps(snap,ensure_ascii=False))
    db.session.add(r);db.session.flush()
    return r

def crea_registro(uid,codice,dati):
    h.blocca_spazio()
    if not attivo() or not disponibile(uid):raise ValueError('Prepara prima la Parte C.')
    l=_corrente(uid)
    if not l or l.codice!=codice:raise ValueError('Completa prima la lezione corrente.')
    a,p,mov,b10,ota=_stato(uid)
    if codice=='C01':
        elettronico=f.denaro(mov.importo) if mov.metodo=='carta' else f.denaro(0)
        if (dati.get('pos')!='LAB-POS-01' or dati.get('rt')!='LAB-RT-01' or dati.get('collegamento')!='logico'
            or dati.get('metodo')!=mov.metodo or f.denaro(dati.get('elettronico'))!=elettronico or f.denaro(dati.get('corrispettivo'))!=mov.importo):
            raise ValueError('Controlla associazione logica, metodo effettivo, corrispettivo e quota elettronica.')
        snap=dict(avviso=f.AVVISO,pos='LAB-POS-01',rt='LAB-RT-01',collegamento='logico',metodo=mov.metodo,
                  movimento_id=mov.id,comanda_id=mov.comanda_id,corrispettivo=str(mov.importo),elettronico=str(elettronico))
    elif codice=='C04':
        snap=f.split_payment('500','10')
        if (dati.get('formato')!='FPA12' or dati.get('esigibilita')!='S' or
            not _valori(dati,snap,('imponibile','aliquota','iva','totale','pagamento_fornitore','iva_erario'))):
            raise ValueError('Verifica FPA12, S, imponibile, IVA, totale, pagamento all’albergo e IVA separata.')
    elif codice=='C05':
        snap=f.td17(b10['commissione'],'22')
        if (dati.get('tipo')!='TD17' or dati.get('formato')!='FPR12' or
            not _valori(dati,snap,('imponibile','aliquota','iva','totale','pagamento_fornitore'))):
            raise ValueError('Usa solo la commissione B10, non i 120 € della prenotazione; calcola IVA 22%.')
        snap.update(prenotazione_id=ota.id,canale_id=ota.canale_id,evidenza_b10=b10)
    else:raise ValueError('Azione non prevista.')
    return _registra(codice,snap)

def _valori(dati,snap,campi):
    return all(f.denaro(dati.get(k))==f.denaro(snap[k]) for k in campi)

def valida(uid,codice,risposta=''):
    a,p,mov,b10,ota=_stato(uid)
    def esito(ok,msg,**details):
        return bool(ok),'Operazione riscontrata nel PMS.' if ok else msg,{'codice':codice,**details}
    if codice=='C01':
        r,s=registro(codice)
        return esito(r and s['movimento_id']==mov.id and s['metodo']==mov.metodo and f.denaro(s['corrispettivo'])==mov.importo,
                     'Registra l’associazione logica del POS al RT e la quadratura del movimento A09.',registro_id=r.id if r else None)
    if codice=='C02':
        rows,missing=campione(uid)
        atteso=[('Germania','',1,1),('Italia','Toscana',1,1)]
        nomi={a.nome:(ResidenzaLab.query.filter_by(alloggiato_id=a.id).first()) for a in p.alloggiati}
        ok=not missing and rows==atteso and nomi.get('Paolo') and nomi['Paolo'].paese=='Italia' and nomi.get('Anna') and nomi['Anna'].paese=='Germania'
        return esito(ok and _risposta(risposta,2),'Salva le due residenze del caso Neri e inserisci il totale delle presenze (persone-notte) del campione.',prenotazione_id=p.id,righe=rows,presenze=2)
    if codice=='C03':
        d,s,notes,ok=_documento_neri(p)
        return esito(ok,'Emetti fattura elettronica LAB per Neri, registra esito accettato e una sola nota di credito di 11 € lordi al 10%.',documento_id=d.id if d else None,nota_id=notes[0].id if len(notes)==1 else None)
    if codice in ('C04','C05'):
        r,s=registro(codice)
        ok=bool(r and (s==f.split_payment('500','10') if codice=='C04' else
                 s.get('prenotazione_id')==ota.id and s.get('evidenza_b10')==b10 and
                 all(s.get(k)==v for k,v in f.td17(b10['commissione'],'22').items())))
        return esito(ok,'Completa il registro fiscale simulato, controllando tutti gli importi.',registro_id=r.id if r else None)
    if codice=='C06':
        d,s,notes,ok=_documento_neri(p)
        tassa,totale,pagato=_saldo_neri(p)
        atteso=f.denaro(Decimal(a['tassa'])*2)
        return esito(ok and tassa==atteso and totale==pagato==f.denaro(s['totale']) and _risposta(risposta,tassa),
                     'Riconcilia il conto originario, la nota di credito di 11 € (senza rimborso automatico) e l’imposta separata.',
                     prenotazione_id=p.id,tassa=str(tassa),totale=str(totale),incassato=str(pagato),netto_documentale=str(totale-11))
    return esito(False,'Lezione non disponibile.')

def _risposta(raw,val):
    try:return f.denaro(raw)==f.denaro(val)
    except ValueError:return False

def verifica(uid,codice,risposta=''):
    if not disponibile(uid) or not attivo():return 409,'Prepara il caso C dopo A e B.'
    h.blocca_spazio(); xs=fatti(uid)
    if codice in xs:return 200,'Lezione già verificata.'
    l=_corrente(uid)
    if not l or l.codice!=codice:return 409,'Completa prima la lezione corrente.'
    ok,msg,prove=valida(uid,codice,risposta)
    if not ok:return 422,msg
    db.session.add(ProgressoAcademy(utente_id=uid,codice=codice,giorno=oggi_lavoro(),evidenza=json.dumps(prove,ensure_ascii=False)))
    db.session.flush()
    return 200,msg

def guida(uid):
    from flask import url_for
    xs=fatti(uid);l=_corrente(uid); sbloccata=disponibile(uid)
    r=dict(parte='C',verifica_endpoint='academy_c.verifica_lezione',lezione=l,fatti=xs,codici=LEZIONI,
           sbloccata=sbloccata,pronto=sbloccata and attivo(),passi=[],link=[],risposta=False,pending=[])
    if not r['pronto'] or not l:return r
    try:a,p,mov,b10,ota=_stato(uid)
    except ValueError as exc:
        r['passi']=[str(exc)];return r
    def para(*p):r['passi'].extend(p)
    def link(label,endpoint='academy_c.fiscale',**kw):r['link'].append((label,url_for(endpoint,**kw)))
    def risp(label):r.update(risposta=True,etichetta_risposta=label)
    if l.codice=='C01':
        para('Per le operazioni soggette a corrispettivi telematici, il collegamento POS–RT dal 2026 è un’associazione logica dei dispositivi nella procedura del portale Fatture e Corrispettivi, non un cavo. Il POS registra il pagamento; il RT certifica il corrispettivo. La ricevuta del POS non sostituisce il documento commerciale.',
             f'Comanda A09 n. {mov.comanda_id}, movimento {mov.id} del {mov.giorno:%d/%m/%Y}: 27,50 €, metodo effettivo {mov.metodo}. Nel registro C01 usa POS LAB-POS-01 e RT LAB-RT-01; collegamento logico. Indica corrispettivo 27,50 e solo la quota pagata con carta: se contanti è zero. Non incassare di nuovo.')
        link('Associazione POS–RT simulata'); link('Movimento POS','laboratorio_avanzato.pos')
    elif l.codice=='C02':
        para(f'Caso Neri {p.codice}, due adulti, arrivo effettivo {p.checkin_il:%d/%m/%Y}, partenza {p.checkout_il:%d/%m/%Y}. Apri Residenze ISTAT: Paolo residente in Italia, Toscana; Anna residente in Germania (regione vuota). Salva.',
             'Alloggiati Web riguarda la pubblica sicurezza e le schedine; ISTAT riguarda la rilevazione di arrivi e pernottamenti per residenza, non cittadinanza. Consulta il campione Neri: ciascun ospite ha trascorso una notte. Scarica il CSV LAB e riporta il totale delle persone-notte; non rappresenta l’intero hotel.')
        link('Residenze Neri','adempimenti.residenze',pid=p.id);link('Campione ISTAT','academy_c.istat');link('Adempimenti mensili','adempimenti.pagina',mese=p.arrivo.strftime('%Y-%m'));risp('Totale presenze nel campione')
    elif l.codice=='C03':
        tassa,totale,pagato=_saldo_neri(p)
        para(f'Prenotazione Neri {p.codice}: 240,00 € di servizi IVA inclusa, imposta separata {tassa:.2f} €, totale e incassato {totale:.2f} €. Saldo zero. I prospetti A10 sono ripartizioni, non ulteriori vendite.',
             f'Apri Documento fiscale. Tipo elettronica, categoria privato, nome {CLIENTE}, indirizzo {INDIRIZZO}, paese IT, identificativo {IDENT}. Conferma copia; registra esito Accettato simulato (motivo: Esito LAB C03).',
             f'Poi nota di credito: aliquota 10%, lordo 11,00 € (imponibile 10, IVA 1), motivo esatto {MOTIVO}. Non annullare la fattura; non rimborsare automaticamente. Consulta l’estratto XML FPR12 didattico dal registro C.')
        link('Fattura Neri e nota di credito','adempimenti.documento',pid=p.id);link('Registro ed estratti XML')
    elif l.codice=='C04':
        para('Caso autonomo ipotetico: Comune Esempio LAB, ordine LAB-ORDINE-PA-01, servizio alberghiero imponibile 500,00 €, IVA 10%. Assumi che l’ente rientri nel regime di scissione dei pagamenti. Non è una previsione normativa per il 2027.',
             'Nel registro seleziona FPA12, esigibilità S. Calcola IVA, totale documento, corrispettivo dovuto all’albergo e IVA separata dell’ente. Conferma e scarica l’estratto XML. Non registrare incassi nel folio.')
        link('Fattura PA simulata')
    elif l.codice=='C05':
        para(f'Prenotazione B09 {ota.codice}, portale sintetico UE (Irlanda, nessuna stabile organizzazione in Italia). Fattura fornitore LAB-OTA-B10, servizio commissione: base {b10["commissione"]} € dal B10, non {b10["base"]} € del soggiorno. Aliquota ipotizzata 22%; integrazione TD17, formato FPR12.',
             'Calcola IVA da assolvere e totale dimostrativo; al portale è dovuta la sola commissione. La detraibilità effettiva non è assunta. Non è una seconda vendita e non si registra un nuovo costo nel folio. Conferma l’estratto XML senza invio.')
        link('Integrazione TD17')
    elif l.codice=='C06':
        tassa,totale,pagato=_saldo_neri(p)
        para(f'Caso Neri {p.codice}: 2 adulti × 1 notte × tariffa {a["tassa"]} €. Confronta il conto con la fattura C03 e la nota di credito di 11 €. Il totale documentale dopo nota diminuisce, l’incasso del PMS resta {pagato:.2f} € fino a un rimborso realmente registrato. La nota non riduce l’imposta di soggiorno.',
             'Nel registro confronta le cifre, poi in Adempimenti il prospetto dell’imposta per l’anno della partenza. Riporta esclusivamente l’imposta Neri, non il totale della struttura.')
        link('Quadratura fiscale');link('Imposta annuale','adempimenti.pagina',anno=p.checkout_il.year,mese=p.checkout_il.strftime('%Y-%m'));risp('Imposta Neri in euro')
    return r

# Domande con risposte e spiegazioni sul server. L'HTML non include la soluzione prima del tentativo.
QUIZ=(
 ('q1','Il POS sostituisce il documento commerciale?',('Sì','No: attestazione del pagamento e certificazione sono distinte','Solo in contanti'),1,'Pagamento e certificazione sono distinti.'),
 ('q2','Cosa misura una presenza ISTAT?',('Una persona-notte','Una camera disponibile','Un preventivo'),0,'Una persona che pernotta una notte equivale a una presenza.'),
 ('q3','Lo stop sale sul canale OTA chiude automaticamente il diretto?',('Sì','Solo in alta stagione','No, se il diretto è aperto'),2,'Lo stop sale può essere specifico del canale.'),
 ('q4','Due stagioni con tariffa specifica sovrapposta: quale vince?',('Quella con priorità maggiore','Sempre quella più vecchia','La media'),0,'Il listino Academy usa la priorità maggiore.'),
 ('q5','Una fattura emessa con errore va riscritta?',('Sì','No: si conserva la traccia e si usa rettifica/nota appropriata','Si cancella l’incasso'),1,'La correzione non distrugge lo storico.'),
 ('q6','Nel caso ipotetico di split payment chi versa l’IVA separata?',('L’ente destinatario','Il turista','Il portale'),0,'La PA versa separatamente l’imposta nell’ipotesi del caso.'),
 ('q7','TD17 nel caso B10 si calcola su:',('Il prezzo soggiorno','L’imposta di soggiorno','La commissione del portale'),2,'La base è il servizio acquistato dal portale.'),
 ('q8','Il check-out in formazione è consentito con credito residuo?',('Sì','No: occorre saldo zero','Solo quando è piccolo'),1,'Anche il credito va gestito prima della chiusura.'),
 ('q9','RevPAR significa:',('Ricavo camere per camera disponibile','Ricavo per ospite in arrivo','Margine netto'),0,'RevPAR = ricavi camere / camere disponibili.'),
 ('q10','Una nota di credito registra automaticamente un rimborso?',('Sì','No','Solo se elettronica'),1,'Il rimborso è un distinto movimento di pagamento.'),
)

GLOSSARIO=(
 ('PMS','Property Management System: gestionale operativo della struttura.'),
 ('Folio','Conto del soggiorno: pernottamenti, servizi, tassa e pagamenti.'),
 ('ADR','Ricavo camere diviso camere vendute, con criteri di ricavo coerenti.'),
 ('RevPAR','Ricavo camere diviso camere disponibili; ADR × occupazione.'),
 ('GOP / GOPPAR','Risultato operativo lordo / risultato operativo lordo per camera disponibile.'),
 ('USALI','Schema di reporting economico per reparti alberghieri.'),
 ('OTA / Channel Manager','Portale di vendita / coordinamento inventario, tariffe e prenotazioni.'),
 ('ARI','Availability, Rates, Inventory: disponibilità, tariffe e inventario; incluse regole di vendita.'),
 ('OTB / Pickup','Venduto alla data di osservazione / nuove vendite nette in un periodo.'),
 ('MLOS / CTA / CTD','Minimo soggiorno / chiusura agli arrivi / chiusura alle partenze.'),
 ('Stop sale','Blocco delle vendite, anche per singolo canale.'),
 ('Allotment / Release','Quota riservata e termine per liberare le camere non vendute.'),
 ('Overbooking / No-show','Prenotazioni oltre la capacità / mancata presentazione.'),
 ('Housekeeping','Gestione pulizie, stato delle camere e disponibilità operativa.'),
 ('POS / RT','Strumento di pagamento elettronico / registratore telematico per i corrispettivi.'),
 ('Alloggiati / ISTAT','Schedine di pubblica sicurezza / rilevazione del movimento turistico.'),
 ('Imposta di soggiorno','Tributo locale separato dai servizi soggetti a IVA, secondo le regole del caso.'),
 ('FPR12 / FPA12','Codici formato fatturazione elettronica privati / pubblica amministrazione.'),
 ('TD01 / TD04 / TD17','Fattura / nota di credito / integrazione o autofattura per servizi esteri.'),
 ('Split payment','Scissione del pagamento dell’imponibile e dell’IVA, quando applicabile.'),
 ('Reverse charge','Assolvimento IVA da parte del destinatario nei casi previsti.'),
 ('Budget / Forecast','Piano obiettivo / previsione aggiornata sulla base dei dati.'),
 ('MAE','Errore medio assoluto, da confrontare con una baseline.'),
)

def valutazione(uid,tipo):
    return ValutazioneAcademyC.query.filter_by(utente_id=uid,tipo=tipo).order_by(ValutazioneAcademyC.superata.desc(),ValutazioneAcademyC.id.desc()).first()

def completa(uid):
    return disponibile(uid) and attivo() and len(fatti(uid))==6

def _salva_valutazione(uid,tipo,punti,massimo,superata,evidenza):
    r=ValutazioneAcademyC(utente_id=uid,tipo=tipo,giorno=oggi_lavoro(),punteggio=punti,massimo=massimo,
                        superata=superata,evidenza=json.dumps(evidenza,ensure_ascii=False))
    db.session.add(r);db.session.flush();return r

def quiz(uid,dati):
    h.blocca_spazio()
    if not completa(uid):raise ValueError('Completa C01–C06 prima del quiz.')
    old=valutazione(uid,'quiz')
    if old and old.superata:return old
    xs=[]
    for ident,dom,opz,sol,spiega in QUIZ:
        try: scelta=int(dati.get(ident,''))
        except (ValueError,TypeError):raise ValueError('Rispondi a tutte le domande.')
        if not 0<=scelta<len(opz):raise ValueError('Risposta non valida.')
        xs.append(dict(id=ident,domanda=dom,scelta=opz[scelta],corretta=opz[sol],ok=scelta==sol,spiegazione=spiega))
    punti=sum(x['ok'] for x in xs)
    return _salva_valutazione(uid,'quiz',punti,len(QUIZ),punti>=8,xs)

def prova_dati(uid):
    a,p,mov,b10,ota=_stato(uid)
    d,s,notes,ok=_documento_neri(p)
    if not ok:raise ValueError('La fattura e la nota C03 devono essere in vigore.')
    _,pa=registro('C04');_,td=registro('C05')
    if not pa or not td:raise ValueError('Mancano i documenti C04/C05.')
    tassa,totale,pagato=_saldo_neri(p)
    from controllo import budget_forecast
    _,budget=budget_forecast(oggi_lavoro(),7,75.0,100.0)
    return (
      ('netto_neri',f'Conto Neri totale {totale:.2f} €, nota credito 11 €: totale documentale netto (imposta compresa)',totale-11),
      ('tassa',f'Neri: 2 adulti × 1 notte × {a["tassa"]} €: imposta di soggiorno',tassa),
      ('ota_netto',f'B09 soggiorno {b10["base"]} €, commissione {b10["commissione"]} €: ricavo dopo commissione',f.denaro(b10['netto'])),
      ('iva_td17',f'TD17 commissione {td["imponibile"]} € e aliquota {td["aliquota"]}%: IVA da assolvere',f.denaro(td['iva'])),
      ('pa_pagamento',f'C04 imponibile {pa["imponibile"]} €, IVA {pa["aliquota"]}%: pagamento dovuto all’albergo nel caso split',f.denaro(pa['pagamento_fornitore'])),
      ('budget',f'Parte D: {budget["cap"]} camere-notte disponibili nei prossimi 7 giorni, obiettivo occupazione 75%, ADR netto 100 €: budget camere',f.denaro(budget['budget'])),
    )

def prova(uid,dati):
    h.blocca_spazio()
    q=valutazione(uid,'quiz')
    if not completa(uid) or not q or not q.superata:raise ValueError('Supera prima il quiz.')
    old=valutazione(uid,'prova')
    if old and old.superata:return old
    # Verifica di nuovo i record: non basta una risposta numerica copiata.
    for l in LEZIONI:
        risposta=2 if l.codice=='C02' else fatti(uid)['C06']['tassa'] if l.codice=='C06' else ''
        if not valida(uid,l.codice,risposta)[0]:raise ValueError(f'Il record {l.codice} non è più coerente: correggilo prima della prova.')
    xs=[]
    for k,dom,atteso in prova_dati(uid):
        valore=f.denaro(dati.get(k))
        xs.append(dict(id=k,domanda=dom,risposta=str(valore),atteso=str(atteso),ok=valore==atteso))
    punti=sum(x['ok'] for x in xs)
    return _salva_valutazione(uid,'prova',punti,len(xs),punti==len(xs),xs)
