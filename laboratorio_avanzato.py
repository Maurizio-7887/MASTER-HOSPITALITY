"""Front office avanzato: progressione separata dal corso storico."""
from flask import Blueprint, render_template, request, abort, redirect, url_for
from accesso import _csrf_ok
from models import db, DocumentoLab, NotaCreditoLab, DettaglioCreditoLab, EsitoFiscaleLab, Impostazione
from adempimenti_lab import documento_valido
from fiscale_avanzato import centesimi
import json

bp = Blueprint("laboratorio_avanzato", __name__)

@bp.route("/laboratorio-avanzato", methods=["GET", "POST"])
def pagina():
    documenti = []
    for d in DocumentoLab.query.order_by(DocumentoLab.id).all():
        s = json.loads(d.snapshot)
        valido = documento_valido(d.prenotazione_id)
        if valido and valido.id == d.id and s.get("tipo_documento") == "elettronica":
            documenti.append(d)
    if request.method == "POST":
        if not _csrf_ok():
            abort(400)
        d = next((x for x in documenti if x.id == request.form.get("documento", type=int)), None)
        if not d:
            abort(400, "Emetti prima una fattura elettronica LAB valida.")
        note = NotaCreditoLab.query.filter_by(documento_id=d.id).all()
        esito = EsitoFiscaleLab.query.filter_by(documento_id=d.id, stato="accettato").first()
        if not note or not esito:
            abort(400, "Registra almeno una nota di credito e un esito accettato simulato.")
        if any(not DettaglioCreditoLab.query.filter_by(nota_id=n.id).first() for n in note):
            abort(400, "Manca il dettaglio IVA di una nota.")
        try:
            risposta = centesimi(request.form.get("risposta", "").replace(",", "."))
        except ValueError:
            abort(400, "Inserisci il netto documentale in euro.")
        atteso = centesimi(json.loads(d.snapshot)["totale"]) - sum(n.importo for n in note)
        if risposta != atteso:
            abort(400, "Sottrai tutte le note di credito dal totale originale, senza sottrarre gli incassi.")
        from datetime import datetime, timezone
        from flask import g
        Impostazione.scrivi("avanzato_h1_completato", "1")
        Impostazione.scrivi("avanzato_h1_evidenza", json.dumps({
            "utente": g.utente.username, "quando": datetime.now(timezone.utc).isoformat(),
            "documento": d.numero, "note": [n.numero for n in note], "netto": str(atteso)
        }))
        db.session.commit()
        return redirect(url_for("laboratorio_avanzato.pagina"))
    return render_template("adempimenti/avanzato.html", documenti=documenti,
                           completato=Impostazione.leggi("avanzato_h1_completato") == "1")
