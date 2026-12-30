"""Laboratorio documenti, ISTAT e dichiarazione imposta. Nessuna comunicazione reale."""
from academy import oggi_lavoro
from datetime import date, timedelta, datetime
import csv
import io
import json
import math
import re
from uuid import uuid4
from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError
from accesso import _csrf_ok
from models import Alloggiato, DocumentoLab, Prenotazione, ResidenzaLab, RettificaDocumentoLab, db
from adempimenti_lab import documenti_di, documento_valido, statistiche, imposta_annua, riepilogo_fiscale

bp=Blueprint("adempimenti",__name__)
REGIONI=["Abruzzo","Basilicata","Calabria","Campania","Emilia-Romagna","Friuli-Venezia Giulia","Lazio","Liguria","Lombardia","Marche","Molise","Piemonte","Puglia","Sardegna","Sicilia","Toscana","Trentino-Alto Adige","Umbria","Valle d'Aosta","Veneto"]


def _csv(nome,headers,rows):
    f=io.StringIO(); w=csv.writer(f,delimiter=";"); w.writerow(headers)
    w.writerows([[("'" + x if isinstance(x,str) and x.lstrip().startswith(("=","+","-","@")) else x) for x in r] for r in rows])
    return Response('\ufeff'+f.getvalue(),mimetype="text/csv",headers={"Content-Disposition":f'attachment; filename="{nome}_LAB.csv"'})


@bp.route("/adempimenti")
def pagina():
    oggi=oggi_lavoro()
    try:
        da=date.fromisoformat(request.args.get("mese",oggi.strftime("%Y-%m"))+"-01")
        anno=int(request.args.get("anno",da.year))
        if not 1900<=anno<=9998 or not 1900<=da.year<=9998: raise ValueError()
    except ValueError:
        abort(400,"Periodo non valido")
    a=(da.replace(day=28)+timedelta(days=4)).replace(day=1)
    solo_schedine=request.args.get("ambito")=="lab"
    istat,mancanti=statistiche(da,a,solo_schedine=solo_schedine)
    imp=imposta_annua(anno)
    docs=DocumentoLab.query.filter(DocumentoLab.data>=da,DocumentoLab.data<a).order_by(DocumentoLab.data,DocumentoLab.id).all()
    chiuse=Prenotazione.query.filter(Prenotazione.stato=="partita",Prenotazione.checkout_il>=datetime.combine(da,datetime.min.time()),Prenotazione.checkout_il<datetime.combine(a,datetime.min.time())).order_by(Prenotazione.checkout_il.desc()).all()
    da_emettere=[p for p in chiuse if not documento_valido(p.id)]
    annulli={r.documento_id:r for r in RettificaDocumentoLab.query.all()}
    validi=[json.loads(d.snapshot) for d in docs if d.id not in annulli]
    totali=dict(n=len(validi),annullati=len(docs)-len(validi),totale=round(sum(x['totale'] for x in validi),2),tassa=round(sum(x['tassa']['totale'] for x in validi),2))
    # Registro separato per data della nota, senza riscrivere fatture o incassi.
    from models import NotaCreditoLab
    from fiscale_avanzato import centesimi
    note_periodo = NotaCreditoLab.query.filter(NotaCreditoLab.data >= da, NotaCreditoLab.data < a).order_by(NotaCreditoLab.id).all()
    credito_periodo = sum((n.importo for n in note_periodo), centesimi(0))
    from models import DettaglioCreditoLab
    riepilogo_iva = {}
    def gruppo_iva(aliquota):
        return riepilogo_iva.setdefault(centesimi(aliquota), dict(imponibile=centesimi(0), iva=centesimi(0), lordo=centesimi(0)))
    for snap in validi:
        for gruppo in snap["iva"]:
            dest = gruppo_iva(gruppo["aliquota"])
            for k in ("imponibile", "iva", "lordo"):
                dest[k] += centesimi(gruppo[k])
    note_senza_dettaglio = 0
    for nota in note_periodo:
        det = DettaglioCreditoLab.query.filter_by(nota_id=nota.id).first()
        if not det:
            note_senza_dettaglio += 1
            continue
        dest = gruppo_iva(det.aliquota)
        dest["imponibile"] -= det.imponibile
        dest["iva"] -= det.iva
        dest["lordo"] -= nota.importo
    totali["iva_netto"] = sorted(riepilogo_iva.items())
    totali["note_senza_dettaglio"] = note_senza_dettaglio
    totali["credito_servizi"] = float(credito_periodo)
    totali["netto_documentale"] = float(centesimi(totali["totale"]) - credito_periodo)
    if request.args.get("formato") == "note_credito":
        return _csv(f"note_credito_{da:%Y_%m}", ["avviso", "numero", "fattura_originale", "data", "credito_lordo_servizi", "motivo"],
                    [("SIMULAZIONE DIDATTICA - NON INVIARE", n.numero,
                      DocumentoLab.query.filter_by(id=n.documento_id).first_or_404().numero,
                      n.data, n.importo, n.motivo) for n in note_periodo])
    formato=request.args.get("formato")
    if formato=="istat":
        if istat and not mancanti:
            from corso import evento_lab
            evento_lab("lab_istat")
        return _csv(f"movimento_{da:%Y_%m}" + ("_solo_schedine" if solo_schedine else ""),["paese_residenza","regione","arrivi_effettivi","pernottamenti_trascorsi"],istat)
    if formato=="imposta":
        if any(r["pernottamenti"] for r in imp):
            from corso import evento_lab
            evento_lab("lab_imposta")
        keys=("trimestre","pernottamenti","tassati","esenti","importo","stimati")
        return _csv(f"imposta_{anno}",keys,([r[k] for k in keys] for r in imp))
    if formato=="documenti":
        righe=[]
        for d in docs:
            x,r=json.loads(d.snapshot),annulli.get(d.id)
            righe.append([d.numero,d.data,x["codice"],x["servizi"],x["tassa"]["totale"],x["totale"],x["pagato"],
                          "annullato" if r else "valido",r.motivo if r else "",x.get("sostituisce") or ""])
        righe.append(["TOTALE DOCUMENTI VALIDI","","",round(sum(x["servizi"] for x in validi),2),totali["tassa"],totali["totale"],
                      round(sum(x["pagato"] for x in validi),2),"","",""])
        return _csv(f"corrispettivi_{da:%Y_%m}",["numero_lab","data","prenotazione","servizi_iva_inclusa","imposta_soggiorno","totale","incassato","stato","motivo_annullo","sostituisce"],righe)
    return render_template("adempimenti/pagina.html",da=da,anno=anno,istat=istat,mancanti=mancanti,imp=imp,docs=docs,da_emettere=da_emettere,solo_schedine=solo_schedine,annulli=annulli,totali=totali)


@bp.route("/adempimenti/<int:pid>/documento",methods=["GET","POST"])
def documento(pid):
    p=Prenotazione.query.filter_by(id=pid).first_or_404()
    if request.method=="POST":
        if not _csrf_ok(): abort(400)
        import hotel as h
        h.blocca_spazio()
        db.session.refresh(p)
    catena=documenti_di(pid)
    valido=documento_valido(pid)
    from models import NotaCreditoLab, EsitoFiscaleLab, OperazioneFiscaleLab
    lab = g.spazio.tipo in ("formazione", "demo")
    if request.method == "POST" and request.form.get("azione") in ("credito", "esito"):
        if not lab:
            abort(403)
        from fiscale_avanzato import importo_credito
        azione = request.form["azione"]
        motivo = (request.form.get("motivo") or "").strip()[:240]
        try:
            token = request.form.get("token_operazione", "")
            if not re.fullmatch(r"[a-f0-9]{32}", token):
                raise ValueError("Modulo scaduto: ricarica la pagina.")
            if OperazioneFiscaleLab.query.filter_by(token=token).first():
                return redirect(url_for("adempimenti.documento", pid=pid))
            if not valido or request.form.get("documento_id", type=int) != valido.id or not motivo:
                raise ValueError("Serve un documento valido e una motivazione.")
            snap = json.loads(valido.snapshot)
            if azione == "credito":
                if snap.get("tipo_documento") not in ("fattura", "elettronica"):
                    raise ValueError("La nota di credito LAB richiede una fattura.")
                if snap.get("tipo_documento") == "elettronica":
                    ultimo = EsitoFiscaleLab.query.filter_by(documento_id=valido.id).order_by(EsitoFiscaleLab.id.desc()).first()
                    if not ultimo or ultimo.stato != "accettato":
                        raise ValueError("Prima registra un esito accettato simulato.")
                note = NotaCreditoLab.query.filter_by(documento_id=valido.id).all()
                importo = importo_credito(request.form.get("importo"), snap["servizi"], sum(n.importo for n in note))
                from models import DettaglioCreditoLab
                from fiscale_avanzato import ripartizione_credito, centesimi
                aliquota = centesimi(request.form.get("aliquota"))
                precedenti = []
                for n in note:
                    det = DettaglioCreditoLab.query.filter_by(nota_id=n.id).first()
                    if not det:
                        raise ValueError("Nota precedente senza dettaglio IVA: verifica docente necessaria.")
                    if det.aliquota == aliquota:
                        precedenti.append(dict(lordo=n.importo, imponibile=det.imponibile))
                rip = ripartizione_credito(importo, aliquota, snap["iva"], precedenti)
                nota = NotaCreditoLab(documento_id=valido.id, numero=f"{valido.numero}-NC{len(note)+1}", importo=importo, motivo=motivo, data=oggi_lavoro())
                db.session.add(nota)
                db.session.flush()
                db.session.add(DettaglioCreditoLab(nota_id=nota.id, aliquota=rip["aliquota"], imponibile=rip["imponibile"], iva=rip["iva"]))
            else:
                stato = request.form.get("stato")
                if snap.get("tipo_documento") != "elettronica" or stato not in ("accettato", "scartato"):
                    raise ValueError("Seleziona un esito valido per una fattura elettronica LAB.")
                ultimo = EsitoFiscaleLab.query.filter_by(documento_id=valido.id).order_by(EsitoFiscaleLab.id.desc()).first()
                if ultimo and ultimo.stato == "accettato":
                    raise ValueError("Esito accettato definitivo: non registrare ulteriori esiti per questa copia LAB.")
                db.session.add(EsitoFiscaleLab(documento_id=valido.id, stato=stato, motivo=motivo))
            db.session.add(OperazioneFiscaleLab(documento_id=valido.id, token=token, azione=azione))
            db.session.commit()
            flash("Operazione didattica registrata. Nessun invio o rimborso reale.", "ok")
        except (ValueError, IntegrityError) as exc:
            db.session.rollback()
            flash(str(exc) if isinstance(exc, ValueError) else "Operazione concorrente: riprova.", "err")
        return redirect(url_for("adempimenti.documento", pid=pid))
    if request.method=="POST" and request.form.get("azione")=="rettifica":
        motivo=(request.form.get("motivo") or "").strip()[:240]
        if not valido:
            flash("Non c'è un documento in vigore da annullare.", "err")
        elif (json.loads(valido.snapshot).get("tipo_documento") and request.form.get("documento_id", type=int) != valido.id):
            flash("Documento cambiato: ricarica la pagina.", "err")
        elif NotaCreditoLab.query.filter_by(documento_id=valido.id).first():
            flash("Documento con note di credito: annullo bloccato per conservare la catena.", "err")
        elif not motivo:
            flash("Indica il motivo dell’annullo: chi controlla deve capire perché il documento non vale più.", "err")
        else:
            db.session.add(RettificaDocumentoLab(documento_id=valido.id,motivo=motivo,data=oggi_lavoro()))
            db.session.commit()
            flash(f"Documento {valido.numero} annullato e conservato. Ora il conto è sbloccato: correggilo, riporta il saldo a zero "
                  "e poi emetti il documento sostitutivo.", "ok")
        return redirect(url_for("adempimenti.documento",pid=pid))
    # Un documento già emesso si può sempre rivedere, anche se annullato: ?doc=<id>
    scelto=next((d for d,_ in catena if d.id==request.args.get("doc",type=int)),None) or valido
    if not scelto and catena and p.stato!="partita":
        scelto=catena[-1][0]
    if scelto:
        if request.method == "GET" and request.args.get("formato") == "xml":
            from fiscale_avanzato import xml_didattico
            snapshot = json.loads(scelto.snapshot)
            if snapshot.get("tipo_documento") != "elettronica":
                abort(400, "XML disponibile solo per fatture elettroniche didattiche.")
            return Response(xml_didattico(scelto.numero, snapshot), mimetype="application/xml", headers={"Content-Disposition": "attachment; filename=fattura_LAB.xml"})
        return render_template("adempimenti/documento.html",p=p,d=scelto,s=json.loads(scelto.snapshot),catena=catena,valido=valido,
                               rettifica=next(r for d,r in catena if d.id==scelto.id), lab=lab, token_credito=uuid4().hex, token_esito=uuid4().hex,
                               note_credito=NotaCreditoLab.query.filter_by(documento_id=scelto.id).order_by(NotaCreditoLab.id).all(),
                               esiti_fiscali=EsitoFiscaleLab.query.filter_by(documento_id=scelto.id).order_by(EsitoFiscaleLab.id).all())
    if p.stato!="partita":
        abort(400,"Chiudi il soggiorno prima di emettere un documento di laboratorio.")
    s=riepilogo_fiscale(p)
    s["sostituisce"]=catena[-1][0].numero if catena else None
    # H1: i vecchi documenti e le vecchie richieste restano compatibili.
    if request.method == "POST" and request.form.get("tipo_documento"):
        if not lab:
            abort(403)
        from fiscale_avanzato import dati_cliente, AVVISO
        try:
            tipo = request.form["tipo_documento"]
            s["cliente_fiscale"] = dati_cliente(tipo, request.form)
            s["tipo_documento"] = tipo
            s["avviso"] = AVVISO
        except ValueError as exc:
            flash(str(exc), "err")
            return redirect(url_for("adempimenti.documento", pid=pid))

    if request.method=="POST":
        if not request.form.get("conferma") or not math.isfinite(s["saldo"]) or abs(s["saldo"])>.005 or len(p.alloggiati)!=p.persone:
            flash("Verifica il conto chiuso a saldo zero, le schedine di tutti gli ospiti e conferma la simulazione.", "err")
        else:
            numero="LAB-"+p.codice+(f"-R{len(catena)}" if catena else "")
            db.session.add(DocumentoLab(prenotazione_id=p.id,numero=numero,data=oggi_lavoro(),snapshot=json.dumps(s,ensure_ascii=False)))
            try:
                db.session.commit()
            except IntegrityError:      # stesso numero emesso da una richiesta simultanea: vale quello
                db.session.rollback()
                if not documento_valido(pid): raise
            from corso import evento_lab
            evento_lab("lab_documento")
            return redirect(url_for("adempimenti.documento",pid=pid))
    return render_template("adempimenti/documento.html",p=p,d=None,s=s,catena=catena,valido=None,lab=lab)


@bp.route("/adempimenti/<int:pid>/residenze",methods=["GET","POST"])
def residenze(pid):
    p=Prenotazione.query.filter_by(id=pid).first_or_404()
    if request.method=="POST":
        if not _csrf_ok(): abort(400)
        for a in p.alloggiati:
            paese=(request.form.get(f"paese_{a.id}") or "").strip()[:80]
            reg=(request.form.get(f"regione_{a.id}") or "").strip()
            if not paese: continue
            if paese.casefold()=="italia":
                paese="Italia"
                if reg not in REGIONI:
                    db.session.rollback();flash("Per la residenza italiana seleziona la regione.", "err")
                    return redirect(url_for("adempimenti.residenze",pid=pid))
            else: reg=""
            r=ResidenzaLab.query.filter_by(alloggiato_id=a.id).first()
            if not r:
                r=ResidenzaLab(alloggiato_id=a.id,paese=paese,regione=reg); db.session.add(r)
            else: r.paese,r.regione=paese,reg
        db.session.commit();flash("Residenze statistiche registrate. Nessun invio.", "ok")
        return redirect(url_for("adempimenti.residenze",pid=pid))
    data={a.id:ResidenzaLab.query.filter_by(alloggiato_id=a.id).first() for a in p.alloggiati}
    return render_template("adempimenti/residenze.html",p=p,data=data,regioni=REGIONI)


@bp.route("/adempimenti/<int:pid>/schedine",methods=["GET","POST"])
def schedine_modifica(pid):
    p=Prenotazione.query.filter_by(id=pid).first_or_404()
    if request.method=="POST":
        if not _csrf_ok(): abort(400)
        import hotel as h
        h.blocca_spazio()
        if documento_valido(p.id):
            flash("Documento LAB emesso: dati del soggiorno congelati.", "err")
            return redirect(url_for("adempimenti.documento",pid=p.id))
        a=Alloggiato.query.filter_by(id=request.form.get("id",type=int),prenotazione_id=p.id).first_or_404()
        try:
            a.data_nascita=date.fromisoformat(request.form.get("data_nascita",""))
        except ValueError:
            flash("Data di nascita non valida.","err")
            return redirect(url_for("adempimenti.schedine_modifica",pid=pid))
        for k,lim in (("tipo",2),("cognome",50),("nome",30),("sesso",1),("luogo_nascita",9),
                      ("provincia_nascita",2),("stato_nascita",9),("cittadinanza",9),("tipo_documento",5),
                      ("numero_documento",20),("luogo_rilascio",9)):
            v=(request.form.get(k) or "").strip()
            if len(v)>lim:
                db.session.rollback();flash(f"Campo {k} troppo lungo.","err")
                return redirect(url_for("adempimenti.schedine_modifica",pid=pid))
            setattr(a,k,v)
        db.session.commit();flash("Schedina aggiornata. Ricontrolla il tracciato.","ok")
        return redirect(url_for("adempimenti.schedine_modifica",pid=pid))
    from adempimenti_lab import CODICI_LAB_COMUNI, CODICI_LAB_DOCUMENTI, CODICI_LAB_STATI
    return render_template("adempimenti/schedine.html", p=p, rep_stati=CODICI_LAB_STATI, rep_comuni=CODICI_LAB_COMUNI,
                           rep_documenti=CODICI_LAB_DOCUMENTI)
