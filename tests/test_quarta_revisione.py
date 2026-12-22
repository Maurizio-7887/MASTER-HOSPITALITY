"""Quarta revisione: ciclo documentale completo, hotel lasciato fermo per settimane, risposte aperte, ISTAT."""
from datetime import date, datetime, time, timedelta
import json

import pytest

import hotel as h
from models import (Alloggiato, DocumentoLab, Prenotazione, ResidenzaLab, RettificaDocumentoLab, db)
from test_hotel import OGGI, hotel_base, nuova, tok  # noqa: F401


def _partita(m):
    p = nuova(m, OGGI + timedelta(days=5))
    p.arrivo, p.partenza = OGGI - timedelta(days=1), OGGI
    for i, n in enumerate(p.notti_vendute):
        n.data = p.arrivo + timedelta(days=i)
    for i in range(p.persone):
        p.alloggiati.append(Alloggiato(tipo='17' if not i else '19', cognome='Prova', nome=f'N{i}', sesso='M', data_nascita=date(1980, 1, 1)))
    p.stato, p.checkin_il, p.checkout_il = 'partita', datetime.combine(p.arrivo, time(15)), datetime.combine(OGGI, time(10))
    db.session.commit()
    h.registra_pagamento(p, h.conto(p)['saldo'])
    db.session.commit()
    return p


def test_annullo_correzione_e_riemissione(hotel_base, client):
    from adempimenti_lab import documento_valido, documenti_di, imposta_annua
    p = _partita(hotel_base)
    url = f'/adempimenti/{p.id}/documento'
    t = tok(client, url)
    scrivi = lambda **d: client.post(url, data={'_csrf': t, **d})
    scheda = lambda **d: client.post(f'/prenotazioni/{p.id}', data={'_csrf': t, **d}, follow_redirects=True).data.decode()
    scrivi(conferma='on')
    primo = documento_valido(p.id)
    originale = primo.snapshot
    totale = json.loads(originale)['totale']
    assert primo.numero == 'LAB-' + p.codice
    assert 'conto congelato' in scheda(azione='addebito', prezzo='70', quantita='1', reparto='ristorante', descrizione='Cena').lower()
    scrivi(azione='rettifica', motivo='')                                  # senza motivo non si annulla
    assert documento_valido(p.id)
    scrivi(azione='rettifica', motivo='Manca la cena')
    scrivi(azione='rettifica', motivo='Doppio clic')                       # il secondo annullo non lascia traccia
    assert documento_valido(p.id) is None and RettificaDocumentoLab.query.count() == 1
    scheda(azione='addebito', prezzo='70', quantita='1', reparto='ristorante', descrizione='Cena')
    assert h.conto(p)['saldo'] == pytest.approx(70)
    scrivi(conferma='on')
    assert documento_valido(p.id) is None                                  # saldo aperto: niente riemissione
    scheda(azione='pagamento', importo='70', metodo='carta', token_pagamento='r' * 24)
    scrivi(conferma='on')
    nuovo = documento_valido(p.id)
    s = json.loads(nuovo.snapshot)
    assert nuovo.numero == f'LAB-{p.codice}-R1' and s['sostituisce'] == primo.numero
    assert s['totale'] == pytest.approx(totale + 70) and s['saldo'] == 0
    assert [x.numero for x, _ in documenti_di(p.id)] == [primo.numero, nuovo.numero]
    assert db.session.get(DocumentoLab, primo.id).snapshot == originale    # l'originale non cambia
    with pytest.raises(h.Errore):
        h.aggiungi_addebito(p, 'Dopo', 5)                                  # conto di nuovo congelato
    db.session.rollback()
    csv = client.get(f'/adempimenti?mese={OGGI:%Y-%m}&formato=documenti').data.decode('utf-8-sig').splitlines()
    assert len(csv) == 4 and 'annullato;Manca la cena' in csv[1] and ';valido;' in csv[2]
    assert csv[3].startswith('TOTALE DOCUMENTI VALIDI') and str(round(totale + 70, 2)).rstrip('0').rstrip('.') in csv[3]
    trimestre = imposta_annua(OGGI.year)[(OGGI.month - 1) // 3]
    assert trimestre['stimati'] == 0 and trimestre['importo'] == pytest.approx(s['tassa']['totale'])
    pagina = client.get(url + f'?doc={primo.id}').data.decode()
    assert 'Manca la cena' in pagina and 'Storia dei documenti' in pagina
    scrivi(azione='rettifica', motivo='Secondo errore')
    scrivi(conferma='on')
    assert documento_valido(p.id).numero.endswith('-R2')


@pytest.mark.parametrize('risposta,giusta', [
    ('MAE: errore medio assoluto sui giorni di validazione non usati per addestrare.', True),
    ('Errore medio assoluto sui dati di test.', True),
    ('Il MAE è la media degli errori assoluti nella validazione: non è una percentuale di prenotazioni.', True),
    ('Dice di quanto sbaglia in media il modello sui giorni di validazione', True),
    ('MAE: errore medio assoluto', False),
    ('errore sui giorni di validazione', False),
    ('Il MAE non è l\'errore medio sui giorni di test', False),
    ('Non so, errore medio assoluto di validazione', False),
    ('forse errore medio assoluto test', False), ('', False)])
def test_risposte_ml(risposta, giusta):
    from corso import d_ml
    ok, spiegazione = d_ml(risposta)
    assert ok is giusta and (ok or len(spiegazione) > 40)


@pytest.mark.parametrize('risposta,giusta', [
    ('Camere, prezzi e booking.', True), ('Disponibilità, tariffe e prenotazioni: se non sono allineate c\'è overbooking', True),
    ('camere e prezzi', False), ('Non lo so: camere prezzi prenotazioni', False), ('Non so.', False)])
def test_risposte_ota(risposta, giusta):
    from corso import d_ota
    assert d_ota(risposta)[0] is giusta


@pytest.mark.parametrize('giorni', [30, 60, 100])
def test_hotel_fermo_da_settimane_riprende(app, giorni):
    """Lo spazio nato `giorni` fa torna credibile, senza doppioni e senza toccare il lavoro dell'allievo."""
    from controllo import analisi
    from corso import carica_base_corso
    from models import Ospite, PianoTariffario, Canale
    import seed_demo
    import vita_hotel
    seed_demo.carica_demo(oggi=OGGI - timedelta(days=giorni))
    carica_base_corso()
    piano, canale = PianoTariffario.query.filter_by(codice='FLEX').one(), Canale.query.filter_by(tipo='diretto').first()
    d = OGGI - timedelta(days=giorni) + timedelta(days=170)                # oltre i dati iniziali: camera libera
    o = Ospite(cognome='Dell\'allievo', nome='Sua')
    db.session.add(o)
    mia = h.crea_prenotazione(o, h.camere_libere(None, d, d + timedelta(days=1))[0].tipo_id, piano.id, canale.id, d, d + timedelta(days=1), 1)
    db.session.flush()
    mia.arrivo, mia.partenza = OGGI - timedelta(days=3), OGGI - timedelta(days=2)
    mia.camera_id = None
    db.session.commit()
    prima = {p.id: (p.codice, p.arrivo, p.partenza, p.importo) for p in Prenotazione.query.all()}

    fatti = vita_hotel.riprendi()
    db.session.commit()
    assert fatti['allievo'] == 1 and mia.stato == 'confermata' and not mia.pagamenti
    dopo = {p.id: (p.codice, p.arrivo, p.partenza, p.importo) for p in Prenotazione.query.all()}
    assert all(dopo[k] == v for k, v in prima.items())
    arrivi, partenze = vita_hotel.in_sospeso(OGGI)
    assert arrivi == [mia] and not partenze

    occupate = {}                                                          # nessuna camera venduta due volte
    for p in Prenotazione.query.filter(Prenotazione.stato.in_(h.OCCUPANO), Prenotazione.camera_id.isnot(None)).all():
        for g in h.giorni(p.arrivo, p.partenza):
            assert occupate.setdefault((p.camera_id, g), p.id) == p.id
    for p in Prenotazione.query.filter_by(stato='partita').all():
        assert abs(h.conto(p)['saldo']) < 0.01 or h.conto(p)['saldo'] < 0
    primo = OGGI.replace(day=1)
    k = analisi((primo - timedelta(days=1)).replace(day=1), primo)['kpi']
    assert 0.35 < k['occupazione'] < 0.97 and k['revpar'] > 30
    n = Prenotazione.query.count()
    ancora = vita_hotel.riprendi()                                         # ripetere non aggiunge nulla
    assert ancora['nuovi'] == ancora['arrivi'] == ancora['partenze'] == 0 and Prenotazione.query.count() == n
    from ml_hotel import report
    assert report()['pronto']


def test_istat_campione_completabile_e_dichiarato(hotel_base, client):
    from adempimenti_lab import statistiche
    completa, storica = _partita(hotel_base), _partita(hotel_base)
    storica.alloggiati.pop()                                               # schedine incomplete
    for a in completa.alloggiati:
        db.session.add(ResidenzaLab(alloggiato_id=a.id, paese='Francia', regione=''))
    db.session.commit()
    da, a = OGGI - timedelta(days=2), OGGI + timedelta(days=1)
    assert statistiche(da, a)[1] == [storica]
    righe, mancanti = statistiche(da, a, solo_schedine=True)
    assert not mancanti and [r[0] for r in righe] == ['Francia']
