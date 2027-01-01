"""Parte E — L'hotel online."""
from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError

import academy_parte_e as e
import academy_relazione as rel
from academy_registro import tentativo
from blueprints.academy_b import _accesso
from models import db

bp = Blueprint('academy_e', __name__, url_prefix='/academy/parte-e')


def _mostra(errore=None, stato=200):
    return render_template('academy/parte_e.html', percorso=e.guida(g.utente.id), errore=errore), stato


@bp.get('')
def pagina():
    _accesso()
    return _mostra()


@bp.post('/prepara')
def prepara_caso():
    _accesso(True)
    try:
        e.prepara(g.utente.id)
        rel.fotografa()
        db.session.commit()
    except (ValueError, IntegrityError) as x:
        db.session.rollback()
        return _mostra(str(x) if isinstance(x, ValueError) else 'Preparazione già in corso: ricarica.', 409)
    flash('Parte E pronta: si comincia dal sito dell’hotel.', 'ok')
    return redirect(url_for('academy_e.pagina'))


@bp.post('/verifica')
def verifica_lezione():
    _accesso(True)
    codice = request.form.get('codice', '')
    try:
        consegna = rel.consegna(g.utente.id, codice)
        stato, msg = e.verifica(g.utente.id, codice, request.form.get('risposta', ''))
        if stato == 200:
            rel.registra(g.utente.id, codice, consegna, request.form.get('risposta', ''))
            db.session.commit()
            flash(msg, 'ok')
            tentativo(g.utente.id, codice, True)
            return redirect(url_for('academy_e.pagina'))
        db.session.rollback()
        if stato == 422:
            tentativo(g.utente.id, codice, False, msg)
        return _mostra(msg, stato)
    except (ValueError, IntegrityError) as x:
        db.session.rollback()
        return _mostra(str(x) if isinstance(x, ValueError) else 'Verifica già in corso: ricarica.', 409)
