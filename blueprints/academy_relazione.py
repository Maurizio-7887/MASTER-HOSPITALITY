"""Relazione professionale: la vede l'allievo sul proprio lavoro e il docente su ogni allievo."""
from datetime import datetime

from flask import Blueprint, g, redirect, render_template, request, url_for

import academy_relazione as r
from academy_registro import ora_italiana
from blueprints.academy_a import _accesso

bp = Blueprint('academy_relazione', __name__, url_prefix='/academy/relazione')


@bp.get('')
def pagina():
    _accesso()
    if g.utente.gestore:
        return redirect(url_for('piattaforma.docente'))
    schede = r.relazione(g.utente.id)
    return render_template('academy/relazione.html', schede=schede, sintesi=r.sintesi(schede), nome=g.utente.nome, corso=g.spazio.nome.split(' · ')[0],
                           ora=ora_italiana(datetime.utcnow()), docente=False, uid=None, solo='', fatte=False)
