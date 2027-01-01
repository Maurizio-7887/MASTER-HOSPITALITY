"""Settimana di lavoro Academy: consegne del turno, rapporto e chiusura."""
from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError

import academy_relazione as rel
import academy_settimana as s
from academy_registro import tentativo
from blueprints.academy_b import _accesso
from models import db

bp = Blueprint('academy_settimana', __name__, url_prefix='/academy/settimana')


def _mostra(errore=None, stato=200):
    return render_template('academy/settimana.html', sett=s.vista(g.utente.id), errore=errore, risposte=request.form), stato


@bp.get('')
def pagina():
    _accesso()
    return _mostra()


@bp.post('/prepara')
def prepara():
    _accesso(True)
    try:
        s.prepara(g.utente.id)
        rel.fotografa()
        db.session.commit()
    except (ValueError, IntegrityError) as e:
        db.session.rollback()
        return _mostra(str(e) if isinstance(e, ValueError) else 'Preparazione già in corso: ricarica la pagina.', 409)
    flash('La settimana comincia: leggi le consegne del giorno 1.', 'ok')
    return redirect(url_for('academy_settimana.pagina'))


@bp.post('/rapporto')
def rapporto():
    _accesso(True)
    try:
        n = request.form.get('turno', type=int)
        codice = s.CODICI[n - 1] if n in range(1, 8) else ''
        consegna = rel.consegna(g.utente.id, codice) if codice else None
        stato, msg = s.rapporto(g.utente.id, n, request.form)
        if stato == 200:
            rel.registra(g.utente.id, codice, consegna, request.form.to_dict())
        db.session.commit()       # anche un tentativo sbagliato si conta
        if stato in (200, 422) and n in range(1, 8):
            tentativo(g.utente.id, s.CODICI[n - 1], stato == 200, '' if stato == 200 else msg)
    except IntegrityError:
        db.session.rollback()
        stato, msg = 409, 'Rapporto già in corso di invio: ricarica la pagina.'
    if stato != 200:
        return _mostra(msg, stato)
    flash(msg, 'ok')
    return redirect(url_for('academy_settimana.pagina'))
