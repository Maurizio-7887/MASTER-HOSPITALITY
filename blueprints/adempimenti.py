"""Laboratorio documenti, ISTAT e dichiarazione imposta. Nessuna comunicazione reale."""
from datetime import date, timedelta, datetime
import csv
import io
import json
import math
from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError
from accesso import _csrf_ok
from models import Alloggiato, DocumentoLab, Prenotazione, ResidenzaLab, RettificaDocumentoLab, db
from adempimenti_lab import statistiche, imposta_annua, riepilogo_fiscale

bp=Blueprint("adempimenti",__name__)
REGIONI=["Abruzzo","Basilicata","Calabria","Campania","Emilia-Romagna","Friuli-Venezia Giulia","Lazio","Liguria","Lombardia","Marche","Molise","Piemonte","Puglia","Sardegna","Sicilia","Toscana","Trentino-Alto Adige","Umbria","Valle d'Aosta","Veneto"]


def _csv(nome,headers,rows):
    f=io.StringIO(); w=csv.writer(f,delimiter=";"); w.writerow(headers)
    w.writerows([[("'" + x if isinstance(x,str) and x.lstrip().startswith(("=","+","-","@")) else x) for x in r] for r in rows])
    return Response('\ufeff'+f.getvalue(),mimetype="text/csv",headers={"Content-Disposition":f'attachment; filename="{nome}_LAB.csv"'})


@bp.route("/adempimenti")
def pagina():
    oggi=date.today()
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
    da_emettere=[p for p in chiuse if not DocumentoLab.query.filter_by(prenotazione_id=p.id).first()]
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
        return _csv(f"corrispettivi_{da:%Y_%m}",["numero_lab","data","prenotazione","servizi_iva_inclusa","imposta_soggiorno","totale","incassato","stato","motivo_annullo"],
                    ([d.numero,d.data,d.prenotazione_id,(s:=json.loads(d.snapshot))["servizi"],s["tassa"]["totale"],s["totale"],s["pagato"],"annullato" if (r:=RettificaDocumentoLab.query.filter_by(documento_id=d.id).first()) else "emesso",r.motivo if r else ""] for d in docs))
    return render_template("adempimenti/pagina.html",da=da,anno=anno,istat=istat,mancanti=mancanti,imp=imp,docs=docs,da_emettere=da_emettere,solo_schedine=solo_schedine)


@bp.route("/adempimenti/<int:pid>/documento",methods=["GET","POST"])
def documento(pid):
    p=Prenotazione.query.filter_by(id=pid).first_or_404()
    if request.method=="POST":
        if not _csrf_ok(): abort(400)
        import hotel as h
        h.blocca_spazio()
        db.session.refresh(p)
    doc=DocumentoLab.query.filter_by(prenotazione_id=pid).first()
    if doc:
        rettifica=RettificaDocumentoLab.query.filter_by(documento_id=doc.id).first()
        if request.method=="POST" and request.form.get("azione")=="rettifica" and not rettifica:
            motivo=(request.form.get("motivo") or "").strip()[:240]
            if not motivo:
                flash("Indica il motivo dell’annullo simulato.", "err")
            else:
                db.session.add(RettificaDocumentoLab(documento_id=doc.id,motivo=motivo))
                db.session.commit()
            return redirect(url_for("adempimenti.documento",pid=pid))
        return render_template("adempimenti/documento.html",p=p,d=doc,s=json.loads(doc.snapshot),rettifica=rettifica)
    if p.stato!="partita":
        abort(400,"Chiudi il soggiorno prima di emettere un documento di laboratorio.")
    s=riepilogo_fiscale(p)
    if request.method=="POST":
        if not _csrf_ok(): abort(400)
        if not request.form.get("conferma") or not math.isfinite(s["saldo"]) or abs(s["saldo"])>.005 or len(p.alloggiati)!=p.persone:
            flash("Verifica il conto chiuso a saldo zero, le schedine di tutti gli ospiti e conferma la simulazione.", "err")
        else:
            db.session.add(DocumentoLab(prenotazione_id=p.id,numero="LAB-"+p.codice,data=date.today(),snapshot=json.dumps(s,ensure_ascii=False)))
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                if not DocumentoLab.query.filter_by(prenotazione_id=p.id).first(): raise
            from corso import evento_lab
            evento_lab("lab_documento")
            return redirect(url_for("adempimenti.documento",pid=p.id))
    return render_template("adempimenti/documento.html",p=p,d=None,s=s)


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
        doc = DocumentoLab.query.filter_by(prenotazione_id=p.id).first()
        if doc and not RettificaDocumentoLab.query.filter_by(documento_id=doc.id).first():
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
    return render_template("adempimenti/schedine.html",p=p)
