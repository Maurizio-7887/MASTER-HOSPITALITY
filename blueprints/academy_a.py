"""Percorso Academy A01-A12: accesso, preparazione e verifica indipendenti."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError
from accesso import _csrf_ok
from academy import academy_attiva
from academy_registro import tentativo
from academy_parte_a import guida, prepara, verifica
from models import db
import academy_relazione as rel
import hotel as h

bp=Blueprint('academy_a',__name__,url_prefix='/academy/parte-a')


def _accesso(scrittura=False):
    if not academy_attiva() or not g.get('utente') or not g.get('spazio') or g.spazio.tipo!='formazione' or g.utente.ruolo not in ('admin','reception'):
        abort(403)
    if scrittura and (g.utente.gestore or g.utente.spazio_id!=g.spazio_id or not _csrf_ok()):
        abort(403)


@bp.get('')
def pagina():
    _accesso()
    return render_template('academy/parte_a.html',percorso=guida(g.utente.id))


@bp.post('/prepara')
def prepara_caso():
    _accesso(True)
    try:
        prepara()
        rel.fotografa()
        db.session.commit()
    except (ValueError,h.Errore,IntegrityError) as exc:
        db.session.rollback()
        return render_template('academy/parte_a.html',percorso=guida(g.utente.id),errore=str(exc) if not isinstance(exc,IntegrityError) else 'Preparazione già in corso; ricarica.'),409
    flash('Caso operativo pronto. Segui Virgilio dalla lezione A01.','ok')
    return redirect(url_for('academy_a.pagina'))


@bp.post('/verifica')
def verifica_lezione():
    _accesso(True)
    try:
        consegna=rel.consegna(g.utente.id,request.form.get('codice',''))
        status,msg=verifica(g.utente.id,request.form.get('codice',''),request.form.get('risposta',''))
        if status==200:
            rel.registra(g.utente.id,request.form.get('codice',''),consegna,request.form.get('risposta',''))
            db.session.commit()
            tentativo(g.utente.id,request.form.get('codice',''),True)
            flash(msg,'ok')
            return redirect(url_for('academy_a.pagina'))
        db.session.rollback()
        if status==422: tentativo(g.utente.id,request.form.get('codice',''),False,msg)
        return render_template('academy/parte_a.html',percorso=guida(g.utente.id),errore=msg),status
    except IntegrityError:
        db.session.rollback()
        return render_template('academy/parte_a.html',percorso=guida(g.utente.id),errore='Verifica già in corso: ricarica la pagina.'),409
