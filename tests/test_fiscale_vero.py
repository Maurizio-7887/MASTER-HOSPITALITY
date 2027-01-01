import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

import alloggiati_web as aw
import fatture as ft
import hotel as h
import ospite_online as oo
from conftest import accedi
from models import (Alloggiato, DatiFattura, FatturaHotel, IncassoOnline, PianoTariffario, Prenotazione, SchedinaInviata, Spazio,
                    TabellaAlloggiati, db)
from test_mercato import posta
from test_ospite_online import _preventivo, csrf, hotel, invia, scelta  # noqa: F401

PRIVATO = dict(tipo='privato', nazione='IT', nome='Mario', cognome='Rossi', codice_fiscale='RSSMRA85T10A562S', indirizzo='Via Roma 1', cap='50100', comune='Firenze', provincia='FI')
HOTEL = dict(denominazione='Hotel Prova & C.', partita_iva='00743110157', indirizzo='Via Nuova 2', cap='50100', comune='Firenze', provincia='fi', sezionale='h', primo_numero='5')


@pytest.fixture
def partita(hotel):  # noqa: F811
    p = _preventivo('confermata')
    p.stato, p.partenza = 'in_casa', p.partenza
    h.aggiungi_addebito(p, 'Parcheggio <coperto>', 12.35, 3, 'servizi', 22)
    h.aggiungi_addebito(p, 'Sconto', -5, 1, 'extra', 10)
    for i, t in enumerate(('17', '19')):
        p.alloggiati.append(Alloggiato(tipo=t, cognome='Rossi', nome=f'N{i}', sesso='M', data_nascita=date(1980, 1, 1)))
    p.stato = 'partita'
    h.registra_pagamento(p, h.conto(p)['saldo'], 'carta')
    ft.salva_dati(HOTEL)
    db.session.commit()
    return p


def test_controlli_codici():
    assert ft.piva_ok('00743110157') and not ft.piva_ok('00743110158') and not ft.piva_ok('0' * 11)
    assert ft.cf_ok('RSSMRA85T10A562S') and not ft.cf_ok('RSSMRA85T10A562X')
    for err in (dict(codice_fiscale='X'), dict(cap='1'), dict(cognome=''), dict(nazione='ITA'), dict(tipo='azienda', denominazione='A', partita_iva='1')):
        with pytest.raises(h.Errore):
            ft.leggi_cliente({**PRIVATO, **err})
    e = ft.leggi_cliente({**PRIVATO, 'nazione': 'DE', 'codice_fiscale': '', 'partita_iva': 'DE123456789', 'cap': '10115', 'provincia': ''})
    assert (e['sdi'], e['cap'], e['partita_iva'], e['provincia']) == ('XXXXXXX', '00000', '123456789', '')


def test_fattura_quadra_al_centesimo(partita):
    f = ft.emetti(partita, ft.leggi_cliente(PRIVATO))
    x = ET.fromstring(f.xml)
    assert x.tag == f'{{{ft.NS}}}FatturaElettronica' and x.get('versione') == 'FPR12'
    righe, riep = x.findall('.//DettaglioLinee'), x.findall('.//DatiRiepilogo')
    for r in riep:
        ali, nat = r.findtext('AliquotaIVA'), r.findtext('Natura')
        netti = sum(Decimal(g.findtext('PrezzoTotale')) for g in righe if g.findtext('AliquotaIVA') == ali and g.findtext('Natura') == nat)
        imp, iva = Decimal(r.findtext('ImponibileImporto')), Decimal(r.findtext('Imposta'))
        assert netti == imp and abs(imp * Decimal(ali) / 100 - iva) <= Decimal('0.01')
    for g in righe:
        assert abs(Decimal(g.findtext('PrezzoUnitario')) * Decimal(g.findtext('Quantita')) - Decimal(g.findtext('PrezzoTotale'))) < Decimal('0.01')
    tot = Decimal(x.findtext('.//ImportoTotaleDocumento'))
    assert tot == sum(Decimal(r.findtext('ImponibileImporto')) + Decimal(r.findtext('Imposta')) for r in riep) == Decimal(str(h.conto(partita)['totale'])).quantize(Decimal('.01'))
    n1 = next(r for r in riep if r.findtext('Natura') == 'N1')
    assert 'D.Lgs. 10/2026' in n1.findtext('RiferimentoNormativo') and n1.findtext('Imposta') == '0.00'
    assert [e.tag for e in x.find('.//DatiGeneraliDocumento')] == ['TipoDocumento', 'Divisa', 'Data', 'Numero', 'ImportoTotaleDocumento', 'Causale']
    assert [e.tag for e in x.find('.//CedentePrestatore/DatiAnagrafici')] == ['IdFiscaleIVA', 'Anagrafica', 'RegimeFiscale']
    assert [e.tag for e in righe[0]] == ['NumeroLinea', 'Descrizione', 'Quantita', 'PrezzoUnitario', 'PrezzoTotale', 'AliquotaIVA']
    assert x.findtext('.//Numero') == '5/H' and x.findtext('.//ModalitaPagamento') == 'MP08' and x.findtext('.//CessionarioCommittente//CodiceFiscale') == 'RSSMRA85T10A562S'
    assert ft.nome_file(f) == 'IT00743110157_H0001.xml'


def test_ciclo_scarto_storno_e_conto_fermo(partita, hotel):  # noqa: F811
    a = accedi(hotel.test_client())
    u = f'/fatture/prenotazione/{partita.id}'
    posta(a, u, **PRIVATO)
    assert not FatturaHotel.query.count()                                       # senza conferma no
    posta(a, u, conferma='1', bollo='1', **PRIVATO)
    f = FatturaHotel.query.one()
    assert '<ImportoBollo>2.00' in f.xml and a.get(f'/fatture/{f.id}?formato=xml').mimetype == 'application/xml'
    with pytest.raises(h.Errore):
        h.aggiungi_addebito(partita, 'Bar', 5)
    db.session.rollback()
    h.registra_pagamento(partita, 1, 'bonifico')                                # incassare dopo si può
    db.session.rollback()
    posta(a, f'/fatture/{f.id}', azione='accettata')
    assert FatturaHotel.query.one().stato == 'emessa'                           # passaggi in ordine
    posta(a, f'/fatture/{f.id}', azione='inviata')
    posta(a, f'/fatture/{f.id}', azione='scartata')
    posta(a, u, conferma='1', **{**PRIVATO, 'comune': 'Prato'})
    f = FatturaHotel.query.one()
    assert (f.numero, f.progressivo, f.stato) == (5, 2, 'emessa') and 'Prato' in f.xml   # stesso numero, file nuovo
    for s in ('inviata', 'accettata', 'storna', 'storna'):
        posta(a, f'/fatture/{f.id}', azione=s)
    n = FatturaHotel.query.filter_by(tipo='TD04').one()
    x = ET.fromstring(n.xml)
    assert x.findtext('.//IdDocumento') == '5/H' and n.numero == 6 and x.findtext('.//TipoDocumento') == 'TD04' and n.totale == f.totale
    assert [e.tag for e in x.find('.//DatiGenerali')] == ['DatiGeneraliDocumento', 'DatiFattureCollegate']
    db.session.expire_all()
    h.aggiungi_addebito(partita, 'Bar', 5)                                      # conto di nuovo libero
    db.session.commit()
    posta(a, u, conferma='1', **PRIVATO)
    assert sorted(q.numero for q in FatturaHotel.query.all()) == [5, 6, 7]


def test_corso_senza_fatture_e_con_questura_finta(partita, hotel, monkeypatch):  # noqa: F811
    db.session.get(Spazio, 1).tipo = 'formazione'
    db.session.commit()
    a = accedi(hotel.test_client())
    monkeypatch.setattr('requests.post', lambda *a, **k: pytest.fail('nessun collegamento dal corso'))
    assert 'PORTALE DI PROVA' in a.get('/questura').get_data(as_text=True)
    posta(a, '/questura', azione='tabelle', data=date.today().isoformat(), utente='LAB001', password='prova-lab', wskey='CHIAVE-LAB')
    assert TabellaAlloggiati.query.count() == 1
    for u in ('/fatture', f'/fatture/prenotazione/{partita.id}'):
        assert a.get(u).status_code == 404
    with pytest.raises(h.Errore):
        aw._chiama('Send', [])
    assert '/fatture' not in a.get('/oggi').get_data(as_text=True)
    db.session.get(Spazio, 1).tipo = 'azienda'
    db.session.commit()
    assert 'PORTALE DI PROVA' not in a.get('/questura').get_data(as_text=True)


# ---------------- caparra ----------------

def _in_opzione(c, tok, **kw):
    PianoTariffario.query.first().caparra_pct = 30
    db.session.commit()
    s, tot = scelta(caparra=True)
    assert invia(c, tok, s, tot, **kw).status_code == 302
    return Prenotazione.query.filter_by(rif_canale='SITO').one()


def test_caparra_online_vera_apre_solo_il_link(hotel):  # noqa: F811
    a = accedi(hotel.test_client())
    posta(a, '/ospite-online/impostazioni', url_incasso='http://x', attivo='1', email='a@b.it', url_privacy='https://x')
    assert not IncassoOnline.query.count()
    posta(a, '/ospite-online/impostazioni', url_incasso='https://pay.example/abc', attivo='1', email='a@b.it', url_privacy='https://x')
    c, tok = hotel.test_client(), oo.sito().token
    p = _in_opzione(c, tok)
    assert 'https://pay.example/abc' in c.get(f'/prenota/{tok}/fatto').get_data(as_text=True)
    c.post(f'/prenota/{tok}/fatto', data={'_csrf': csrf(c), 'paga': '1'})
    p = db.session.get(Prenotazione, p.id)
    assert p.stato == 'opzione' and not p.pagamenti                            # nessuno si conferma da solo


def test_caparra_simulata_nel_corso(hotel):  # noqa: F811
    db.session.add(IncassoOnline(url='https://pay.example/abc'))
    db.session.get(Spazio, 1).tipo = 'formazione'
    db.session.commit()
    c, tok = accedi(hotel.test_client()), oo.sito().token
    p = _in_opzione(c, tok)
    assert 'pay.example' not in c.get(f'/prenota/{tok}/fatto').get_data(as_text=True)
    for _ in range(2):
        c.post(f'/prenota/{tok}/fatto', data={'_csrf': csrf(c), 'paga': '1'})
    p = db.session.get(Prenotazione, p.id)
    assert p.stato == 'confermata' and [x.importo for x in p.pagamenti] == [p.caparra]


# ---------------- Questura ----------------

def _esito(ok=True, des=''):
    return f'<esito>{str(ok).lower()}</esito><ErroreCod/><ErroreDes>{des}</ErroreDes><ErroreDettaglio/>'


class Portale:
    """Risponde come negli esempi del manuale ufficiale."""
    def __init__(self, test=None, send=None, cade=''):
        self.test, self.send, self.cade, self.chiamate = test, send, cade, []

    def __call__(self, url, data=None, headers=None, **k):
        import requests
        assert url == aw.URL and k['allow_redirects'] is False
        corpo = ET.fromstring(data)[0][0]
        m = corpo.tag.split('}')[1]
        righe = [x.text for x in corpo.iter(f'{{{aw.NS}}}string')]
        self.chiamate.append((m, [x.tag.split('}')[1] for x in corpo], righe))
        assert headers['SOAPAction'] == f'"AlloggiatiService/{m}"'
        if m == self.cade:
            raise requests.ReadTimeout()
        if m == 'GenerateToken':
            t = f'<GenerateTokenResult><issued>2022-01-01T00:00:00</issued><expires>2022-01-01T00:00:00</expires><token>TK</token></GenerateTokenResult><result>{_esito()}</result>'
        elif m == 'Tabella':
            t = f'<TabellaResult>{_esito()}</TabellaResult><CSV>' + ('Codice;Descrizione;Provincia;DataFineVal\n409048017;FIRENZE;FI;\n100000100;ITALIA;ES;\n408040001;SAMO;RC;\n1;x;y;' if corpo[2].text == 'Luoghi'
                 else 'Codice;Descrizione\nIDENT;CARTA DI IDENTITA') + '</CSV>'
        else:
            es = (self.test if m == 'Test' else self.send) or [True] * len(righe)
            t = f'<{m}Result>{_esito()}</{m}Result><result><SchedineValide>{sum(es)}</SchedineValide><Dettaglio>' + ''.join(
                f'<EsitoOperazioneServizio>{_esito(e, "" if e else "CAMPO_ERRATO")}</EsitoOperazioneServizio>' for e in es) + '</Dettaglio></result>'
        return SimpleNamespace(status_code=200, content=f'<soap:Envelope xmlns:soap="{aw.SOAP}"><soap:Body><{m}Response xmlns="AlloggiatiService">{t}</{m}Response></soap:Body></soap:Envelope>'.encode())


CRED = dict(utente='U', password='segretissima', wskey='chiave-segreta')


@pytest.fixture
def arrivo(hotel):  # noqa: F811
    for p in Prenotazione.query.filter(Prenotazione.checkin_il >= datetime.combine(date.today(), datetime.min.time())).all():
        p.checkin_il = datetime(2020, 1, 1)
    p = _preventivo('confermata')
    p.stato, p.checkin_il = 'in_casa', datetime.now()
    for t in ('17', '19'):
        p.alloggiati.append(Alloggiato(tipo=t, cognome='Verdi', nome='Ugo', sesso='M', data_nascita=date(1980, 1, 1), luogo_nascita='Firenze', stato_nascita='Italia',
                                       cittadinanza='italia', **(dict(tipo_documento="Carta d'identità", numero_documento='AB1', luogo_rilascio='Firenze') if t == '17' else {})))
    db.session.commit()
    return p


def test_questura_percorso_completo(hotel, arrivo, monkeypatch):  # noqa: F811
    portale = Portale()
    monkeypatch.setattr('requests.post', portale)
    a, oggi = accedi(hotel.test_client()), date.today().isoformat()
    assert 'correggi' in a.get('/questura').get_data(as_text=True)
    posta(a, '/questura', azione='invia', conferma='1', data=oggi, **CRED)
    assert not portale.chiamate                                                 # coi nomi al posto dei codici non si parte
    posta(a, '/questura', azione='tabelle', data=oggi, **CRED)
    posta(a, '/questura', azione='converti', data=oggi)
    x = Alloggiato.query.filter_by(prenotazione_id=arrivo.id).first()
    assert (x.luogo_nascita, x.provincia_nascita, x.stato_nascita, x.cittadinanza, x.tipo_documento, x.luogo_rilascio) == (
        '409048017', 'FI', '100000100', '100000100', 'IDENT', '409048017')
    pag = posta(a, '/questura', azione='controlla', data=oggi, **CRED)
    assert '2 schedine corrette su 2' in pag and 'segretissima' not in pag and 'chiave-segreta' not in pag
    assert not SchedinaInviata.query.count() and 'Send' not in [m for m, *_ in portale.chiamate]
    posta(a, '/questura', azione='invia', data=oggi, **CRED)
    assert 'Send' not in [m for m, *_ in portale.chiamate]                      # serve la conferma
    posta(a, '/questura', azione='invia', conferma='1', data=oggi, **CRED)
    m, ordine, righe = portale.chiamate[-1]
    assert m == 'Send' and ordine == ['Utente', 'token', 'ElencoSchedine'] and [len(r) for r in righe] == [168, 168]
    assert {s.stato for s in SchedinaInviata.query.all()} == {'acquisita'}
    n = len(portale.chiamate)
    posta(a, '/questura', azione='invia', conferma='1', data=oggi, **CRED)
    assert len(portale.chiamate) == n                                           # mai due volte
    for t in db.metadata.tables.values():                                       # le credenziali non restano nel database
        assert 'segretissima' not in str(db.session.execute(t.select(), execution_options={'tutti_gli_spazi': True}).all())


def _pronto(p):
    for x in p.alloggiati:
        x.luogo_nascita, x.provincia_nascita, x.stato_nascita, x.cittadinanza = '409048017', 'FI', '100000100', '100000100'
    p.alloggiati[0].tipo_documento, p.alloggiati[0].luogo_rilascio = 'IDENT', '409048017'
    db.session.commit()


def test_questura_errore_blocca_tutto(arrivo, monkeypatch):
    _pronto(arrivo)
    portale = Portale(test=[True, False])
    monkeypatch.setattr('requests.post', portale)
    esiti, inviato = aw.trasmetti(date.today(), CRED, invio=True)
    assert not inviato and [ok for _, ok, _ in esiti] == [True, False] and 'Send' not in [m for m, *_ in portale.chiamate]


def test_questura_invio_interrotto_resta_incerto(arrivo, monkeypatch):
    _pronto(arrivo)
    monkeypatch.setattr('requests.post', Portale(cade='Send'))
    with pytest.raises(aw.Incerto):
        aw.trasmetti(date.today(), CRED, invio=True)
    db.session.rollback()
    assert [s.stato for s in SchedinaInviata.query.all()] == ['incerta'] * 2
    with pytest.raises(h.Errore):                                               # non si rimanda finché nessuno controlla
        aw.trasmetti(date.today(), CRED, invio=True)
    assert aw.risolvi_incerte(date.today(), False) == 2 and not SchedinaInviata.query.count()


def test_questura_presa_a_meta(arrivo, monkeypatch):
    _pronto(arrivo)
    monkeypatch.setattr('requests.post', Portale(send=[True, False]))
    aw.trasmetti(date.today(), CRED, invio=True)
    assert SchedinaInviata.query.count() == 1 and [p.id for p in aw.a_meta(date.today())] == [arrivo.id]
