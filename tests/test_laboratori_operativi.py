"""Authenticated HTTP smoke tests for the advanced hospitality laboratories."""
import pytest
from test_hotel import hotel_base
from test_h1_integrazione import allievo

PAGES = [
    ("", "H1"), ("/cassa", "H2"), ("/conti", "H3"),
    ("/gruppi", "H4"), ("/agenzie", "H5"), ("/manutenzione", "H6"),
    ("/pos", "H7"), ("/ospiti", "H8"), ("/statistiche", "H9"),
]


@pytest.mark.parametrize("suffix,block", PAGES)
def test_render_laboratorio(allievo, suffix, block):
    path = "/laboratorio-avanzato" + suffix
    response = allievo.get(path)
    assert response.status_code == 200, block
    assert response.mimetype == "text/html"
    assert len(response.data) > 500


@pytest.mark.parametrize("suffix,block", PAGES)
def test_post_senza_csrf(allievo, suffix, block):
    response = allievo.post("/laboratorio-avanzato" + suffix, data={"azione": "verifica"})
    assert response.status_code == 403, block
