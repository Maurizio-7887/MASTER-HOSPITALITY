"""Avanzamento degli allievi per il pannello docente centrale (MASTERSAPSTYLE). Sola lettura.

Protetto dalla chiave MONITOR_API_KEY (header X-Api-Key): non modifica nessun dato dell'allievo.
GET /api/monitoraggio-docente               tutti gli allievi, in sintesi
GET /api/monitoraggio-docente?allievo=<id>  un allievo, con le fasi e le ultime risposte
"""
from datetime import datetime, timezone
import hmac
import os

import time

from flask import Blueprint, abort, current_app, g, jsonify, request

import accesso
import models
from models import Impostazione, Spazio, Utente, db
from spazi import nello_spazio

bp = Blueprint('monitoraggio', __name__)
accesso.LIBERI.add('monitoraggio.elenco')   # niente sessione: vale solo la chiave
PAUSA = 600      # oltre 10 minuti senza richieste il tempo si ferma
OGNI = 20        # una scrittura al massimo ogni 20 secondi


def _segno(uid):
    """(ultimo contatto, secondi di lavoro) dell'utente nello spazio corrente."""
    try:
        ultimo, secondi = (Impostazione.leggi(f'monitor_{uid}') or '0|0').split('|')[:2]
        return int(ultimo), int(secondi)
    except ValueError:
        return 0, 0


@bp.after_app_request
def segna(risposta):
    """Ultimo contatto e tempo degli allievi. Un errore qui non deve mai fermare la lezione."""
    u, sp = g.get('utente'), g.get('spazio')
    if u is None or u.gestore or sp is None or sp.tipo != 'formazione' or risposta.status_code >= 400 or request.endpoint == 'static':
        return risposta
    try:
        uid, ora = u.id, int(time.time())
        ultimo, secondi = _segno(uid)
        passati = ora - ultimo
        if passati >= OGNI:
            Impostazione.scrivi(f'monitor_{uid}', f'{ora}|{secondi + (passati if passati <= PAUSA else 0)}')
            db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Monitoraggio: attività non registrata')
    return risposta


def _chiave_valida():
    attesa = os.environ.get('MONITOR_API_KEY', '').strip()
    return len(attesa) >= 24 and hmac.compare_digest(request.headers.get('X-Api-Key', '').encode(), attesa.encode())


def _iso(d):
    return d.isoformat(timespec='seconds') if d else None


def _allievo(u, sp, dettaglio):
    from corso import PASSI, LEZIONI, _int, attivo, stato
    with nello_spazio(sp.id):
        segno, secondi = _segno(u.id)
        contatto = segno or _int('tutor_ultimo_contatto')
        visto = datetime.fromtimestamp(contatto, timezone.utc).replace(tzinfo=None) if contatto else None
        ultima = max([d for d in (visto, u.ultimo_accesso) if d], default=None)
        percorsi, azioni = [], []
        if attivo():
            st = stato()
            pos = min(st['indice'], len(PASSI) - 1)
            p = {'codice': 'corso-hotel', 'titolo': 'Percorso guidato in albergo', 'posizione': pos, 'totale': len(PASSI),
                 'fatti': min(st['massimo'], len(PASSI)), 'passo': PASSI[pos][1]['titolo'], 'aggiornato': _iso(visto)}
            if dettaglio:
                p['fasi'] = [{'titolo': x['titolo'], 'gruppo': LEZIONI[lez]['titolo'], 'stato': 'auto' if i < st['massimo'] else ''}
                             for i, (lez, x) in enumerate(PASSI)]
                Risposta = getattr(models, 'TutorRisposta', None)     # presente solo nelle versioni con il registro delle risposte
                azioni = [{'quando': _iso(r.il), 'testo': f"{'Risposta corretta' if r.riuscita else 'Risposta da rivedere'} al passo "
                           f'{r.passo + 1}: {r.risposta}'} for r in Risposta.query.order_by(Risposta.il.desc()).limit(60)] if Risposta else []
            percorsi.append(p)
        a = {'chiave': str(u.id), 'nome': u.nome, 'username': u.username, 'email': sp.email or '', 'classe': sp.nome,
             'attivo': bool(u.attivo and not sp.scaduto()), 'ultima_attivita': _iso(ultima), 'secondi': max(secondi, _int('tutor_secondi')),
             'sessioni': None, 'percorsi': percorsi, 'apri': '/docente'}
    if dettaglio:
        a['azioni'] = azioni
    return a


@bp.route('/api/monitoraggio-docente')
def elenco():
    if not _chiave_valida():
        abort(403)
    uno = request.args.get('allievo')
    q = Utente.query.join(Spazio, Spazio.id == Utente.spazio_id).filter(Spazio.tipo == 'formazione', Utente.gestore.is_(False))
    if uno:
        q = q.filter(Utente.id == (int(uno) if uno.isdigit() else 0))
    righe = [(u, Spazio.query.filter_by(id=u.spazio_id).one()) for u in q.order_by(Utente.nome).all()]
    if uno and not righe:
        abort(404)
    r = jsonify(formato='monitoraggio-1', programma='hospitality', allievi=[_allievo(u, sp, bool(uno)) for u, sp in righe])
    r.headers['Cache-Control'] = 'no-store'
    return r
