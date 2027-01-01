import io
from datetime import date, timedelta

import pytest

import calendari as cal
import concorrenti as co
import hotel as h
import ospite_online as oo
from conftest import accedi
from models import (Addebito, CalendarioPortale, Canale, Concorrente, PrezzoConcorrente, Prenotazione, ServizioExtra, ServizioRichiesto, Spazio,
                    TipoCamera, Utente, db)
from test_ospite_online import csrf, hotel, invia, scelta  # noqa: F401


def posta(c, url, **d):
    return c.post(url, data={'_csrf': csrf(c), **d}, follow_redirects=True).get_data(as_text=True)


def test_confronto_concorrenti(demo):
    t = TipoCamera.query.order_by(TipoCamera.ordine, TipoCamera.id).first()
    g = date.today() + timedelta(days=5)
    db.session.query(type(t)).filter_by(id=t.id).update({'prezzo_base': 100})
    nostro = h.prezzo_camera(t, g)
    assert co.importa(f'data;concorrente;prezzo\n{g:%d/%m/%Y};Alfa;{nostro - 10:.2f}\n{g};Beta;{nostro:.2f}\n{g};Gamma;{nostro + 50:.2f}') == 3
    r = co.tabella(g, 1, t.id)['righe'][0]
    assert r['mediana'] == pytest.approx(nostro) and r['indice'] == 100 and r['posizione'] == 2 and r['su'] == 4
    a = accedi(demo.test_client())
    alfa = Concorrente.query.filter_by(nome='Alfa').one()
    posta(a, '/concorrenti', azione='prezzi', da=g, **{f'p_{alfa.id}_{g}': '1.234,50', f'v_{alfa.id}_{g}': '90'})
    assert PrezzoConcorrente.query.filter_by(concorrente_id=alfa.id).one().prezzo == 1234.5
    posta(a, '/concorrenti', azione='prezzi', da=g, **{f'p_{alfa.id}_{g}': '', f'v_{alfa.id}_{g}': '90'})
    assert not PrezzoConcorrente.query.filter_by(concorrente_id=alfa.id).count()
    assert 'Conc.' in a.get(f'/revenue?da={g}').get_data(as_text=True)
    assert 'Riga 2' in posta(a, '/concorrenti', azione='importa', testo=f'{g};Delta;100\n{g};Delta;abc')
    assert not Concorrente.query.filter_by(nome='Delta').count()          # tutto o niente
    posta(a, '/concorrenti', azione='elimina', id=Concorrente.query.filter_by(nome='Beta').one().id)
    assert Concorrente.query.count() == 2


def test_esempio_solo_nel_corso(demo):
    a = accedi(demo.test_client())
    db.session.get(Spazio, 1).tipo = 'azienda'
    db.session.commit()
    assert 'solo nel corso' in posta(a, '/concorrenti', azione='esempio')
    db.session.get(Spazio, 1).tipo = 'formazione'
    db.session.commit()
    posta(a, '/concorrenti', azione='esempio')
    assert Concorrente.query.count() == 3 and PrezzoConcorrente.query.count() == 84


def test_servizio_dal_sito_al_conto_una_volta(hotel):  # noqa: F811
    a = accedi(hotel.test_client())
    posta(a, '/servizi-extra', azione='salva', nome='Parcheggio', nome_en='Parking', prezzo='12,50', costo='2', iva_pct='22', unita='notte', reparto='servizi', attivo='1')
    s = ServizioExtra.query.one()
    c, tok = hotel.test_client(), oo.sito().token
    sc, tot = scelta()
    assert 'Parking' in c.get(f'/prenota/{tok}/dati', query_string={**sc, 'lang': 'de'}).get_data(as_text=True)
    assert invia(c, tok, sc, tot, servizi=[str(s.id), '999', 'x']).status_code == 302
    r = ServizioRichiesto.query.one()
    p = Prenotazione.query.filter_by(rif_canale='SITO').one()
    assert (r.quantita, r.prezzo) == (3, 12.5) and p.importo == tot and not p.addebiti
    s.prezzo = 99                                                        # il prezzo promesso non cambia
    db.session.commit()
    for _ in range(2):
        posta(a, f'/ospite-online/prenotazione/{p.id}', azione=f'servizio-{r.id}')
    x = Addebito.query.filter_by(prenotazione_id=p.id).one()
    assert x.totale == 37.5 and x.iva_pct == 22 and h.conto(db.session.get(Prenotazione, p.id))['servizi'] == pytest.approx(tot + 37.5)


def ics(*ev):
    return 'BEGIN:VCALENDAR\r\n' + ''.join(
        f'BEGIN:VEVENT\r\nUID:{u}\r\nDTSTART;VALUE=DATE:{a:%Y%m%d}\r\nDTEND;VALUE=DATE:{b:%Y%m%d}\r\nSUMMARY:{t}\r\nEND:VEVENT\r\n' for u, a, b, t in ev) + 'END:VCALENDAR'


@pytest.fixture
def calendario(hotel):  # noqa: F811
    """Tipologia con una sola camera, come un appartamento."""
    from models import Camera
    t = TipoCamera(codice='APT', nome='Appartamento', prezzo_base=100, posti_max=4)
    db.session.add(t)
    db.session.flush()
    db.session.add(Camera(numero='A1', tipo_id=t.id))
    x = cal.crea(Canale.query.filter_by(tipo='ota').first(), t)
    db.session.commit()
    return x


def test_ical_importa_una_volta_e_segnala(calendario):
    g = date.today() + timedelta(days=30)
    a, b = (g, g + timedelta(days=3)), (g + timedelta(days=10), g + timedelta(days=12))
    testo = ics(('1', *a, 'Reserved'), ('2', *b, 'CLOSED - Not available'))
    assert cal.importa(calendario, testo)['nuove'] == 2
    n = cal.importa(calendario, testo)
    assert n['nuove'] == 0 and n['presenti'] == 2
    # Il nostro «non disponibile» che torna indietro con un altro codice non crea una seconda prenotazione.
    assert cal.importa(calendario, testo.replace('END:VCALENDAR', ics(('eco', *a, 'Not available')).split('\r\n', 1)[1]))['nostre'] == 1
    assert cal.importa(calendario, ics(('1', *a, 'Reserved'), ('2', *b, 'x'), ('3', *a, 'Reserved')))['overbooking'] == 1
    n = cal.importa(calendario, ics(('1', a[0], a[1] + timedelta(days=1), 'Reserved'), ('3', *a, 'Reserved')))
    assert n['spostate'] == 1 and n['sparite'] == 1
    q = Prenotazione.query.filter(Prenotazione.rif_canale.like('ICAL-%'))
    assert q.count() == 3 and all(p.stato == 'confermata' for p in q)     # niente cancellazioni automatiche
    with pytest.raises(h.Errore):
        cal.importa(calendario, '<html>')


def test_ical_pubblico_senza_nomi(hotel, calendario):  # noqa: F811
    g = date.today() + timedelta(days=30)
    cal.importa(calendario, ics(('1', g, g + timedelta(days=3), 'Reserved')))
    db.session.commit()
    c = hotel.test_client()
    r = c.get(f'/calendario/{calendario.token}.ics')
    testo = r.get_data(as_text=True)
    assert r.mimetype == 'text/calendar' and f'DTSTART;VALUE=DATE:{g:%Y%m%d}' in testo and f'DTEND;VALUE=DATE:{g + timedelta(days=3):%Y%m%d}' in testo
    assert 'Ospite' not in testo and testo.count('BEGIN:VEVENT') == 1
    assert c.get('/calendario/falso.ics').status_code == 404
    assert [(e['dal'], e['al']) for e in cal.leggi(testo)] == [(g, g + timedelta(days=3))]


@pytest.mark.parametrize('url,ok', [
    ('https://www.airbnb.it/calendar/ical/1.ics?s=x', True), ('https://www.airbnb.co.uk/calendar/ical/1.ics', True), ('https://ical.booking.com/v1/export?t=1', True),
    ('http://www.airbnb.it/a.ics', False), ('https://airbnb.it.male.com/a', False), ('https://airbnb.male.com/a', False), ('https://booking.com.male.it/a', False),
    ('https://127.0.0.1/a', False), ('https://x@booking.com/a', False), ('https://booking.com:8443/a', False), ('https://finto-booking.com/a', False), ('', False)])
def test_solo_portali_conosciuti(url, ok):
    if ok:
        assert cal.controlla_url(url) == url
    else:
        with pytest.raises(h.Errore):
            cal.controlla_url(url)


def test_corso_non_si_collega(hotel, calendario, monkeypatch):  # noqa: F811
    monkeypatch.setattr('requests.get', lambda *a, **k: pytest.fail('nessuna chiamata nel corso'))
    db.session.get(Spazio, 1).tipo = 'formazione'
    calendario.url = 'https://ical.booking.com/v1/export?t=1'
    db.session.commit()
    a = accedi(hotel.test_client())
    assert 'non ci si collega' in posta(a, '/calendari', azione='leggi', id=calendario.id)
    g = date.today() + timedelta(days=9)
    r = a.post('/calendari', data={'_csrf': csrf(a), 'azione': 'file', 'id': calendario.id, 'file': (io.BytesIO(ics(('9', g, g + timedelta(days=1), 'Reserved')).encode()), 'a.ics')})
    assert r.status_code == 302 and Prenotazione.query.filter(Prenotazione.rif_canale.like('ICAL-%')).count() == 1


def test_lettura_dal_portale_senza_reindirizzamenti(calendario, monkeypatch):
    class R:
        status_code = 302
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def iter_content(self, n): return [b'x']
    visto = {}
    monkeypatch.setattr('requests.get', lambda u, **k: visto.update(k) or R())
    calendario.url = 'https://ical.booking.com/v1/export?t=1'
    with pytest.raises(h.Errore):
        cal.scarica(calendario)
    assert visto['allow_redirects'] is False


def test_reception_fuori_e_pagine(hotel):  # noqa: F811
    a = accedi(hotel.test_client())
    for u in ('/concorrenti', '/servizi-extra', '/calendari'):
        assert a.get(u).status_code == 200
        assert a.post(u, data={}).status_code == 400
    m = hotel.test_client().get('/manifest.webmanifest')
    assert m.status_code == 200 and m.json['display'] == 'standalone'
    for i in m.json['icons']:
        assert hotel.test_client().get(i['src']).status_code == 200
    Utente.query.first().ruolo = 'reception'
    db.session.commit()
    assert a.get('/concorrenti').status_code == 403
