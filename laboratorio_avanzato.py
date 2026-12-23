"""Front office avanzato: progressione separata dal corso storico."""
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
