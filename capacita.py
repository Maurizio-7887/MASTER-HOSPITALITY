"""Capacità disponibile per data: preserva il passato da cambiamenti odierni."""
from academy import oggi_lavoro
from datetime import date
from models import Camera, CapacitaStorica, NotteVenduta, db


def attuale():
    return Camera.query.filter_by(attiva=True).filter(Camera.stato != 'fuori_servizio').count()


def prima_modifica(oggi=None):
    """Senza storico registrato, conserva la capacità nota prima della prima variazione.
    Il passato preesistente è una stima dichiarata, non uno storico ricostruito.
    """
    oggi = oggi or oggi_lavoro()
    if not CapacitaStorica.query.first():
        prima = db.session.query(db.func.min(NotteVenduta.data)).scalar()
        db.session.add(CapacitaStorica(dal=min(prima or oggi, oggi), camere=attuale(), stimata=True))
        db.session.flush()


def dopo_modifica(oggi=None):
    oggi = oggi or oggi_lavoro()
    db.session.flush()
    valore = attuale()
    r = CapacitaStorica.query.filter_by(dal=oggi).first()
    if r is None:
        r = CapacitaStorica(dal=oggi, camere=valore, stimata=False)
        db.session.add(r)
    else:
        r.camere, r.stimata = valore, False


def registra_demo(dal, oggi):
    """Il seed conosce la capacità dell'hotel nel suo periodo storico."""
    db.session.flush()
    if not CapacitaStorica.query.first():
        db.session.add(CapacitaStorica(dal=dal, camere=attuale(), stimata=False))
        db.session.flush()
    dopo_modifica(oggi)


def calendario(da, a):
    from datetime import timedelta
    storico = CapacitaStorica.query.filter(CapacitaStorica.dal < a).order_by(CapacitaStorica.dal).all()
    cap = storico[0].camere if storico else attuale()
    mappa = {r.dal: r.camere for r in storico}
    for r in storico:
        if r.dal <= da:
            cap = r.camere
    out = {}
    d = da
    while d < a:
        cap = mappa.get(d, cap)
        out[d] = cap
        d += timedelta(days=1)
    return out


def stimata(da):
    r = CapacitaStorica.query.filter(CapacitaStorica.dal <= da).order_by(CapacitaStorica.dal.desc()).first()
    return r is None or r.stimata
