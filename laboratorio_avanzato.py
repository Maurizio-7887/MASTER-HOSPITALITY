"""Front office avanzato: progressione separata dal corso storico."""
from academy import oggi_lavoro
from flask import Blueprint, render_template, request, abort, redirect, url_for, g
from accesso import _csrf_ok
from models import db, DocumentoLab, NotaCreditoLab, DettaglioCreditoLab, EsitoFiscaleLab, EvidenzaAvanzataLab
from adempimenti_lab import documento_valido
from fiscale_avanzato import centesimi
import json

bp = Blueprint("laboratorio_avanzato", __name__)


@bp.route("/laboratorio-avanzato", methods=["GET", "POST"])
def pagina():
    if g.spazio.tipo not in ("formazione", "demo"):
        abort(403)
    if request.method == "POST":
        if not _csrf_ok() or g.utente.gestore:
            abort(403)
        from hotel import blocca_spazio
        blocca_spazio()
    documenti = []
    for d in DocumentoLab.query.order_by(DocumentoLab.id).all():
        s = json.loads(d.snapshot)
        valido = documento_valido(d.prenotazione_id)
        if valido and valido.id == d.id and s.get("tipo_documento") == "elettronica":
            documenti.append(d)
    prova = EvidenzaAvanzataLab.query.filter_by(utente_id=g.utente.id, blocco="H1").first()
    if request.method == "POST":
        d = next((x for x in documenti if x.id == request.form.get("documento", type=int)), None)
        if not d:
            abort(400, "Emetti prima una fattura elettronica LAB valida.")
        note = NotaCreditoLab.query.filter_by(documento_id=d.id).order_by(NotaCreditoLab.id).all()
        esito = EsitoFiscaleLab.query.filter_by(documento_id=d.id).order_by(EsitoFiscaleLab.id.desc()).first()
        if not note or not esito or esito.stato != "accettato":
            abort(400, "Registra almeno una nota di credito e un ultimo esito accettato simulato.")
        if any(not DettaglioCreditoLab.query.filter_by(nota_id=n.id).first() for n in note):
            abort(400, "Manca il dettaglio IVA di una nota.")
        try:
            risposta = centesimi(request.form.get("risposta", "").replace(",", "."))
        except ValueError:
            abort(400, "Inserisci il netto documentale in euro.")
        atteso = centesimi(json.loads(d.snapshot)["totale"]) - sum(n.importo for n in note)
        if risposta != atteso:
            abort(400, "Sottrai tutte le note di credito dal totale originale, senza sottrarre gli incassi.")
        if prova is None:
            prova = EvidenzaAvanzataLab(utente_id=g.utente.id, blocco="H1", evidenza=json.dumps({
                "utente": g.utente.username, "documento": d.numero, "note": [n.numero for n in note], "netto": str(atteso)
            }))
            db.session.add(prova)
        db.session.commit()
        return redirect(url_for("laboratorio_avanzato.pagina"))
    return render_template("adempimenti/avanzato.html", documenti=documenti, completato=prova is not None)


@bp.route('/laboratorio-avanzato/cassa', methods=['GET', 'POST'])
def cassa():
    from cassa_avanzata import pagina as cassa_pagina
    return cassa_pagina()


@bp.route('/laboratorio-avanzato/conti', methods=['GET', 'POST'])
def conti():
    from models import Prenotazione, Addebito, NotteVenduta, ContoPaganteLab, DocumentoPaganteLab, TentativoH3Lab
    from conti_paganti import crea_conto, assegna_extra, assegna_notte, riepilogo_conto, assegna_saldo, quadratura_finale, chiudi_conti
    from hotel import blocca_spazio
    if g.spazio.tipo not in ('formazione', 'demo'):
        abort(403)
    abilitato = not g.utente.gestore and g.utente.ruolo in ('admin','reception')
    if request.method == 'POST' and (not abilitato or not _csrf_ok()):
        abort(403)
    pid = request.values.get('prenotazione', type=int)
    archiviati = {c.prenotazione_id for c in ContoPaganteLab.query.filter(ContoPaganteLab.chiuso_il.isnot(None)).all()}
    prenotazioni = [p for p in Prenotazione.query.filter(Prenotazione.stato.in_(('confermata','in_casa','partita'))).order_by(Prenotazione.id.desc()).all() if p.id in archiviati or not documento_valido(p.id)]
    p = next((p for p in prenotazioni if p.id == pid), None)
    if pid is not None and p is None:
        abort(404)
    errore = None
    r = None
    if p:
        try:
            if request.method == 'POST':
                blocca_spazio()
                azione = request.form.get('azione')
                if p.id in archiviati and azione not in ('verifica','chiudi'):
                    raise ValueError('Prospetti archiviati: consultazione e verifica soltanto.')
                if azione == 'crea':
                    crea_conto(p.id, request.form.get('nome'))
                elif azione == 'verifica':
                    documenti = []
                    for cp in ContoPaganteLab.query.filter_by(prenotazione_id=p.id).order_by(ContoPaganteLab.id).all():
                        d = DocumentoPaganteLab.query.filter_by(conto_id=cp.id).first()
                        if not d or not cp.chiuso_il:
                            raise ValueError('Chiudi prima tutti i conti.')
                        dati = json.loads(d.snapshot)
                        risposta = int(centesimi(request.form.get('totale_'+str(cp.id), '').replace(',', '.')) * 100)
                        if risposta != dati['totale']:
                            raise ValueError('Ricalcola il totale di '+cp.intestatario+': somma servizi e imposta, senza sottrarre gli incassi.')
                        documenti.append(dict(numero=d.numero, totale=dati['totale'], conto=cp.id))
                    if len(documenti)<2:
                        raise ValueError('Servono almeno due prospetti.')
                    if not EvidenzaAvanzataLab.query.filter_by(utente_id=g.utente.id, blocco='H3').first():
                        db.session.add(EvidenzaAvanzataLab(utente_id=g.utente.id, blocco='H3', evidenza=json.dumps(dict(prenotazione=p.id, documenti=documenti))))
                elif azione == 'chiudi':
                    chiudi_conti(p.id)
                elif azione == 'saldo':
                    r = riepilogo_conto(p.id)
                    tasse = [int(request.form.get('t_'+str(c['id']), '0')) for c in r['conti']]
                    incassi = [int(request.form.get('i_'+str(c['id']), '0')) for c in r['conti']]
                    assegna_saldo(p.id, tasse, incassi)
                elif azione in ('notti','extra'):
                    modello = NotteVenduta if azione == 'notti' else Addebito
                    ident = request.form.get('riga', type=int)
                    if not modello.query.filter_by(id=ident, prenotazione_id=p.id).first():
                        abort(404)
                    r = riepilogo_conto(p.id)
                    modo = request.form.get('modo')
                    if modo not in ('manuale','quote'):
                        raise ValueError('Modalità non valida.')
                    coppie = [(c['id'], int(request.form.get('q_'+str(c['id']), '0'))) for c in r['conti']]
                    if any(v < 0 for _,v in coppie):
                        raise ValueError('Quote negative non ammesse.')
                    if modo == 'quote':
                        coppie = [(i,v) for i,v in coppie if v > 0]
                    funzione = assegna_notte if azione == 'notti' else assegna_extra
                    funzione(ident, [i for i,v in coppie], [v for i,v in coppie], modo=='quote')
                else:
                    abort(400)
                db.session.add(TentativoH3Lab(utente_id=g.utente.id, prenotazione_id=p.id, azione=azione, riuscito=True))
                db.session.commit()
                return redirect(url_for('laboratorio_avanzato.conti', prenotazione=p.id))
            if p.id not in archiviati:
                r = quadratura_finale(p.id)
        except ValueError as exc:
            db.session.rollback()
            errore = str(exc)
            if request.method == 'POST':
                azione_log = request.form.get('azione', '')
                if azione_log in ('crea','saldo','notti','extra','chiudi','verifica'):
                    db.session.add(TentativoH3Lab(utente_id=g.utente.id, prenotazione_id=pid, azione=azione_log, riuscito=False, motivo=str(exc)[:240]))
                    db.session.commit()
            try:
                r = quadratura_finale(p.id)
            except ValueError:
                r = None
    elif request.method == 'POST':
        abort(400)
    documenti_h3 = []
    if p:
        for c in ContoPaganteLab.query.filter_by(prenotazione_id=p.id).all():
            d = DocumentoPaganteLab.query.filter_by(conto_id=c.id).first()
            if d:
                documenti_h3.append(dict(numero=d.numero, dati=json.loads(d.snapshot)))
    return render_template('adempimenti/conti.html', prenotazioni=prenotazioni, pid=pid, r=r, errore=errore, abilitato=abilitato and not documenti_h3, documenti_h3=documenti_h3, verifica_abilitata=abilitato, completato=EvidenzaAvanzataLab.query.filter_by(utente_id=g.utente.id, blocco='H3').first() is not None)


@bp.route('/laboratorio-avanzato/manutenzione', methods=['GET','POST'])
def manutenzione():
    from datetime import date
    from decimal import InvalidOperation
    from models import Camera, ManutenzioneLab, TentativoH6Lab
    from correttore_h6 import valuta
    from servizi_h4_h9 import crea_manutenzione, chiudi_manutenzione, alternative_manutenzione, trova, scostamento_manutenzione
    from hotel import blocca_spazio
    if g.spazio.tipo not in ('formazione','demo'):
        abort(403)
    abilitato=not g.utente.gestore and g.utente.ruolo in ('admin','reception')
    errore=None
    if request.method=='POST':
        if not abilitato or not _csrf_ok():
            abort(403)
        try:
            blocca_spazio()
            azione=request.form.get('azione')
            if azione=='crea':
                crea_manutenzione(request.form.get('camera',type=int),date.fromisoformat(request.form['dal']),
                    date.fromisoformat(request.form['al']),request.form.get('descrizione'),request.form.get('assegnatario'),
                    request.form.get('priorita'),request.form.get('costo'))
            elif azione=='chiudi':
                chiudi_manutenzione(request.form.get('id',type=int),request.form.get('costo'))
            elif azione=='verifica':
                m=trova(ManutenzioneLab,request.form.get('id',type=int))
                if m.stato!='chiuso':
                    raise ValueError('Chiudi prima l’intervento.')
                s=scostamento_manutenzione(m)
                risultato=valuta(m,s,request.form)
                db.session.add(TentativoH6Lab(utente_id=g.utente.id,intervento_id=m.id,
                    punti=risultato['punti'],esiti=json.dumps(risultato['esiti'])))
                if risultato['punti']==100 and not EvidenzaAvanzataLab.query.filter_by(utente_id=g.utente.id,blocco='H6').first():
                    db.session.add(EvidenzaAvanzataLab(utente_id=g.utente.id,blocco='H6',
                        evidenza=json.dumps(dict(intervento=m.id,punti=100))))
            else:
                raise ValueError('Azione sconosciuta.')
            db.session.commit()
            return redirect(url_for('laboratorio_avanzato.manutenzione'))
        except (ValueError,InvalidOperation,KeyError) as exc:
            db.session.rollback()
            errore=str(exc)
    interventi=ManutenzioneLab.query.order_by(ManutenzioneLab.id.desc()).all()
    return render_template('adempimenti/manutenzione.html',camere=Camera.query.order_by(Camera.id).all(),
        interventi=interventi,alternative={m.id:alternative_manutenzione(m.id) for m in interventi},
        errore=errore,abilitato=abilitato,tentativi=[dict(punti=t.punti,esiti=json.loads(t.esiti),intervento=t.intervento_id) for t in TentativoH6Lab.query.filter_by(utente_id=g.utente.id).order_by(TentativoH6Lab.id.desc()).limit(20).all()],scostamenti={m.id:scostamento_manutenzione(m) for m in interventi})


@bp.route('/laboratorio-avanzato/pos', methods=['GET','POST'])
def pos():
    from decimal import InvalidOperation
    from models import ComandaLab, Prenotazione, METODI, ProdottoPosLab, TentativoH7Lab
    from servizi_h4_h9 import trova, salva
    from operazioni_h4_h9 import denaro, commissione
    from hotel import blocca_spazio
    from correttore_h7 import valuta
    from servizi_h4_h9 import crea_comanda, chiudi_comanda, storna_comanda, riepilogo_pos
    from hotel import Errore
    if g.spazio.tipo not in ('formazione','demo'):
        abort(403)
    abilitato=not g.utente.gestore and g.utente.ruolo in ('admin','reception')
    errore=None
    if request.method=='POST':
        if not abilitato or not _csrf_ok():
            abort(403)
        try:
            azione=request.form.get('azione')
            blocca_spazio()
            if azione=='listino':
                for nome,prezzo in [('Menu ristorante',22),('Bevanda',5.50)]:
                    if not ProdottoPosLab.query.filter_by(nome=nome).first():
                        salva(ProdottoPosLab(nome=nome,prezzo=prezzo,iva=10))
            elif azione=='verifica':
                a=trova(ComandaLab,request.form.get('immediata',type=int))
                b=trova(ComandaLab,request.form.get('camera',type=int))
                r=valuta(a,b,request.form)
                db.session.add(TentativoH7Lab(utente_id=g.utente.id,punti=r['punti'],esiti=json.dumps(r['esiti'])))
                if r['punti']==100 and not EvidenzaAvanzataLab.query.filter_by(utente_id=g.utente.id,blocco='H7').first():
                    db.session.add(EvidenzaAvanzataLab(utente_id=g.utente.id,blocco='H7',evidenza=json.dumps(dict(immediata=a.id,camera=b.id,punti=100))))
            elif azione=='crea':
                righe=[]
                for i in range(1,6):
                    descrizione=request.form.get(f'descrizione_{i}','').strip()
                    prodotto=request.form.get(f'prodotto_{i}',type=int)
                    if prodotto:
                        pr=trova(ProdottoPosLab,prodotto)
                        righe.append(dict(descrizione=pr.nome,quantita=int(request.form[f'quantita_{i}']),prezzo=str(pr.prezzo),iva=str(pr.iva)))
                        continue
                    if not descrizione:
                        continue
                    if len(descrizione)>80:
                        raise ValueError('Descrizione troppo lunga.')
                    righe.append(dict(descrizione=descrizione,quantita=int(request.form[f'quantita_{i}']),
                        prezzo=request.form[f'prezzo_{i}'],iva=request.form[f'iva_{i}']))
                modalita=request.form.get('modalita')
                crea_comanda(righe,modalita,request.form.get('prenotazione',type=int) if modalita=='camera' else None)
            elif azione=='chiudi':
                chiudi_comanda(request.form.get('id',type=int),request.form.get('metodo'))
            elif azione=='storna':
                storna_comanda(request.form.get('id',type=int),request.form.get('motivo'))
            else:
                raise ValueError('Azione sconosciuta.')
            db.session.commit()
            return redirect(url_for('laboratorio_avanzato.pos'))
        except (ValueError,InvalidOperation,KeyError,Errore) as exc:
            db.session.rollback()
            errore=str(exc)
    comande=ComandaLab.query.order_by(ComandaLab.id.desc()).all()
    return render_template('adempimenti/pos.html',comande=comande,
        dettagli={c.id:json.loads(c.righe_json) for c in comande},
        prenotazioni=Prenotazione.query.filter_by(stato='in_casa').all(),
        prodotti=ProdottoPosLab.query.order_by(ProdottoPosLab.nome).all(),tentativi=[dict(punti=t.punti,esiti=json.loads(t.esiti)) for t in TentativoH7Lab.query.filter_by(utente_id=g.utente.id).order_by(TentativoH7Lab.id.desc()).limit(20).all()],metodi=METODI,riepilogo=riepilogo_pos(),abilitato=abilitato,errore=errore)


@bp.route('/laboratorio-avanzato/gruppi',methods=['GET','POST'])
def gruppi():
    from datetime import date
    from decimal import Decimal, InvalidOperation
    from models import GruppoLab, Prenotazione, RoomingGruppoLab, TentativoH4Lab
    from servizi_h4_h9 import (crea_gruppo,collega_gruppo,conferma_gruppo,importa_rooming,
        movimento_gruppo,prenotazioni_gruppo,ripartizione_gruppo,trova,contabilizza_gruppo,documenti_gruppo)
    from hotel import Errore, blocca_spazio
    if g.spazio.tipo not in ('formazione','demo'):
        abort(403)
    abilitato=not g.utente.gestore and g.utente.ruolo in ('admin','reception')
    errore=None
    if request.method=='POST':
        if not abilitato or not _csrf_ok():
            abort(403)
        try:
            blocca_spazio()
            a=request.form.get('azione')
            ident=request.form.get('id',type=int)
            if a=='crea':
                crea_gruppo(request.form.get('nome'),request.form.get('referente'),
                    date.fromisoformat(request.form['arrivo']),date.fromisoformat(request.form['partenza']),date.fromisoformat(request.form['opzione']))
            elif a=='collega':
                collega_gruppo(ident,request.form.get('prenotazione',type=int))
            elif a=='conferma':
                conferma_gruppo(ident,oggi_lavoro())
            elif a=='rooming':
                importa_rooming(ident,request.form.get('csv',''))
            elif a in ('checkin','checkout'):
                movimento_gruppo(ident,a)
            elif a=='contabilizza':
                contabilizza_gruppo(ident)
            elif a=='verifica':
                gruppo=trova(GruppoLab,ident)
                ps=prenotazioni_gruppo(ident)
                r=ripartizione_gruppo(ident)
                room=RoomingGruppoLab.query.filter_by(gruppo_id=ident).first()
                esiti=[]
                def add(n,atteso,risposta,ok):
                    esiti.append(dict(indicatore=n,atteso=str(atteso),risposta=str(risposta),punti=25 if ok else 0))
                def num(k):
                    try:
                        x=Decimal(request.form.get(k,'').replace(',','.'))
                        return x if x.is_finite() else None
                    except InvalidOperation:
                        return None
                add('Gruppo e camere','Almeno 2 camere, 2 notti, gruppo chiuso',gruppo.stato,
                    gruppo.stato=='chiuso' and len(ps)>=2 and len({p.camera_id for p in ps})==len(ps) and (gruppo.partenza-gruppo.arrivo).days==2)
                add('Rooming list',sum(p.persone for p in ps),len(json.loads(room.contenuto)) if room else 0,
                    bool(room) and len(json.loads(room.contenuto))==sum(p.persone for p in ps))
                add('Conto master',r['master'],request.form.get('master'),r['quadrato'] and r['master']>0 and num('master')==r['master'])
                personale=sum(x['importo'] for x in r['personali'])
                add('Conti individuali e checkout',personale,request.form.get('personali'),
                    bool(documenti_gruppo(ident)) and r['quadrato'] and personale>0 and num('personali')==personale and all(p.stato=='partita' for p in ps))
                punti=sum(e['punti'] for e in esiti)
                db.session.add(TentativoH4Lab(utente_id=g.utente.id,gruppo_id=ident,punti=punti,esiti=json.dumps(esiti)))
                if punti==100 and not EvidenzaAvanzataLab.query.filter_by(utente_id=g.utente.id,blocco='H4').first():
                    db.session.add(EvidenzaAvanzataLab(utente_id=g.utente.id,blocco='H4',evidenza=json.dumps(dict(gruppo=ident,punti=punti))))
            else:
                raise ValueError('Azione sconosciuta.')
            db.session.commit()
            return redirect(url_for('laboratorio_avanzato.gruppi'))
        except (ValueError,InvalidOperation,KeyError,Errore) as exc:
            db.session.rollback()
            errore=str(exc)
    gruppi=GruppoLab.query.order_by(GruppoLab.id.desc()).all()
    return render_template('adempimenti/gruppi.html',gruppi=gruppi,oggi=oggi_lavoro(),abilitato=abilitato,errore=errore,
        prenotazioni=Prenotazione.query.filter_by(stato='confermata').all(),
        membri={x.id:prenotazioni_gruppo(x.id) for x in gruppi},
        conti={x.id:ripartizione_gruppo(x.id) for x in gruppi},
        documenti={x.id:[dict(numero=d.numero,dati=json.loads(d.snapshot)) for d in documenti_gruppo(x.id)] for x in gruppi},
        rooming={x.gruppo_id:json.loads(x.contenuto) for x in RoomingGruppoLab.query.all()},
        tentativi=[dict(punti=t.punti,esiti=json.loads(t.esiti),gruppo=t.gruppo_id) for t in TentativoH4Lab.query.filter_by(utente_id=g.utente.id).order_by(TentativoH4Lab.id.desc()).limit(20).all()])


@bp.route('/laboratorio-avanzato/agenzie',methods=['GET','POST'])
def agenzie():
    from datetime import date
    from decimal import Decimal, InvalidOperation
    from models import ContrattoAgenziaLab, TipoCamera, Prenotazione, TentativoH5Lab
    from servizi_h4_h9 import crea_contratto,collega_agenzia,disponibilita_agenzia,rendiconto_agenzia,prenotazioni_agenzia,trova
    from hotel import Errore,blocca_spazio
    if g.spazio.tipo not in ('formazione','demo'):
        abort(403)
    abilitato=not g.utente.gestore and g.utente.ruolo in ('admin','reception')
    errore=None
    if request.method=='POST':
        if not abilitato or not _csrf_ok():
            abort(403)
        try:
            blocca_spazio()
            a=request.form.get('azione')
            ident=request.form.get('id',type=int)
            if a=='crea':
                crea_contratto(request.form.get('agenzia'),request.form.get('tipo',type=int),
                    date.fromisoformat(request.form['dal']),date.fromisoformat(request.form['al']),
                    int(request.form['quota']),int(request.form['release']),Decimal(request.form['pct']))
            elif a=='collega':
                collega_agenzia(ident,request.form.get('prenotazione',type=int),oggi_lavoro())
            elif a=='verifica':
                c=trova(ContrattoAgenziaLab,ident)
                r=rendiconto_agenzia(ident)
                ps=prenotazioni_agenzia(ident)
                esiti=[]
                def add(n,atteso,risposta,ok):
                    esiti.append(dict(indicatore=n,atteso=str(atteso),risposta=str(risposta),punti=25 if ok else 0))
                def num(k):
                    try:
                        x=Decimal(request.form.get(k,'').replace(',','.'))
                        return x if x.is_finite() else None
                    except InvalidOperation:
                        return None
                add('Contratto','Quota 3, release 2, commissione 15%',f'{c.quota}/{c.release}/{c.commissione_pct}',c.quota==3 and c.release==2 and c.commissione_pct==15)
                add('Prenotazioni attribuite','Almeno un soggiorno concluso e base corretta',request.form.get('base'),bool(r['righe']) and bool(ps) and num('base')==r['base'])
                add('Commissione',r['commissione'],request.form.get('commissione'),r['base']>0 and num('commissione')==r['commissione'])
                add('Netto hotel',r['netto'],request.form.get('netto'),r['base']>0 and num('netto')==r['netto'] and r['quadrato'] and num('scarto')==r['scarto_arrotondamento'])
                from partitario_h5 import partitario,stato_banca,giornale_partita
                partite=partitario(ident)
                banca=stato_banca(ident)
                residuo=sum((x['residuo'] for x in partite),Decimal(0))
                iva=sum((x['partita'].iva for x in partite),Decimal(0))
                completo=bool(partite) and banca['riconciliato']>0 and banca['sospeso']==0 and all(giornale_partita(x)['dare']==giornale_partita(x)['avere'] for x in partite)
                esiti[3]['indicatore']='Netto, IVA, residuo e riconciliazione'
                esiti[3]['atteso']+=f'; IVA {iva}; residuo {residuo}; riconciliato {banca["riconciliato"]}'
                esiti[3]['risposta']+=f'; IVA {request.form.get("iva")}; residuo {request.form.get("residuo")}; riconciliato {request.form.get("riconciliato")}'
                if not (completo and num('iva')==iva and num('residuo')==residuo and num('riconciliato')==banca['riconciliato']):
                    esiti[3]['punti']=0
                punti=sum(e['punti'] for e in esiti)
                db.session.add(TentativoH5Lab(utente_id=g.utente.id,contratto_id=ident,punti=punti,esiti=json.dumps(esiti)))
                if punti==100 and not EvidenzaAvanzataLab.query.filter_by(utente_id=g.utente.id,blocco='H5').first():
                    db.session.add(EvidenzaAvanzataLab(utente_id=g.utente.id,blocco='H5',evidenza=json.dumps(dict(contratto=ident,punti=punti))))
            else:
                raise ValueError('Azione sconosciuta.')
            db.session.commit()
            return redirect(url_for('laboratorio_avanzato.agenzie'))
        except (ValueError,InvalidOperation,KeyError,Errore) as exc:
            db.session.rollback()
            errore=str(exc)
    contratti=ContrattoAgenziaLab.query.order_by(ContrattoAgenziaLab.id.desc()).all()
    return render_template('adempimenti/agenzie.html',contratti=contratti,tipi=TipoCamera.query.all(),
        prenotazioni=Prenotazione.query.filter_by(stato='confermata').all(),abilitato=abilitato,errore=errore,
        disponibilita={c.id:disponibilita_agenzia(c.id,oggi_lavoro()) for c in contratti},
        rendiconti={c.id:rendiconto_agenzia(c.id) for c in contratti},
        associati={c.id:prenotazioni_agenzia(c.id) for c in contratti},
        tentativi=[dict(punti=t.punti,esiti=json.loads(t.esiti)) for t in TentativoH5Lab.query.filter_by(utente_id=g.utente.id).order_by(TentativoH5Lab.id.desc()).limit(20).all()])


@bp.route('/laboratorio-avanzato/ospiti',methods=['GET','POST'])
def ospiti():
    from decimal import Decimal, InvalidOperation
    from models import Ospite, ProfiloOspiteLab, EventoConsensoH8Lab, TentativoH8Lab
    from servizi_h4_h9 import trova,storico_ospite,duplicati_ospite,consenso_ospite_lab
    from hotel import blocca_spazio
    if g.spazio.tipo not in ('formazione','demo'):
        abort(403)
    abilitato=not g.utente.gestore and g.utente.ruolo in ('admin','reception')
    ident=request.values.get('id',type=int)
    errore=None
    if request.method=='POST':
        if not abilitato or not _csrf_ok():
            abort(403)
        try:
            blocca_spazio()
            o=trova(Ospite,ident)
            a=request.form.get('azione')
            if a=='profilo':
                scelta=request.form.get('consenso')
                if scelta not in ('si','no'):
                    raise ValueError('Indicare esplicitamente il consenso.')
                consenso_ospite_lab(ident,request.form.get('preferenza',''),scelta=='si',g.utente.id)
            elif a=='verifica':
                s=storico_ospite(ident)
                p=ProfiloOspiteLab.query.filter_by(ospite_id=ident).first()
                eventi=EventoConsensoH8Lab.query.filter_by(ospite_id=ident,utente_id=g.utente.id).order_by(EventoConsensoH8Lab.id).all()
                esiti=[]
                def add(n,atteso,risposta,ok):
                    esiti.append(dict(indicatore=n,atteso=str(atteso),risposta=str(risposta),punti=25 if ok else 0))
                def num(k):
                    try:
                        x=Decimal(request.form.get(k,'').replace(',','.'))
                        return x if x.is_finite() else None
                    except InvalidOperation:
                        return None
                add('Storico soggiorni',s['soggiorni'],request.form.get('soggiorni'),s['soggiorni']>0 and num('soggiorni')==s['soggiorni'])
                add('Spesa complessiva',s['spesa'],request.form.get('spesa'),s['spesa']>0 and num('spesa')==s['spesa'])
                add('Preferenza','camera silenziosa',p.preferenze if p else '',bool(p) and p.preferenze=='camera silenziosa')
                add('Privacy e duplicati','Revoca dopo consenso e numero duplicati',request.form.get('duplicati'),bool(p) and not p.consenso_marketing and len(eventi)>=2 and any(e.consenso for e in eventi[:-1]) and not eventi[-1].consenso and num('duplicati')==len(duplicati_ospite(ident)))
                punti=sum(e['punti'] for e in esiti)
                db.session.add(TentativoH8Lab(utente_id=g.utente.id,ospite_id=ident,punti=punti,esiti=json.dumps(esiti)))
                if punti==100 and not EvidenzaAvanzataLab.query.filter_by(utente_id=g.utente.id,blocco='H8').first():
                    db.session.add(EvidenzaAvanzataLab(utente_id=g.utente.id,blocco='H8',evidenza=json.dumps(dict(ospite=ident,punti=punti))))
            else:
                raise ValueError('Azione sconosciuta.')
            db.session.commit()
            return redirect(url_for('laboratorio_avanzato.ospiti',id=ident))
        except (ValueError,InvalidOperation) as exc:
            db.session.rollback()
            errore=str(exc)
    o=Ospite.query.filter_by(id=ident).first() if ident else None
    return render_template('adempimenti/ospiti.html',ospiti=Ospite.query.order_by(Ospite.cognome,Ospite.nome).all(),
        ospite=o,storico=storico_ospite(o.id) if o else None,duplicati=duplicati_ospite(o.id) if o else [],
        profilo=ProfiloOspiteLab.query.filter_by(ospite_id=o.id).first() if o else None,
        eventi=EventoConsensoH8Lab.query.filter_by(ospite_id=o.id).order_by(EventoConsensoH8Lab.id.desc()).all() if o else [],
        abilitato=abilitato,errore=errore,
        tentativi=[dict(punti=t.punti,esiti=json.loads(t.esiti)) for t in TentativoH8Lab.query.filter_by(utente_id=g.utente.id).order_by(TentativoH8Lab.id.desc()).limit(20).all()])


@bp.route('/laboratorio-avanzato/statistiche',methods=['GET','POST'])
def statistiche_h9():
    from datetime import date,timedelta
    from decimal import Decimal,InvalidOperation,ROUND_HALF_UP
    from flask import Response
    import csv,io
    from models import ExportIstatLab,TentativoH9Lab
    from statistiche_h9 import giornaliero,esporta,CAMPI
    from servizi_h4_h9 import trova
    if g.spazio.tipo not in ('formazione','demo'):
        abort(403)
    abilitato=not g.utente.gestore and g.utente.ruolo in ('admin','reception')
    errore=None
    righe=[]
    dal=oggi_lavoro()-timedelta(days=7)
    al=oggi_lavoro()
    try:
        if request.args.get('download'):
            x=trova(ExportIstatLab,request.args.get('download',type=int))
            return Response(x.contenuto_csv,mimetype='text/csv',headers={'Content-Disposition':f'attachment; filename=SIMULAZIONE_H9_{x.id}.csv'})
        if request.method=='POST':
            if not abilitato or not _csrf_ok():
                abort(403)
            a=request.form.get('azione')
            if a=='export':
                x=esporta(date.fromisoformat(request.form['dal']),date.fromisoformat(request.form['al']))
            elif a=='verifica':
                x=trova(ExportIstatLab,request.form.get('id',type=int))
                rr=list(csv.DictReader(io.StringIO(x.contenuto_csv),delimiter=';'))
                if not rr or not set(CAMPI).issubset(rr[0]):
                    raise ValueError('Export H9 non valido.')
                cap=sum(int(r['disponibili']) for r in rr)
                occ=sum(int(r['occupate']) for r in rr)
                pct=(Decimal(occ)*100/cap).quantize(Decimal('.01'),rounding=ROUND_HALF_UP) if cap else Decimal(0)
                esiti=[]
                for k,atteso in [('arrivi',sum(int(r['arrivi']) for r in rr)),('italiani',sum(int(r['italiani']) for r in rr)),('stranieri',sum(int(r['stranieri']) for r in rr)),('occupazione',pct)]:
                    risposta=request.form.get(k,'')
                    try:
                        n=Decimal(risposta.replace(',','.'))
                        ok=n.is_finite() and n==atteso
                    except InvalidOperation:
                        ok=False
                    esiti.append(dict(indicatore=k,atteso=str(atteso),risposta=risposta,punti=25 if ok else 0))
                punti=sum(e['punti'] for e in esiti)
                db.session.add(TentativoH9Lab(utente_id=g.utente.id,export_id=x.id,punti=punti,esiti=json.dumps(esiti)))
                if punti==100 and occ>0 and not EvidenzaAvanzataLab.query.filter_by(utente_id=g.utente.id,blocco='H9').first():
                    db.session.add(EvidenzaAvanzataLab(utente_id=g.utente.id,blocco='H9',evidenza=json.dumps(dict(export=x.id,punti=punti))))
            else:
                raise ValueError('Azione sconosciuta.')
            db.session.commit()
            return redirect(url_for('laboratorio_avanzato.statistiche_h9',dal=x.dal.isoformat(),al=x.al.isoformat()))
        dal=date.fromisoformat(request.args.get('dal',dal.isoformat()))
        al=date.fromisoformat(request.args.get('al',al.isoformat()))
        righe=giornaliero(dal,al)
    except (ValueError,InvalidOperation,KeyError) as exc:
        db.session.rollback()
        errore=str(exc)
    return render_template('adempimenti/statistiche_h9.html',dal=dal,al=al,righe=righe,errore=errore,abilitato=abilitato,
        exports=ExportIstatLab.query.order_by(ExportIstatLab.id.desc()).all(),
        tentativi=[dict(punti=t.punti,esiti=json.loads(t.esiti)) for t in TentativoH9Lab.query.filter_by(utente_id=g.utente.id).order_by(TentativoH9Lab.id.desc()).limit(20).all()])


@bp.route('/laboratorio-avanzato/agenzie/<int:ident>/rendiconto')
def rendiconto_h5(ident):
    from flask import Response
    from servizi_h4_h9 import trova,rendiconto_agenzia
    from models import ContrattoAgenziaLab
    from contabilita_h5 import riconcilia
    import csv,io
    if g.spazio.tipo not in ('formazione','demo'):
        abort(403)
    try:
        c=trova(ContrattoAgenziaLab,ident)
        r=rendiconto_agenzia(ident)
    except ValueError:
        abort(404)
    if request.args.get('formato')=='csv':
        out=io.StringIO()
        w=csv.writer(out,delimiter=';')
        w.writerow(['SIMULAZIONE DIDATTICA - NON INVIARE'])
        w.writerow(['Prenotazione','Base','Commissione','Netto'])
        for x in r['righe']:
            w.writerow([x['codice'],x['base'],x['commissione'],x['netto']])
        w.writerow(['Totale',r['base'],r['commissione'],r['netto']])
        return Response(out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':f'attachment; filename=H5-{ident}.csv'})
    errore=None
    p=None
    try:
        p=riconcilia(r['base'],r['commissione'],request.args.get('incasso','0'))
    except (ValueError,ArithmeticError) as exc:
        errore=str(exc)
    return render_template('adempimenti/rendiconto_h5.html',c=c,r=r,p=p,errore=errore)


@bp.route('/laboratorio-avanzato/agenzie/<int:ident>/partitario',methods=['GET','POST'])
def partitario_h5(ident):
    from datetime import date
    from decimal import Decimal
    from models import ContrattoAgenziaLab,PartitaAgenziaLab
    from servizi_h4_h9 import trova,prenotazioni_agenzia
    from partitario_h5 import apri,incassa,partitario,storna_incasso
    if g.spazio.tipo not in ('formazione','demo'):
        abort(403)
    try:
        c=trova(ContrattoAgenziaLab,ident)
    except ValueError:
        abort(404)
    abilitato=not g.utente.gestore and g.utente.ruolo in ('admin','reception')
    errore=None
    if request.method=='POST':
        if not abilitato or not _csrf_ok():
            abort(403)
        try:
            f=request.form
            if f.get('azione')=='apri':
                apri(ident,int(f['prenotazione']),date.fromisoformat(f['scadenza']),Decimal(f['aliquota']),f['fonte'])
            elif f.get('azione')=='incassa':
                p=trova(PartitaAgenziaLab,int(f['partita']))
                if p.contratto_id!=ident:
                    raise ValueError('Partita di altro contratto.')
                incassa(p.id,date.fromisoformat(f['data']),f['importo'],f['riferimento'])
            elif f.get('azione')=='storna_incasso':
                storna_incasso(int(f['incasso']),ident,f['motivo'],g.utente.id)
            else:
                raise ValueError('Azione sconosciuta.')
            db.session.commit()
            return redirect(url_for('laboratorio_avanzato.partitario_h5',ident=ident))
        except (ValueError,ArithmeticError,KeyError) as exc:
            db.session.rollback()
            errore=str(exc)
    return render_template('adempimenti/partitario_h5.html',c=c,righe=partitario(ident),
        prenotazioni=[p for p in prenotazioni_agenzia(ident) if p.stato=='partita'],abilitato=abilitato,errore=errore)


@bp.route('/laboratorio-avanzato/agenzie/<int:ident>/banca',methods=['GET','POST'])
def banca_h5(ident):
    from datetime import date
    from models import ContrattoAgenziaLab
    from servizi_h4_h9 import trova
    from partitario_h5 import registra_banca,importa_banca,abbina_banca,storna_banca,stato_banca,partitario,giornale_partita,abbina_cumulativo
    if g.spazio.tipo not in ('formazione','demo'):
        abort(403)
    try:
        c=trova(ContrattoAgenziaLab,ident)
    except ValueError:
        abort(404)
    abilitato=not g.utente.gestore and g.utente.ruolo in ('admin','reception')
    errore=None
    if request.method=='POST':
        if not abilitato or not _csrf_ok():
            abort(403)
        try:
            f=request.form
            a=f.get('azione')
            if a=='registra':
                registra_banca(date.fromisoformat(f['data']),f['riferimento'],f['importo'])
            elif a=='importa':
                importa_banca(request.files['csv'].read(1000001))
            elif a=='abbina':
                abbina_banca(int(f['movimento']),int(f['incasso']),ident)
            elif a=='cumulativo':
                abbina_cumulativo(int(f['movimento']),[int(x) for x in f.getlist('incassi')],ident)
            elif a=='storna':
                storna_banca(int(f['incasso']),ident,f['motivo'],g.utente.id)
            else:
                raise ValueError('Azione sconosciuta.')
            db.session.commit()
            return redirect(url_for('laboratorio_avanzato.banca_h5',ident=ident))
        except (ValueError,ArithmeticError,KeyError) as exc:
            db.session.rollback()
            errore=str(exc)
    return render_template('adempimenti/banca_h5.html',c=c,s=stato_banca(ident),
        giornali=[giornale_partita(r) for r in partitario(ident)],abilitato=abilitato,errore=errore)
