"""Registro didattico per il docente: presenza e tentativi. Non interviene su verifiche, conti o prenotazioni."""
from datetime import date, datetime, timedelta

from sqlalchemy.exc import IntegrityError

from models import AttivitaAcademy, TentativoAcademy, db

PAUSA = 300        # oltre cinque minuti fra due pagine non si conta come lavoro
INTERVALLO = 30    # secondi minimi fra due scritture


def presenza(utente):
    """Segna l'allievo presente. Un problema qui non deve mai fermare la pagina."""
    adesso = datetime.utcnow()
    try:
        r = AttivitaAcademy.query.filter_by(utente_id=utente.id).first()
        if not r:
            db.session.add(AttivitaAcademy(utente_id=utente.id, ultimo=adesso, secondi=0))
        else:
            passati = (adesso - r.ultimo).total_seconds()
            if passati < INTERVALLO:
                return
            r.ultimo = adesso
            r.secondi += int(passati) if passati <= PAUSA else 0
        db.session.commit()
    except IntegrityError:
        db.session.rollback()


def tentativo(uid, codice, riuscito, messaggio=''):
    db.session.add(TentativoAcademy(utente_id=uid, codice=(codice or '')[:3], riuscito=bool(riuscito), messaggio=(messaggio or '')[:600]))
    db.session.commit()


def ora_italiana(v):
    """Da UTC all'ora italiana, con l'ora legale europea."""
    if not v:
        return None
    def ultima_domenica(mese):
        g = date(v.year, mese, 31)
        return datetime.combine(g - timedelta(days=(g.weekday() + 1) % 7), datetime.min.time()) + timedelta(hours=1)
    return v + timedelta(hours=2 if ultima_domenica(3) <= v < ultima_domenica(10) else 1)
