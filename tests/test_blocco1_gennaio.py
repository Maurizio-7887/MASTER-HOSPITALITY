"""Regressioni del Blocco 1. Solo spazi e dati sintetici."""
from datetime import timedelta
import pytest
import hotel as h
from models import Addebito, Camera, Restrizione, TariffaGiorno, Spazio, db
from test_hotel import OGGI, hotel_base, nuova, tok
from test_h1_integrazione import allievo


def chiudi(data, tipo=None, **kw):
    db.session.add(Restrizione(data=data, tipo_id=tipo, **kw))
    db.session.commit()


@pytest.mark.parametrize('azione', ['modifica', 'sposta'])
@pytest.mark.parametrize('regola', ['chiuso', 'chiuso_arrivo', 'min_notti'])
def test_restrizioni_cambio_date(hotel_base, azione, regola):
    p = nuova(hotel_base, OGGI + timedelta(days=5))
    originale = p.arrivo, p.partenza, p.importo
    d = OGGI + timedelta(days=12)
    chiudi(d, **{regola: 3 if regola == 'min_notti' else True})
    with pytest.raises(h.Errore, match='Restrizioni'):
        if azione == 'modifica':
            h.modifica(p, p.tipo_id, p.piano_id, d, d + timedelta(days=2), p.adulti, p.bambini)
        else:
            h.sposta(p, arrivo=d)
    assert (p.arrivo, p.partenza, p.importo) == originale


@pytest.mark.parametrize('azione', ['modifica', 'sposta'])
def test_restrizione_cambio_tipo(hotel_base, azione):
    p = nuova(hotel_base, OGGI + timedelta(days=5), adulti=1)
    sgl = hotel_base['sgl']
    chiudi(p.arrivo, sgl.id, chiuso=True)
    with pytest.raises(h.Errore, match='Restrizioni'):
        if azione == 'modifica':
            h.modifica(p, sgl.id, p.piano_id, p.arrivo, p.partenza, 1, 0)
        else:
            h.sposta(p, camera_id=sgl.camere[0].id)
    assert p.tipo_id != sgl.id


def test_preventivo_conferma_controlla_restrizioni_ma_opzione_restante(hotel_base):
    d = OGGI + timedelta(days=5)
    p = nuova(hotel_base, d, stato='preventivo')
    o = nuova(hotel_base, d, stato='opzione', cognome='Opzione')
    chiudi(d, chiuso=True)
    with pytest.raises(h.Errore, match='Restrizioni'):
        h.conferma(p)
    assert p.stato == 'preventivo'
    h.conferma(o)
    assert o.stato == 'confermata'
    # Modifica senza variazione di date/tipo: una vendita già dovuta non viene bloccata.
    h.modifica(o, o.tipo_id, o.piano_id, o.arrivo, o.partenza, 1, 0)
    assert o.adulti == 1


def test_estendi_in_casa_controlla_solo_stop_sale_nuove_notti(hotel_base):
    p = nuova(hotel_base, OGGI - timedelta(days=1), notti=2)
    p.stato = 'in_casa'
    chiudi(p.arrivo, chiuso=True)  # preesistente
    chiudi(p.partenza, chiuso_arrivo=True, min_notti=7)
    chiudi(p.partenza + timedelta(days=1), chiuso=True)
    h.cambia_durata_in_casa(p, p.partenza + timedelta(days=1))
    db.session.commit()
    with pytest.raises(h.Errore, match='chiuso alla vendita'):
        h.cambia_durata_in_casa(p, p.partenza + timedelta(days=1))
    assert p.partenza == OGGI + timedelta(days=2)


@pytest.mark.parametrize('scarto', [-10, 10])
def test_checkout_formazione_senza_forzatura(allievo, hotel_base, scarto):
    p = nuova(hotel_base, OGGI - timedelta(days=2))
    p.stato = 'in_casa'
    h.registra_pagamento(p, h.conto(p)['totale'] - scarto)
    db.session.commit()
    url = f'/prenotazioni/{p.id}'
    assert 'name="forza"' not in allievo.get(url).data.decode()
    with pytest.raises(h.Errore, match='saldo|saldato|rimbors'):
        h.check_out(p, forza=True)
    t = tok(allievo, url)
    allievo.post(url, data={'_csrf': t, 'azione': 'check_out', 'forza': '1'})
    assert p.stato == 'in_casa'
    h.registra_pagamento(p, scarto, nota='Rettifica laboratorio')
    db.session.commit()
    allievo.post(url, data={'_csrf': t, 'azione': 'check_out'})
    assert p.stato == 'partita'


@pytest.mark.parametrize('scarto', [-10, 10])
def test_checkout_altri_spazi_invariato(hotel_base, scarto):
    p = nuova(hotel_base, OGGI - timedelta(days=2))
    p.stato = 'in_casa'
    h.registra_pagamento(p, h.conto(p)['totale'] - scarto)
    db.session.commit()
    h.check_out(p, forza=True)
    assert p.stato == 'partita'


@pytest.mark.parametrize('scelta', ['mantieni', 'ricalcola'])
def test_planner_anteprima_scelta_prezzo(allievo, hotel_base, scelta):
    p = nuova(hotel_base, OGGI + timedelta(days=5), piano='RO')
    d = OGGI + timedelta(days=12)
    db.session.add_all([TariffaGiorno(tipo_id=p.tipo_id, data=d, prezzo=150),
                        TariffaGiorno(tipo_id=p.tipo_id, data=d+timedelta(days=1), prezzo=150)])
    db.session.commit()
    url = f'/api/prenotazioni/{p.id}/sposta'
    originale = p.arrivo
    r = allievo.post(url, json={'arrivo': d.isoformat(), 'anteprima': True})
    assert r.get_json()['prezzo_attuale'] == 200 and r.get_json()['prezzo_nuovo'] == 300
    assert p.arrivo == originale and p.importo == 200
    assert allievo.post(url, json={'arrivo': d.isoformat()}).status_code == 400
    assert p.arrivo == originale
    r = allievo.post(url, json={'arrivo': d.isoformat(), 'scelta_prezzo': scelta, 'token_anteprima': r.get_json()['token_anteprima']})
    assert r.status_code == 200
    assert p.arrivo == d and p.importo == (200 if scelta == 'mantieni' else 300)
    assert sum(n.prezzo for n in p.notti_vendute) == p.importo


def test_planner_quote_stale(allievo, hotel_base):
    p = nuova(hotel_base, OGGI + timedelta(days=5), piano='RO')
    d = OGGI + timedelta(days=12)
    url = f'/api/prenotazioni/{p.id}/sposta'
    t = allievo.post(url, json={'arrivo': d.isoformat(), 'anteprima': True}).get_json()['token_anteprima']
    db.session.add(TariffaGiorno(tipo_id=p.tipo_id, data=d, prezzo=180))
    db.session.commit()
    r = allievo.post(url, json={'arrivo': d.isoformat(), 'scelta_prezzo': 'ricalcola', 'token_anteprima': t})
    assert r.status_code == 400 and p.arrivo != d


def test_storno_formazione_conserva_origine_e_blocca_doppio(allievo, hotel_base):
    p = nuova(hotel_base, OGGI, piano='RO')
    a = h.aggiungi_addebito(p, 'Cena', 35, 2, 'ristorante', 10, 22)
    db.session.commit()
    aid = a.id
    url = f'/prenotazioni/{p.id}'
    t = tok(allievo, url)
    def post(az, motivo=''):
        return allievo.post(url, data={'_csrf': t, 'azione': az, 'id': aid, 'motivo': motivo}, follow_redirects=True)
    assert 'name="azione" value="elimina_addebito"' not in allievo.get(url).data.decode()
    post('elimina_addebito')
    assert db.session.get(Addebito, aid) is not None
    post('storna_addebito')
    assert Addebito.query.count() == 1
    post('storna_addebito', 'Doppia registrazione')
    post('storna_addebito', 'Ripetizione')
    from models import StornoAddebitoLab
    s = StornoAddebitoLab.query.one()
    rettifica = db.session.get(Addebito, s.storno_id)
    assert s.originale_id == aid and s.motivo == 'Doppia registrazione'
    assert Addebito.query.count() == 2 and a.totale == 70 and rettifica.totale == -70
    assert rettifica.iva_pct == a.iva_pct and rettifica.costo == -a.costo
    allievo.post(url, data={'_csrf': t, 'azione': 'storna_addebito', 'id': rettifica.id, 'motivo': 'Non ammesso'})
    assert Addebito.query.count() == 2


def test_elimina_addebito_azienda_invariato(client, hotel_base):
    p = nuova(hotel_base, OGGI)
    a = h.aggiungi_addebito(p, 'Cena', 35)
    db.session.commit()
    aid = a.id
    url = f'/prenotazioni/{p.id}'
    client.post(url, data={'_csrf': tok(client, url), 'azione': 'elimina_addebito', 'id': aid})
    assert db.session.get(Addebito, aid) is None


def test_storno_quote_h3(allievo, hotel_base):
    from conti_paganti import crea_conto, assegna_extra, assegna_notte, quadratura_finale, assegna_saldo, chiudi_conti
    p = nuova(hotel_base, OGGI-timedelta(days=2), piano='RO')
    p.stato = 'in_casa'
    a = h.aggiungi_addebito(p, 'Cena', 50, costo=20)
    db.session.commit()
    c1, c2 = crea_conto(p.id, 'Azienda'), crea_conto(p.id, 'Ospite')
    ids = [c1.id,c2.id]
    for n in p.notti_vendute:
        assegna_notte(n.id, ids, [1,1], True)
    assegna_extra(a.id, ids, [1,1], True)
    h.storna_addebito(p, a.id, 'Errore')
    h.registra_pagamento(p, h.conto(p)['saldo'])
    db.session.commit()
    r = quadratura_finale(p.id)
    assert r['servizi_quadrati'] and r['servizi'] == 20000
    assegna_saldo(p.id, [0,r['tassa_non_attribuita']], [10000,10000+r['tassa_non_attribuita']])
    assert len(chiudi_conti(p.id)) == 2
    h.check_out(p)
    assert p.stato == 'partita'


def test_storno_pos_via_comanda_sola(allievo, hotel_base):
    from servizi_h4_h9 import crea_comanda, chiudi_comanda, storna_comanda
    p = nuova(hotel_base, OGGI)
    p.stato = 'in_casa'
    db.session.commit()
    c = crea_comanda([{'descrizione': 'Cena', 'prezzo': 30, 'quantita': 1, 'iva': 10}], 'camera', p.id)
    chiudi_comanda(c.id)
    db.session.commit()
    with pytest.raises(h.Errore, match='POS'):
        h.storna_addebito(p, p.addebiti[0].id, 'Errore')
    storna_comanda(c.id, 'Errore')
    storna_comanda(c.id, 'Ripeti')
    assert sum(a.totale for a in p.addebiti) == 0 and len(p.addebiti) == 2


def test_gruppo_checkout_prevalida_e_quadra(allievo, hotel_base):
    from servizi_h4_h9 import (crea_gruppo, collega_gruppo, conferma_gruppo, importa_rooming,
                               movimento_gruppo, contabilizza_gruppo)
    d = OGGI - timedelta(days=2)
    a = nuova(hotel_base, d, adulti=1, piano='RO')
    b = nuova(hotel_base, d, adulti=1, piano='RO', cognome='Bianchi')
    g = crea_gruppo('Gruppo sintetico', 'Referente Demo', d, OGGI, d)
    for p in (a,b):
        collega_gruppo(g.id,p.id)
    importa_rooming(g.id, f'camera;ospite\n{a.camera_id};Rossi\n{b.camera_id};Bianchi')
    conferma_gruppo(g.id,d)
    for p in (a,b):
        p.stato='in_casa'
        h.registra_pagamento(p,h.conto(p)['totale'] + (10 if p.id==b.id else 0))
    db.session.commit()
    with pytest.raises(h.Errore,match='credito'):
        movimento_gruppo(g.id,'checkout')
    assert a.stato == b.stato == 'in_casa' and g.stato == 'confermato'
    h.registra_pagamento(b,-10,nota='Rimborso gruppo')
    movimento_gruppo(g.id,'checkout')
    assert a.stato == b.stato == 'partita'
    assert len(contabilizza_gruppo(g.id))==3


def test_agenzia_saldo_e_rendiconto(allievo, hotel_base):
    from servizi_h4_h9 import crea_contratto, collega_agenzia, rendiconto_agenzia
    from models import Canale
    d = OGGI - timedelta(days=2)
    p = nuova(hotel_base, d, piano='RO')
    canale = Canale(nome='Agenzia LAB', tipo='agenzia')
    db.session.add(canale)
    db.session.flush()
    p.canale_id=canale.id
    c=crea_contratto('Agenzia sintetica',p.tipo_id,d,OGGI,1,0,15)
    collega_agenzia(c.id,p.id,d)
    p.stato='in_casa'
    h.registra_pagamento(p,h.conto(p)['totale']+10)
    db.session.commit()
    with pytest.raises(h.Errore,match='credito'):
        h.check_out(p,forza=True)
    h.registra_pagamento(p,-10,nota='Rimborso agenzia')
    h.check_out(p)
    db.session.commit()
    r=rendiconto_agenzia(c.id)
    assert r['quadrato'] and r['base']==200 and r['commissione']==30 and r['netto']==170


def test_storno_h3_senza_quote_e_conto_congelato(allievo, hotel_base):
    from conti_paganti import crea_conto, assegna_notte, quadratura_finale, assegna_saldo, chiudi_conti
    p=nuova(hotel_base,OGGI-timedelta(days=2),piano='RO')
    p.stato='in_casa'
    a=h.aggiungi_addebito(p,'Cena',15)
    b=h.aggiungi_addebito(p,'Servizio',5)
    db.session.commit()
    h.storna_addebito(p,a.id,'Non usufruito')
    h.storna_addebito(p,b.id,'Non usufruito')
    c1,c2=crea_conto(p.id,'Azienda'),crea_conto(p.id,'Ospite')
    for n in p.notti_vendute:
        assegna_notte(n.id,[c1.id,c2.id],[1,1],True)
    h.registra_pagamento(p,h.conto(p)['saldo'])
    r=quadratura_finale(p.id)
    assert r['servizi_quadrati'] and r['servizi']==20000
    assegna_saldo(p.id,[0,r['tassa_non_attribuita']],[10000,10000+r['tassa_non_attribuita']])
    chiudi_conti(p.id)
    with pytest.raises(h.Errore,match='congelato'):
        h.storna_addebito(p,a.id,'Tentativo tardivo')


def test_storno_isolamento_per_prenotazione(allievo, hotel_base):
    a=nuova(hotel_base,OGGI)
    b=nuova(hotel_base,OGGI,cognome='Altro')
    extra=h.aggiungi_addebito(a,'Cena',10)
    db.session.commit()
    with pytest.raises(h.Errore,match='non disponibile'):
        h.storna_addebito(b,extra.id,'Errore')
    assert Addebito.query.count()==1


def test_ricalcolo_non_altera_quote_notti(allievo, hotel_base):
    from conti_paganti import crea_conto, assegna_notte
    p=nuova(hotel_base,OGGI+timedelta(days=5),piano='RO')
    c=crea_conto(p.id,'Azienda')
    for n in p.notti_vendute:
        assegna_notte(n.id,[c.id],[1],True)
    db.session.commit()
    before = p.arrivo
    with pytest.raises(h.Errore,match='ripartite'):
        h.sposta(p,arrivo=before+timedelta(days=5),scelta_prezzo='ricalcola')
    assert p.arrivo == before
    h.sposta(p,arrivo=before+timedelta(days=5))
    assert p.arrivo == before+timedelta(days=5)


def test_create_all_aggiuntivo_senza_perdita_dati(hotel_base):
    from models import StornoAddebitoLab
    from sqlalchemy import inspect
    p=nuova(hotel_base,OGGI)
    a=h.aggiungi_addebito(p,'Cena',15)
    db.session.commit()
    aid=a.id
    # Simula l'aggiornamento di un DB preesistente, esclusivamente in memoria.
    StornoAddebitoLab.__table__.drop(db.engine)
    assert 'storni_addebiti_lab' not in inspect(db.engine).get_table_names()
    db.create_all()
    db.create_all()
    assert 'storni_addebiti_lab' in inspect(db.engine).get_table_names()
    assert db.session.get(Addebito,aid).totale==15


def test_reset_esplicito_pulisce_solo_anche_storni(allievo, hotel_base):
    from models import StornoAddebitoLab
    from seed_demo import svuota
    p=nuova(hotel_base,OGGI)
    a=h.aggiungi_addebito(p,'Cena',15)
    db.session.commit()
    h.storna_addebito(p,a.id,'Errore')
    db.session.commit()
    # Solo nel database fittizio di test; verifica la pulizia del nuovo registro.
    svuota()
    db.session.commit()
    assert StornoAddebitoLab.query.count()==0


def test_colleghi_non_chiudono_conto_a_credito(allievo, hotel_base):
    from vita_hotel import completa_pratiche
    p=nuova(hotel_base,OGGI-timedelta(days=2))
    p.stato='in_casa'
    h.registra_pagamento(p,h.conto(p)['totale']+10)
    db.session.commit()
    r=completa_pratiche(compreso_oggi=True)
    assert p.stato=='in_casa' and r['partenze']==0 and r['allievo']==1
