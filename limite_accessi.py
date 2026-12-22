"""Limite dei tentativi di accesso condiviso tra i worker tramite database."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from flask import request, current_app
import hmac
from models import TentativoAccesso, db
FINESTRA = timedelta(minutes=10)
MASSIMO = 6

def _ora():
    return datetime.now(timezone.utc).replace(tzinfo=None)

def _chiave(username):
    segreto = str(current_app.secret_key).encode()
    return hmac.new(segreto, (username.casefold()[:120] + "|" + (request.remote_addr or "")).encode(), sha256).hexdigest()

def bloccato(username):
    return TentativoAccesso.query.filter(TentativoAccesso.chiave == _chiave(username),
                                        TentativoAccesso.il >= _ora()-FINESTRA).count() >= MASSIMO

def fallito(username):
    ora = _ora()
    TentativoAccesso.query.filter(TentativoAccesso.il < ora-FINESTRA).delete(synchronize_session=False)
    db.session.add(TentativoAccesso(chiave=_chiave(username), il=ora))
    db.session.commit()

def riuscito(username):
    TentativoAccesso.query.filter_by(chiave=_chiave(username)).delete(synchronize_session=False)
    db.session.commit()
