"""PMS Academy, Parte A. Casi sintetici e verifiche su record operativi, non su clic."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import json

import hotel as h
from academy import academy_attiva, oggi_lavoro
from models import (db, CasoAcademyA, ProgressoAcademy, Prenotazione, Ospite, Alloggiato, Camera,
                    Canale, PianoTariffario, TipoCamera, StornoAddebitoLab, Addebito,
                    ManutenzioneLab, ConsuntivoManutenzioneLab, ComandaLab, MovimentoPosLab,
                    TurnoCassaLab, ContoPaganteLab, DocumentoPaganteLab, GruppoLab,
                    GruppoPrenotazioneLab, RoomingGruppoLab, ChiusuraGiornataLab)

GRUPPO = 'Academy A11 Toscana Meeting'
REFERENTE = 'Alice Demo'
AZIENDA = 'Academy A10 Azienda'
OSPITE = 'Academy A10 Ospite'
TICKET = 'Academy A08 controllo climatizzatore'
BANCO = 'Academy A09 banco'
CAMERA_POS = 'Academy A09 degustazione'
ERRORE_EXTRA = 'Academy A06 extra errato'
EXTRA = 'Academy A06 servizio corretto'


@dataclass(frozen=True)
class Lezione:
    codice: str
    titolo: str
    obiettivo: str


LEZIONI = (
    Lezione('A01', 'Preventivo e prenotazione', 'Trasforma una richiesta in una vendita confermata con camera disponibile.'),
    Lezione('A02', 'Variazione soggiorno e prezzo', 'Gestisci un cambio date valutando le due alternative di prezzo.'),
    Lezione('A03', 'Overbooking: trova una soluzione', 'Rispetta l’inventario e riproteggi una prenotazione eccedente.'),
    Lezione('A04', 'Check-in della famiglia', 'Verifica room readiness e registrazione di tutti gli alloggiati.'),
    Lezione('A05', 'Imposta di soggiorno ed esenzioni', 'Distingui persone tassate ed esenti, usando i dati effettivi.'),
    Lezione('A06', 'Storno, saldo e check-out', 'Correggi un addebito mantenendo la traccia e chiudi un conto a zero.'),
    Lezione('A07', 'Housekeeping e camera pronta', 'Rendi di nuovo vendibile la camera dopo la partenza.'),
    Lezione('A08', 'Manutenzione e consuntivo', 'Apri, assegna e chiudi un intervento confrontando preventivo e costo effettivo.'),
    Lezione('A09', 'POS, cassa e addebiti in camera', 'Distingui incasso immediato e trasferimento al folio.'),
    Lezione('A10', 'Conti paganti e quadratura', 'Attribuisci prestazioni, imposta e incassi senza creare nuovi ricavi.'),
    Lezione('A11', 'Gruppo e rooming list', 'Conferma due camere e riconcilia l’elenco nominativo con il PMS.'),
    Lezione('A12', 'No show, quadratura e chiusura', 'Chiudi il giorno operativo e verifica l’avanzamento del calendario.'),
)
INDICE = {l.codice: l for l in LEZIONI}


def caso():
    r = CasoAcademyA.query.first()
    return json.loads(r.dati) if r else None


def progressi(uid):
    return {r.codice: json.loads(r.evidenza) for r in ProgressoAcademy.query.filter_by(utente_id=uid).filter(ProgressoAcademy.codice.in_(tuple(INDICE))).all()}


def prossimo(uid):
    fatti = progressi(uid)
    return next((l for l in LEZIONI if l.codice not in fatti), None)


def _p(ident):
    return Prenotazione.query.filter_by(id=ident).first()


def _data(v):
    return date.fromisoformat(v)


def _denaro(v):
    try:
        n = Decimal(str(v).replace(',', '.'))
        return n.quantize(Decimal('0.01')) if n.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def _camere(dal, al, persone=1, esclusi=()):
    vendibili = {}   # disponibilità e restrizioni dipendono dalla tipologia: una sola lettura per tipologia, non per camera

    def vendibile(tid):
        if tid not in vendibili:
            vendibili[tid] = min(h.disponibili_per_notte(tid, dal, al).values()) > 0 and not h.restrizioni(tid, dal, al)
        return vendibili[tid]
    return [c for c in h.camere_libere(None, dal, al) if c.id not in esclusi and c.tipo.posti_max >= persone and vendibile(c.tipo_id)]


def _camera(dal, al, persone=1, esclusi=()):
    cc = _camere(dal, al, persone, esclusi)
    if not cc:
        raise ValueError(f'Non ci sono camere disponibili per preparare i dati sintetici tra {dal:%d/%m/%Y} e {al:%d/%m/%Y}. Nessun dato modificato.')
    return min(cc, key=lambda x: (x.stato not in ('pulita', 'ispezionata'), x.numero))


def _crea(cam, dal, al, nome, cognome, rif, piano, canale, adulti=1, bambini=0, prezzo=None, forza=False):
    o = Ospite(nome=nome, cognome=cognome, email=f'{rif.lower()}@example.invalid', paese='Italia')
    db.session.add(o)
    return h.crea_prenotazione(o, cam.tipo_id, piano.id, canale.id, dal, al, adulti=adulti, bambini=bambini,
                              camera_id=None if forza else cam.id, prezzo_totale=prezzo,
                              rif_canale=rif, forza=forza, note='Caso sintetico PMS Academy Parte A.')


def _schedina(p, nome, cognome, nascita, tipo):
    a = Alloggiato(nome=nome, cognome=cognome, data_nascita=nascita, tipo=tipo, sesso='M' if nome in ('Marco','Leo','Paolo') else 'F',
                   luogo_nascita='Firenze', provincia_nascita='FI', stato_nascita='Italia', cittadinanza='Italia',
                   tipo_documento="Carta d'identità", numero_documento='LAB-'+nome.upper(), luogo_rilascio='Firenze')
    p.alloggiati.append(a)


def prepara():
    """Una transazione, senza reset di dati o progressi; solo per un nuovo caso in Academy."""
    if not academy_attiva():
        raise ValueError('Percorso disponibile solo negli spazi Academy.')
    h.blocca_spazio()
    esistente = caso()
    if esistente:
        return esistente
    g = oggi_lavoro()
    piano = PianoTariffario.query.filter_by(codice='RO', attivo=True).first()
    canale = Canale.query.filter_by(tipo='diretto', attivo=True).first()
    ota = Canale.query.filter_by(tipo='ota', attivo=True).first()
    if not (piano and canale and ota):
        raise ValueError('Servono piano Solo pernottamento, canale diretto e OTA attivi.')
    # A01/A02: date lontane dalla simulazione storica, libera per il cambio di una notte.
    d = g + timedelta(days=90)
    cam = _camera(d, d + timedelta(days=3))
    a01 = dict(nome='Luca', cognome='Corsi', email='academy-a01@example.invalid', rif='ACADEMY-A01',
               tipo_id=cam.tipo_id, piano_id=piano.id, canale_id=canale.id, adulti=1, bambini=0,
               arrivo=str(d), partenza=str(d+timedelta(days=2)))
    # A03: riempi una sola tipologia e inietta una vendita OTA eccedente non assegnata.
    ob_d = g + timedelta(days=100)
    ob_al = ob_d + timedelta(days=1)
    tipi = TipoCamera.query.order_by(TipoCamera.id).all()
    poss = sorted([(len(h.camere_attive(t.id)),t.id,t) for t in tipi if h.camere_attive(t.id)], key=lambda x:(x[0],x[1]))
    libere = _camere(ob_d, ob_al)
    tipo = next((t for n,tid,t in poss if len(libere) > n and
                 len([c for c in libere if c.tipo_id==tid])==n and
                 min(h.disponibili_per_notte(tid,ob_d,ob_al).values())==n), None)
    if not tipo:
        raise ValueError('Non c’è una tipologia libera per preparare la simulazione di overbooking.')
    cc = h.camere_attive(tipo.id)
    for i,c in enumerate(cc,1):
        _crea(c,ob_d,ob_al,'Ospite',f'Academy Occupante {i}',f'ACADEMY-OB-{i}',piano,canale,prezzo=100)
    ob = _crea(cc[0],ob_d,ob_al,'Ada','Demo OTA','ACADEMY-A03',piano,ota,prezzo=100,forza=True)
    if ob.camera_id or min(h.disponibili_per_notte(tipo.id,ob_d,ob_al).values()) >= 0:
        raise ValueError('La simulazione overbooking non è coerente.')
    # Rossi del Blocco 2, se il caso è ancora utilizzabile; altrimenti una nuova famiglia sintetica.
    old=Prenotazione.query.filter_by(rif_canale='ACADEMY-ROSSI').first()
    famiglia=old if old and old.arrivo==g and old.partenza==g+timedelta(days=3) and \
        old.stato in ('confermata','in_casa') and old.importo==900 and h.conto(old)['saldo']==724 else None
    if not famiglia:
        fcam=_camera(g,g+timedelta(days=3),3)
        famiglia=_crea(fcam,g,g+timedelta(days=3),'Marco','Rossi','ACADEMY-A04',piano,canale,2,1,900)
        famiglia.caparra=300
        h.aggiungi_addebito(famiglia,'Extra degustazione e servizi',100)
        h.registra_pagamento(famiglia,300,'carta','Caparra sintetica')
    # A06/A07/A10: un soggiorno in partenza oggi, con addebito errato da stornare.
    cam=_camera(g-timedelta(days=1),g,2,esclusi=(famiglia.camera_id,))
    uscita=_crea(cam,g-timedelta(days=1),g,'Paolo','Neri','ACADEMY-A06',piano,canale,2,0,200)
    _schedina(uscita,'Paolo','Neri',date(1984,3,7),'17')
    _schedina(uscita,'Anna','Neri',date(1989,10,5),'19')
    uscita.stato='in_casa'
    uscita.checkin_il=datetime.combine(g-timedelta(days=1),datetime.min.time())
    h.aggiungi_addebito(uscita,EXTRA,40)
    err=h.aggiungi_addebito(uscita,ERRORE_EXTRA,25)
    h.registra_pagamento(uscita,100,'carta','Acconto sintetico')
    # A11: due prenotazioni future, da collegare e confermare in H4.
    gr_d=g+timedelta(days=110)
    gruppo=[]
    for i,nome in enumerate(('Elena','Davide'),1):
        cam=_camera(gr_d,gr_d+timedelta(days=2))
        gruppo.append(_crea(cam,gr_d,gr_d+timedelta(days=2),nome,'Demo Meeting',f'ACADEMY-A11-{i}',piano,canale,prezzo=200).id)
    # A12: un no show inequivocabile.
    cam=_camera(g,g+timedelta(days=1))
    ns=_crea(cam,g,g+timedelta(days=1),'Irene','Assente','ACADEMY-A12',piano,canale,prezzo=100)
    db.session.flush()
    dati=dict(giorno=str(g),a01=a01,overbooking=ob.id,ob_tipo=tipo.id,ob_dal=str(ob_d),ob_al=str(ob_al),
              famiglia=famiglia.id,uscita=uscita.id,errato=err.id,gruppo=gruppo,no_show=ns.id,
              gr_dal=str(gr_d),gr_al=str(gr_d+timedelta(days=2)),tassa=str(h.par('tassa_importo')),
              esenzione=h.par('tassa_eta_esenti'))
    db.session.add(CasoAcademyA(dati=json.dumps(dati,ensure_ascii=False)))
    db.session.flush()
    return dati


def _a01(d):
    xs=[p for p in Prenotazione.query.filter_by(rif_canale=d['a01']['rif']).all() if p.stato not in ('cancellata','no_show')]
    return xs[0] if len(xs)==1 else None


def _camera_valida(p):
    return bool(p and p.camera_id and p.camera and p.camera.tipo_id==p.tipo_id and
                p.camera in h.camere_libere(p.tipo_id,p.arrivo,p.partenza,p.id) and
                min(h.disponibili_per_notte(p.tipo_id,p.arrivo,p.partenza,p.id).values())>0)


def _identita(p, f):
    return bool(p and p.ospite.email==f['email'] and p.ospite.cognome==f['cognome'] and p.ospite.nome==f['nome']
                and p.adulti==f['adulti'] and p.bambini==f['bambini'] and p.piano_id==f['piano_id']
                and p.canale_id==f['canale_id'])


def _pos_corrisponde(c, desc, prezzo):
    try:
        r=json.loads(c.righe_json)
        return len(r)==1 and r[0]['descrizione']==desc and int(r[0]['quantita'])==1 and \
            _denaro(r[0]['prezzo'])==_denaro(prezzo) and _denaro(r[0]['iva'])==Decimal('10.00') and _denaro(c.totale)==_denaro(prezzo)
    except (KeyError,ValueError,TypeError):
        return False


def valida(codice, d, fatti, risposta=''):
    """Restituisce esito e motivazione; tutti i riferimenti vengono dal caso salvato nello spazio."""
    g=_data(d['giorno']); f=d['a01']; p=_a01(d); fam=_p(d['famiglia']); usc=_p(d['uscita'])
    evidenza={'codice':codice,'giorno_caso':str(g)}
    def esito(ok,msg,**prove):
        return bool(ok), ('Operazione riscontrata nel PMS.' if ok else msg), {**evidenza,**prove}
    if codice=='A01':
        ok=_identita(p,f) and p.stato=='confermata' and p.tipo_id==f['tipo_id'] and p.arrivo==_data(f['arrivo']) and p.partenza==_data(f['partenza']) and _camera_valida(p)
        attive=[x for x in Prenotazione.query.filter_by(rif_canale=f['rif']).all() if x.stato not in ('cancellata','no_show')]
        if not attive: msg=f"Non trovo nessuna prenotazione con riferimento {f['rif']}. Registrala da Prenotazioni → Nuova."
        elif len(attive)>1: msg=f"Ci sono {len(attive)} pratiche con riferimento {f['rif']}: tienine una sola e cancella le altre dalla loro scheda."
        elif p.stato in ('preventivo','opzione'): msg=f"La pratica di Corsi è ancora {'un preventivo' if p.stato=='preventivo' else 'una opzione'}: apri la scheda, confermala e poi torna a Verifica."
        else: msg='La prenotazione di Corsi è confermata, ma qualcosa non coincide: controlla email, date, tipologia, piano, canale, 1 adulto e camera assegnata.'
        return esito(ok,msg,prenotazione=p.id if p else None,prezzo=p.importo if p else None)
    if codice=='A02':
        dal=_data(f['arrivo'])+timedelta(days=1); al=_data(f['partenza'])+timedelta(days=1)
        if not (_identita(p,f) and p.stato=='confermata' and p.tipo_id==f['tipo_id'] and (p.arrivo,p.partenza)==(dal,al) and _camera_valida(p)):
            return esito(False,'Sposta la stessa prenotazione Corsi avanti di una notte, mantenendo tipologia, occupanti e durata.')
        q=h.preventivo(p.tipo_id,p.piano_id,dal,al,p.adulti,p.bambini,escludi_id=p.id)
        vecchio=_denaro(fatti.get('A01',{}).get('prezzo'))
        ok=_denaro(p.importo) in (vecchio,_denaro(q['totale'])) and _denaro(sum(n.prezzo for n in p.notti_vendute))==_denaro(p.importo) and {n.data for n in p.notti_vendute}==set(h.giorni(dal,al))
        return esito(ok,'Le notti non quadrano con il prezzo precedente o con il ricalcolo del preventivo.',prenotazione=p.id,prezzo=p.importo)
    if codice=='A03':
        ob=_p(d['overbooking']); dal=_data(d['ob_dal']); al=_data(d['ob_al'])
        ok=ob and ob.stato=='confermata' and ob.adulti==1 and ob.bambini==0 and _camera_valida(ob) and (
            (ob.arrivo,ob.partenza)==(dal,al) and ob.tipo_id!=d['ob_tipo'] or
            (ob.arrivo,ob.partenza)==(dal+timedelta(days=1),al+timedelta(days=1)) and ob.tipo_id==d['ob_tipo'])
        return esito(ok,'Il cliente OTA è ancora senza una sistemazione valida. Cambia tipologia mantenendo le date, oppure mantieni la tipologia e posticipa di una notte.',prenotazione=ob.id if ob else None,camera=ob.camera_id if ob else None)
    if codice=='A04':
        lista={a.nome:a.data_nascita for a in fam.alloggiati} if fam else {}
        ok=fam and fam.stato in ('in_casa','partita') and fam.checkin_il and fam.checkin_il.date()==g and fam.persone==3 and len(fam.alloggiati)==3 and lista=={'Marco':date(1985,5,10),'Giulia':date(1987,4,5),'Leo':date(2019,3,8)}
        return esito(ok,'Fai il check-in della famiglia nella giornata del caso, dopo aver registrato tutti e tre gli alloggiati con le date di nascita corrette.',prenotazione=fam.id if fam else None)
    if codice=='A05':
        atteso=_denaro(Decimal(d['tassa'])*6)
        t=h.tassa(fam) if fam else {}
        ok=bool(fam and len(fam.alloggiati)==3 and t.get('persone')==2 and t.get('notti')==3 and
                _denaro(t.get('totale'))==atteso and _denaro(risposta)==atteso and
                any(a.nome=='Leo' and a.data_nascita==date(2019,3,8) for a in fam.alloggiati) and
                all(not a.esente_tassa for a in fam.alloggiati if a.nome!='Leo'))
        return esito(ok,'Controlla le date di nascita e le esenzioni: tassa solo i due adulti per tre notti. Scrivi l’imposta, non il totale del conto.',tassa=str(atteso))
    if codice=='A06':
        orig=Addebito.query.filter_by(id=d['errato'],prenotazione_id=d['uscita']).first()
        st=StornoAddebitoLab.query.filter_by(originale_id=d['errato']).first()
        r=Addebito.query.filter_by(id=st.storno_id,prenotazione_id=d['uscita']).first() if st else None
        c=h.conto(usc) if usc else {}
        ok=usc and orig and st and st.motivo.strip() and r and _denaro(orig.totale)==Decimal('25.00') and _denaro(r.totale)==Decimal('-25.00') and usc.stato=='partita' and usc.checkout_il and usc.checkout_il.date()==g and _denaro(c.get('saldo'))==0 and _denaro(c.get('totale'))==_denaro(240+Decimal(d['tassa'])*2)
        return esito(ok,'Storna la riga errata con un motivo (non eliminarla), verifica il pagamento residuo e registra il check-out del caso Neri.',prenotazione=usc.id if usc else None,storno=st.id if st else None)
    if codice=='A07':
        ok=usc and usc.stato=='partita' and usc.camera and usc.camera.stato in ('pulita','ispezionata')
        return esito(ok,'In Housekeeping imposta la camera del caso Neri come Pulita o Ispezionata, dopo il check-out.',camera=usc.camera_id if usc else None)
    if codice=='A08':
        m=ManutenzioneLab.query.filter_by(camera_id=usc.camera_id,descrizione=TICKET).all() if usc else []
        x=m[0] if len(m)==1 else None
        c=ConsuntivoManutenzioneLab.query.filter_by(intervento_id=x.id).first() if x else None
        ok=x and x.stato=='chiuso' and x.dal==g+timedelta(days=1) and x.al==g+timedelta(days=2) and x.assegnatario=='Tecnico Demo' and x.priorita=='alta' and _denaro(x.costo)==120 and c and _denaro(c.costo)==95
        return esito(ok,'Verifica camera, descrizione, date, assegnatario, priorità, preventivo 120 € e consuntivo 95 €; chiudi l’intervento.',intervento=x.id if x else None)
    if codice=='A09':
        turno=TurnoCassaLab.query.filter_by(giorno=g).first()
        a=[x for x in ComandaLab.query.filter_by(modalita='immediato',stato='chiusa').all() if _pos_corrisponde(x,BANCO,27.50)]
        b=[x for x in ComandaLab.query.filter_by(modalita='camera',prenotazione_id=d['famiglia'],stato='chiusa').all() if _pos_corrisponde(x,CAMERA_POS,30)]
        mov=MovimentoPosLab.query.filter_by(comanda_id=a[0].id,giorno=g,tipo='incasso').first() if len(a)==1 else None
        righe=[r for r in fam.addebiti if len(b)==1 and r.descrizione==f'POS LAB {b[0].id}/1 {CAMERA_POS}'] if fam else []
        ok=turno and _denaro(turno.fondo)==100 and mov and mov.metodo in ('carta','contanti') and _denaro(mov.importo)==Decimal('27.50') and len(righe)==1 and _denaro(righe[0].totale)==30 and righe[0].data==g and not MovimentoPosLab.query.filter_by(comanda_id=b[0].id).first()
        return esito(ok,'Apri il turno con fondo 100 €, chiudi la comanda banco da 27,50 € con pagamento; chiudi la degustazione da 30 € su camera Rossi senza secondo incasso.',banco=a[0].id if len(a)==1 else None,camera=b[0].id if len(b)==1 else None)
    if codice=='A10':
        conti=ContoPaganteLab.query.filter_by(prenotazione_id=d['uscita']).all()
        docs={}
        for cp in conti:
            doc=DocumentoPaganteLab.query.filter_by(conto_id=cp.id).first()
            if doc and cp.chiuso_il:
                docs[cp.intestatario]=(doc, json.loads(doc.snapshot))
        a=docs.get(AZIENDA); b=docs.get(OSPITE)
        tot_b=4000+int(Decimal(d['tassa'])*200)
        ok=len(conti)==len(docs)==2 and a and b and a[1]['totale']==a[1]['incassi']==20000 and a[1]['tassa']==a[1]['saldo']==0 and b[1]['totale']==b[1]['incassi']==tot_b and b[1]['tassa']==tot_b-4000 and b[1]['saldo']==0 and all(r['descrizione']=='Pernottamento' for r in a[1]['righe']) and sum(r['centesimi'] for r in a[1]['righe'])==20000 and sum(r['centesimi'] for r in b[1]['righe'])==4000
        return esito(ok,'Attribuisci pernottamento all’azienda, servizio e imposta all’ospite; ripartisci gli incassi già registrati esattamente sui due totali e archivia entrambi i prospetti.',documenti=[v[0].id for v in docs.values()])
    if codice=='A11':
        gs=GruppoLab.query.filter_by(nome=GRUPPO).all()
        gr=gs[0] if len(gs)==1 else None
        links={l.prenotazione_id for l in GruppoPrenotazioneLab.query.filter_by(gruppo_id=gr.id).all()} if gr else set()
        room=RoomingGruppoLab.query.filter_by(gruppo_id=gr.id).first() if gr else None
        ps=[_p(i) for i in d['gruppo']]
        attese={(str(p.camera_id),p.ospite.nominativo.casefold()) for p in ps if p}
        letta=[(str(r['camera']),r['ospite'].strip().casefold()) for r in json.loads(room.contenuto)] if room else []
        ok=gr and gr.stato in ('confermato','chiuso') and gr.referente==REFERENTE and (gr.arrivo,gr.partenza,gr.opzione_fino)==(_data(d['gr_dal']),_data(d['gr_al']),g+timedelta(days=1)) and links==set(d['gruppo']) and len(attese)==len(letta)==2 and attese==set(letta) and all(p and p.camera_id and p.stato in ('confermata','in_casa','partita') for p in ps) and len({p.camera_id for p in ps})==2
        return esito(ok,'Crea il gruppo con i dati dati, collega esattamente le due prenotazioni, importa la rooming list completa e conferma entro la scadenza.',gruppo=gr.id if gr else None)
    if codice=='A12':
        ns=_p(d['no_show']); chi=ChiusuraGiornataLab.query.filter_by(giorno=g).first()
        snap=json.loads(chi.snapshot) if chi else {}
        sosp=snap.get('sospesi',{}); c=snap.get('cassa_lab',{})
        ok=ns and ns.stato=='no_show' and ns.cancellata_il and ns.cancellata_il.date()==g and chi and oggi_lavoro()>=g+timedelta(days=1) and sosp.get('arrivi')==sosp.get('partenze')==0 and _denaro(c.get('scarto'))==0 and _denaro(c.get('fondo'))==100
        return esito(ok,'Registra il no show, completa gli altri sospesi e chiudi il turno di cassa con scarto zero. La fotografia e la nuova data devono esistere.',chiusura=chi.id if chi else None)
    return esito(False,'Lezione non disponibile.')


def giornata_parte_a(giorno):
    if not academy_attiva():
        return None
    d=caso()
    return d if d and giorno==_data(d['giorno']) else None


def chiusura_consentita(uid, giorno):
    """La giornata del caso non si può consumare prima delle esercitazioni operative."""
    d=giornata_parte_a(giorno)
    if not d:
        return True
    fatti=progressi(uid)
    return all(f'A{i:02}' in fatti for i in range(1,12))


def verifica(uid,codice,risposta=''):
    if not academy_attiva():
        raise PermissionError('Percorso Academy non attivo.')
    h.blocca_spazio()
    d=caso()
    if not d:
        return 409,'Prepara prima il caso didattico.'
    fatti=progressi(uid)
    if codice in fatti and codice in INDICE:
        return 200,'Lezione già completata.'
    l=next((x for x in LEZIONI if x.codice not in fatti),None)
    if not l or codice!=l.codice:
        return 409,'Completa prima la lezione corrente.'
    ok,msg,prove=valida(codice,d,fatti,risposta)
    if not ok:
        return 422,msg
    db.session.add(ProgressoAcademy(utente_id=uid,codice=codice,giorno=oggi_lavoro(),evidenza=json.dumps(prove,ensure_ascii=False)))
    db.session.flush()
    return 200,msg


def guida(uid, lezione=None):
    """Istruzioni complete e link reali. Dati variabili (camera, date, saldi) letti nello spazio."""
    from flask import url_for
    d=caso(); fatti=progressi(uid)
    l=lezione or next((x for x in LEZIONI if x.codice not in fatti),None)
    base=dict(lezione=l,fatti=fatti,codici=LEZIONI,pronto=bool(d),passi=[],link=[],risposta=False,pending=[])
    if not d or not l:
        return base
    g=_data(d['giorno']); f=d['a01']; p=_a01(d); fam=_p(d['famiglia']); usc=_p(d['uscita'])
    def fmt(x): return f'{x:%d/%m/%Y}'
    def euro(x): return f'{float(x):.2f}'.replace('.',',')+' €'
    def link(t,endpoint,**kw): base['link'].append((t,url_for(endpoint,**kw)))
    def scheda(t,p):
        if p: link(t+' · '+p.codice,'front.scheda',pid=p.id)
    def passi(*v): base['passi'].extend(v)
    if l.codice=='A01':
        tipo=TipoCamera.query.filter_by(id=f['tipo_id']).first()
        piano=PianoTariffario.query.filter_by(id=f['piano_id']).first()
        canale=Canale.query.filter_by(id=f['canale_id']).first()
        q=h.preventivo(f['tipo_id'],f['piano_id'],_data(f['arrivo']),_data(f['partenza']),1,0,escludi_id=p.id if p else None)
        passi(f'Richiesta: Luca Corsi, email {f["email"]}, 1 adulto senza bambini. Arrivo {fmt(_data(f["arrivo"]))}, partenza {fmt(_data(f["partenza"]))}.',
              f'Tipologia {tipo.nome}; piano {piano.nome}; canale {canale.nome}; riferimento {f["rif"]}. Il preventivo corrente è {euro(q["totale"])} per due notti, imposta a parte.',
              'Il pulsante qui sotto compila la richiesta come preventivo: salvala, poi nella scheda premi Conferma. Puoi anche registrarla subito con stato Confermata. Non creare duplicati.',
              'Controlla che il PMS abbia assegnato una camera disponibile. Poi premi Verifica: non basta aver aperto il preventivo.')
        link('Nuova prenotazione con dati del caso','front.nuova',**{k:v for k,v in f.items() if k!='rif'},rif_canale=f['rif'],stato='preventivo')
        scheda('Apri la prenotazione già inserita',p)
    elif l.codice=='A02':
        dal=_data(f['arrivo'])+timedelta(days=1); al=_data(f['partenza'])+timedelta(days=1)
        prezzo=h.preventivo(f['tipo_id'],f['piano_id'],dal,al,1,0,escludi_id=p.id if p else None)['totale']
        passi(f'Luca Corsi chiede di posticipare di un giorno: arrivo {fmt(dal)}, partenza {fmt(al)}; sempre due notti, stessa tipologia, piano, canale e 1 adulto.',
              f'Prezzo originario verificato: {euro(fatti["A01"]["prezzo"])}. Nuovo preventivo corrente: {euro(prezzo)}. Il cliente accetta sia mantenimento sia ricalcolo.',
              'Nel Planner trascina la prenotazione al nuovo arrivo e scegli Mantieni o Ricalcola nel confronto prezzi. In alternativa apri Modifica nella scheda, cambia entrambe le date e salva (ricalcolo).',
              'Controlla nel conto che le due notti si trovino nelle nuove date. Virgilio accetta entrambi i percorsi.')
        link('Planner alle date della prenotazione','front.planner',da=f['arrivo']); scheda('Modifica dalla scheda',p)
    elif l.codice=='A03':
        ob=_p(d['overbooking']); t=TipoCamera.query.filter_by(id=d['ob_tipo']).first()
        dal,al=_data(d['ob_dal']),_data(d['ob_al'])
        disp=h.disponibili_per_notte(t.id,dal,al)
        alt=[f'{c.numero} ({c.tipo.nome})' for c in _camere(dal,al) if c.tipo_id!=t.id]
        ad=[f'{c.numero} ({c.tipo.nome})' for c in _camere(dal+timedelta(days=1),al+timedelta(days=1)) if c.tipo_id==t.id]
        passi(f'Un arrivo OTA sintetico eccedente è già stato inserito: Ada Demo OTA, {ob.codice}, 1 adulto, {fmt(dal)}–{fmt(al)}, tipologia {t.nome}, prezzo pattuito 100,00 €. La disponibilità iniziale era −1. Disponibilità attuale: {min(disp.values())}.',
              'Non cancellare il cliente e non forzare l’assegnazione di una camera occupata. Cerca una sistemazione alternativa e controlla che non vi siano sovrapposizioni.',
              'Il cliente accetta A) una tipologia diversa con le stesse date oppure B) la tipologia originaria un giorno dopo: '+fmt(dal+timedelta(days=1))+'–'+fmt(al+timedelta(days=1))+'.',
              'Camere alternative attualmente disponibili: '+(', '.join(alt) or 'nessuna')+'. Stessa tipologia il giorno successivo: '+(', '.join(ad) or 'nessuna')+'.',
              'Dalla scheda Modifica seleziona il nuovo tipo o le nuove date, quindi assegna una camera; puoi anche cambiare camera dal Planner. Verifica lo stato Confermata e la camera effettiva; non è una domanda teorica.')
        scheda('Risolvi la prenotazione OTA',ob);link('Planner data overbooking','front.planner',da=str(dal))
    elif l.codice=='A04':
        passi(f'Famiglia Rossi · {fam.codice} · camera {fam.camera.numero if fam.camera else "da assegnare"} · {fmt(g)}–{fmt(g+timedelta(days=3))}, 2 adulti e 1 bambino. Soggiorno 900 €, extra 100 €, caparra già registrata 300 €.',
              'Dati sintetici: Marco Rossi nato 10/05/1985, maschio, capofamiglia (17), documento LAB-MARCO; Giulia Rossi nata 05/04/1987, femmina, familiare (19), documento LAB-GIULIA; Leo Rossi nato 08/03/2019, maschio, familiare (19), documento LAB-LEO. Tutti italiani, nati a Firenze (FI), carta d’identità rilasciata a Firenze. Non inviare dati.',
              'Apri la scheda. Se le tre persone sono già registrate (Tenuta), controlla i dati senza duplicarli; altrimenti inseriscile in Alloggiati. Controlla in Housekeeping che la camera sia pulita o ispezionata.',
              'Premi Check-in. Il PMS deve registrare In casa nella data di lavoro del caso.')
        scheda('Scheda Rossi e alloggiati',fam);link('Housekeeping','front.housekeeping')
    elif l.codice=='A05':
        passi(f'Per questo caso simulato il regolamento prevede {euro(d["tassa"])} a persona per notte, bambini esenti fino a {d["esenzione"]} anni compresi e almeno tre notti tassabili per gli adulti.',
              'Marco e Giulia sono adulti; Leo ha 8 anni alla data iniziale del corso. Controlla le tre date di nascita in Alloggiati e che gli adulti non siano marcati esenti. Leo è esentato automaticamente per età; puoi motivare esplicitamente l’esenzione senza alterare quella degli adulti.',
              'Apri il conto: l’imposta è separata dai 900 € di pernottamento e dai 100 € di extra. La caparra di 300 € non riduce l’imposta.',
              'Calcola 2 persone tassate × 3 notti × tariffa. Inserisci l’importo della sola imposta in euro nel campo di verifica. Virgilio controlla anche l’importo realmente calcolato dal PMS.')
        scheda('Conto famiglia Rossi',fam);base['risposta']=True
    elif l.codice=='A06':
        residue=Decimal('140')+Decimal(d['tassa'])*2
        passi(f'Paolo e Anna Neri, prenotazione {usc.codice}, camera {usc.camera.numero if usc.camera else "—"}, partenza di oggi {fmt(g)}. Pernottamento 200 €, servizio corretto 40 €, extra erroneo 25 €, acconto già incassato 100 €, imposta {euro(Decimal(d["tassa"])*2)}.',
              f'Nella scheda Conto individua «{ERRORE_EXTRA}» da 25 €. Premi Storna e scrivi «Addebito duplicato per errore». L’originale deve restare e comparire una riga di −25 €.',
              f'Il totale corretto è {euro(Decimal("240")+Decimal(d["tassa"])*2)}. Registra il saldo residuo {euro(residue)} con carta, nota «Saldo LAB A06» (se hai già registrato incassi, correggi fino al saldo zero; non duplicare).',
              'Premi Check-out. Verifica che il saldo sia zero e che la camera passi da rifare. Non emettere ancora un documento fiscale LAB: servirà per la ripartizione A10.')
        scheda('Apri conto e check-out Neri',usc)
    elif l.codice=='A07':
        passi(f'Camera {usc.camera.numero if usc.camera else "—"} del caso Neri, partenza {fmt(g)}. Il check-out la lascia da rifare.',
              'In Housekeeping individua la camera, segnala Pulita o Ispezionata dopo la pulizia simulata. Entrambi gli stati sono accettati. Non usare Fuori servizio.',
              'Verifica che il nuovo stato sia salvato nel PMS e non solo selezionato nel menu.')
        link('Housekeeping','front.housekeeping')
    elif l.codice=='A08':
        passi(f'Camera {usc.camera.numero if usc.camera else "—"} (ID {usc.camera_id}). Descrizione esatta: {TICKET}. Dal {fmt(g+timedelta(days=1))} al {fmt(g+timedelta(days=2))}. Assegnatario: Tecnico Demo. Priorità alta. Costo preventivato 120,00 €.',
              'In Front office avanzato → Manutenzione crea l’intervento. Osserva gli eventuali conflitti prenotazioni segnalati; il tecnico completa il lavoro, perciò non occorre spostare soggiorni futuri.',
              'Chiudi l’intervento con costo consuntivo 95,00 €. Scostamento: −25,00 €, risparmio sul preventivo; verifica che sia Chiuso.')
        link('Manutenzione','laboratorio_avanzato.manutenzione')
    elif l.codice=='A09':
        passi(f'Giornata {fmt(g)}: in Cassa LAB apri turno con fondo 100,00 € (se già aperto correttamente, riusalo). Non chiudere il turno prima di A12.',
              f'POS → Crea prima comanda: modalità Incasso immediato, descrizione manuale «{BANCO}», quantità 1, prezzo 27,50 €, IVA 10%. Chiudi con carta oppure contanti.',
              f'Crea seconda comanda: modalità Addebito camera, seleziona {fam.codice} (Rossi in casa), descrizione «{CAMERA_POS}», quantità 1, prezzo 30,00 €, IVA 10%. Chiudi la comanda senza un pagamento separato.',
              'Controlla che 27,50 € siano un movimento di cassa e che 30 € compaiano nel conto Rossi come addebito POS, senza doppio incasso.')
        link('Apri cassa LAB','laboratorio_avanzato.cassa',giorno=str(g));link('Vai al POS','laboratorio_avanzato.pos');scheda('Conto Rossi',fam)
    elif l.codice=='A10':
        ts=int(Decimal(d['tassa'])*200); totale=4000+ts
        passi(f'Prenotazione Neri {usc.codice}, già saldata. Crea i due intestatari esatti «{AZIENDA}» e «{OSPITE}».',
              f'Attribuisci la notte da 200 € all’azienda (20000 centesimi e 0 all’ospite); l’extra corretto da 40 € all’ospite (0 e 4000). Le due righe di storno si compensano: non attribuirle di nuovo. Puoi usare pesi 1/0 invece dei centesimi, se la somma finale è la stessa.',
              f'Attribuisci l’imposta già esistente: 0 all’azienda e {ts} centesimi all’ospite. Attribuisci gli incassi già registrati: 20000 all’azienda, {totale} all’ospite. Qui non registrare ulteriori pagamenti.',
              f'L’azienda deve avere totale e incassi {euro(200)}; l’ospite {euro(Decimal(totale)/100)}. Premi Chiudi conti ed emetti prospetti LAB: due documenti, due saldi zero.')
        link('Conti paganti Neri','laboratorio_avanzato.conti',prenotazione=usc.id)
    elif l.codice=='A11':
        ps=[_p(i) for i in d['gruppo']]
        csv='camera;ospite\n'+'\n'.join(f'{p.camera_id};{p.ospite.nominativo}' for p in ps) if all(p and p.camera_id for p in ps) else ''
        base['csv']=csv
        passi(f'Gruppo «{GRUPPO}», referente {REFERENTE}, arrivo {fmt(_data(d["gr_dal"]))}, partenza {fmt(_data(d["gr_al"]))}, scadenza opzione {fmt(g+timedelta(days=1))}. Due notti, 1 adulto per camera.',
              'Le due prenotazioni già confermate da collegare (non crearne altre): '+ '; '.join(f'{p.codice}, {p.ospite.nominativo}, camera {p.camera.numero if p.camera else "da assegnare"} (ID {p.camera_id or "—"}), 200 €' for p in ps if p)+'.',
              'In Gruppi crea il gruppo, collega una alla volta le due prenotazioni e importa il CSV riportato sotto. Puoi confermare prima o dopo l’importazione della rooming list, purché risulti Confermato e completo.',
              'Controlla prospetto master 400 € di pernottamenti, tassa ed eventuali personali separati. È una vendita futura: oggi non fare check-in né check-out del gruppo.')
        link('Gestione gruppi','laboratorio_avanzato.gruppi')
        for p in ps: scheda('Prenotazione gruppo',p)
    elif l.codice=='A12':
        from vita_hotel import in_sospeso
        from cassa_avanzata import totali_metodi
        ns=_p(d['no_show']); turno=TurnoCassaLab.query.filter_by(giorno=g).first()
        soldi=(turno.fondo if turno else Decimal('100.00'))+totali_metodi(g)['contanti']
        passi(f'Il cliente Irene Assente ({ns.codice}) non si presenta il {fmt(g)}. Apri la scheda e premi No show; il PMS calcola la penale del piano.',
              'Se restano arrivi dimostrativi non registrati nella giornata del caso, l’istruzione di fine turno è considerarli mancati arrivi e registrarne il No show; non modificare pratiche delle date future. Gli ospiti già in casa restano in casa. All’Hotel Le Logge puoi anche usare il pulsante di aiuto dei colleghi per le sole pratiche dimostrative iniziali.',
              'Per le altre partenze sospese, apri le schede elencate qui sotto: incassa il saldo positivo con carta, oppure rimborsa il credito con carta e nota «Rimborso LAB A12»; con saldo zero fai Check-out. Gli importi sono aggiornati dal gestionale dopo ogni operazione.',
              f'Il fondo cassa è 100,00 €. Contanti attesi al momento: {euro(soldi)} (fondo + incassi netti in contanti). In Cassa LAB conta esattamente questo importo, senza scostamenti, e chiudi il turno del {fmt(g)}.',
              'Ritorna su Oggi: la data deve essere avanzata al giorno successivo o oltre. Non chiudere di nuovo il modulo del giorno appena concluso; premi Verifica.')
        ar,pa=in_sospeso(g,True)
        base['pending']=[dict(testo=f'{p.codice} · {p.ospite.nominativo}: No show',url=url_for('front.scheda',pid=p.id)) for p in ar]
        for p in pa:
            saldo=h.conto(p)['saldo']
            op=f'Incassa {euro(saldo)}' if saldo>0 else f'Rimborsa {euro(-saldo)}' if saldo<0 else 'Saldo zero'
            base['pending'].append(dict(testo=f'{p.codice} · {p.ospite.nominativo}: {op}, poi check-out',url=url_for('front.scheda',pid=p.id)))
        scheda('No show Irene Assente',ns);link('Cruscotto Oggi','front.cruscotto');link('Chiusura cassa LAB','laboratorio_avanzato.cassa',giorno=str(g))
    return base
