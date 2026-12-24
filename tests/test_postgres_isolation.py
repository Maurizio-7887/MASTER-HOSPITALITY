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
