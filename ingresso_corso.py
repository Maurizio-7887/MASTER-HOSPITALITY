"""Ingresso degli iscritti al corso online Hotel Management, senza una seconda password.

MasterLedger Academy firma un biglietto con CORSO_CHIAVE (stesso valore nei due programmi, almeno 32 caratteri). Il biglietto vale due minuti,
porta solo codice, nome e scadenza dell'allievo e arriva con una richiesta POST. Alla prima visita si crea il suo Hotel Le Logge Academy.
Senza CORSO_CHIAVE la pagina non esiste.
"""
import base64
import binascii
import hashlib
import hmac
import json
import time
from datetime import date, datetime

from flask import Blueprint, abort, current_app, redirect, render_template, request, session, url_for
from sqlalchemy.exc import IntegrityError

from models import Spazio, Utente, db

bp = Blueprint('ingresso_corso', __name__)
MIN_CHIAVE, DURATA, CORSO, SCENARIO = 32, 120, 'Hotel Management online', 'academy_logge'


def leggi(chiave, biglietto, adesso=None):
    """Dati del biglietto, oppure None se firma, tempo o contenuto non tornano."""
    corpo, _, firma = (biglietto or '').rpartition('.')
    atteso = hmac.new(chiave.encode(), corpo.encode(), hashlib.sha256).hexdigest()
    if not corpo or not hmac.compare_digest(firma.encode(), atteso.encode()):
        return None
    try:
        d = json.loads(base64.urlsafe_b64decode(corpo))
        uid, fino = int(d['id']), date.fromisoformat(d['fino']) if d.get('fino') else None
        eta = (adesso or time.time()) - int(d['t'])
    except (ValueError, KeyError, TypeError, binascii.Error):
        return None
    if uid < 1 or not -30 <= eta <= DURATA or (fino and fino < date.today()):
        return None
    return {'id': uid, 'nome': ' '.join(str(d.get('nome') or '').split())[:60] or 'Allievo', 'fino': fino}


def allievo(d):
    """L'accesso dell'allievo: lo trova, oppure crea spazio e utente."""
    from piattaforma import crea_spazio, password_casuale
    username = f"corso.online.{d['id']}"
    trova = lambda: Utente.query.filter_by(username=username).first()  # noqa: E731
    u = trova()
    if not u:
        try:
            crea_spazio(f"{CORSO} · {d['nome']}", 'formazione', d['fino'], '', SCENARIO, (d['nome'], username, password_casuale()))
        except (IntegrityError, ValueError):   # doppio clic: l'altra richiesta l'ha appena creato
            db.session.rollback()
        u = trova()
    if u:
        db.session.get(Spazio, u.spazio_id).scadenza = d['fino']
    return u


@bp.route('/ingresso-corso', methods=['GET', 'POST'])
def entra():
    chiave = current_app.config.get('CORSO_CHIAVE') or ''
    if len(chiave) < MIN_CHIAVE:
        abort(404)
    d = leggi(chiave, request.form.get('biglietto')) if request.method == 'POST' else None
    u = allievo(d) if d else None
    if not u or not u.attivo:
        return render_template('accesso/login.html', next=None,
                               errore='Collegamento scaduto: torna al corso, ricarica la pagina e premi di nuovo «Entra nel gestionale».'), 403
    session.clear()
    session['uid'] = u.id
    session.permanent = True
    u.ultimo_accesso = datetime.utcnow()
    db.session.commit()
    return redirect(url_for('index'))
