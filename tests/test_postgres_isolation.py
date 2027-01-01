"""Disposable PostgreSQL integration test; never connects to production."""
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("HOSPITALITY_TEST_POSTGRES") != "1",
    reason="Requires disposable PostgreSQL CI service",
)


def test_four_spaces_concurrently():
    from app import create_app
    from models import db, Spazio, TipoCamera
    from spazi import nello_spazio
    from hotel import blocca_spazio

    url = os.environ["HOSPITALITY_TEST_DATABASE_URL"]
    assert url.startswith("postgresql+psycopg2://") and url.endswith("/hospitality_ci")
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": url,
                      "ADMIN_USERNAME": "admin_ci", "ADMIN_PASSWORD": "ci-only-password"})
    with app.app_context():
        spaces = [Spazio(nome=f"Classe CI {i}", tipo="formazione") for i in range(4)]
        db.session.add_all(spaces)
        db.session.commit()
        ids = [s.id for s in spaces]
    barrier = Barrier(4, timeout=30)

    def worker(sid):
        with app.app_context(), nello_spazio(sid):
            barrier.wait()
            blocca_spazio()
            db.session.add(TipoCamera(codice="CI", nome=f"Camera {sid}",
                                      posti_base=1, posti_max=1, prezzo_base=100))
            db.session.commit()
            rows = TipoCamera.query.filter_by(codice="CI").all()
            assert len(rows) == 1
            assert rows[0].spazio_id == sid
            return rows[0].nome

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert set(pool.map(worker, ids)) == {f"Camera {sid}" for sid in ids}
    with app.app_context():
        for sid in ids:
            with nello_spazio(sid):
                assert TipoCamera.query.filter_by(codice="CI").count() == 1
                db.session.remove()


def test_storno_concorrente_postgres():
    """Un solo storno anche con due richieste concorrenti sul DB CI usa-e-getta."""
    from datetime import date, timedelta
    from app import create_app
    from models import db, Spazio, TipoCamera, Camera, PianoTariffario, Canale, Ospite, Prenotazione, StornoAddebitoLab
    from spazi import nello_spazio
    import hotel as h
    url = os.environ["HOSPITALITY_TEST_DATABASE_URL"]
    assert url.startswith("postgresql+psycopg2://") and url.endswith("/hospitality_ci")
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": url,
                      "ADMIN_USERNAME": "admin_ci", "ADMIN_PASSWORD": "ci-only-password"})
    with app.app_context():
        spazio = Spazio(nome="Storno CI", tipo="formazione")
        db.session.add(spazio)
        db.session.commit()
        sid = spazio.id
        with nello_spazio(sid):
            t=TipoCamera(codice="STD",nome="Doppia",posti_base=2,posti_max=2,prezzo_base=100)
            piano=PianoTariffario(codice="RO",nome="Solo camera")
            canale=Canale(nome="Diretto CI",tipo="diretto")
            ospite=Ospite(cognome="Ospite CI")
            db.session.add_all([t,piano,canale,ospite])
            db.session.flush()
            db.session.add(Camera(numero="101",tipo_id=t.id))
            db.session.flush()
            p=h.crea_prenotazione(ospite,t.id,piano.id,canale.id,date.today(),date.today()+timedelta(days=1))
            a=h.aggiungi_addebito(p,"Cena",40)
            db.session.commit()
            pid, aid = p.id, a.id
    barrier=Barrier(2,timeout=30)
    def worker(_):
        with app.app_context(), nello_spazio(sid):
            p=Prenotazione.query.filter_by(id=pid).one()
            barrier.wait()
            try:
                h.storna_addebito(p,aid,"Doppia registrazione")
                db.session.commit()
                return True
            except h.Errore:
                db.session.rollback()
                return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(worker,range(2))) == [False,True]
    with app.app_context(), nello_spazio(sid):
        assert StornoAddebitoLab.query.filter_by(originale_id=aid).count()==1
        p=Prenotazione.query.filter_by(id=pid).one()
        assert len(p.addebiti)==2 and sum(a.totale for a in p.addebiti)==0


def test_academy_chiusura_concorrente_postgres():
    """Una fotografia e un solo giorno avanzato da due richieste concorrenti."""
    from datetime import date, timedelta
    from app import create_app
    from models import db, ChiusuraGiornataLab
    from academy import oggi_lavoro, INIZIO
    from spazi import nello_spazio
    from piattaforma import crea_spazio
    from conftest import accedi
    from models import Prenotazione
    import hotel as h
    url = os.environ["HOSPITALITY_TEST_DATABASE_URL"]
    assert url.startswith("postgresql+psycopg2://") and url.endswith("/hospitality_ci")
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": url,
                      "ADMIN_USERNAME": "admin_ci", "ADMIN_PASSWORD": "ci-only-password", "SECRET_KEY": "ci-only-secret"})
    with app.app_context():
        sp = crea_spazio('Academy CI', 'formazione', dati='academy_tenuta',
                         admin=('Allievo CI', 'academy-ci', 'ci-only-password'))
        sid = sp.id
        with nello_spazio(sid):
            p = Prenotazione.query.filter_by(rif_canale='ACADEMY-ROSSI').one()
            h.check_in(p)
            db.session.commit()
    barrier = Barrier(2, timeout=30)
    def worker(_):
        c = accedi(app.test_client(), 'academy-ci', 'ci-only-password')
        c.get('/oggi')
        with c.session_transaction() as s:
            token = s['_csrf']
        barrier.wait()
        return c.post('/oggi/chiusura', data={'_csrf': token, 'conferma': '1', 'giorno': str(INIZIO)}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(worker, range(2))) == [302, 302]
    with app.app_context(), nello_spazio(sid):
        assert oggi_lavoro() == INIZIO + timedelta(days=1)
        assert ChiusuraGiornataLab.query.count() == 1
