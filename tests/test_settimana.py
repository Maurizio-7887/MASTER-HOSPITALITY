"""Settimana di lavoro: sette turni svolti con le stesse richieste del browser, in entrambi gli alberghi."""
from datetime import date, timedelta
import re

import pytest

import academy_settimana as s
import hotel as h
from academy import INIZIO, oggi_lavoro
from cassa_avanzata import totali_metodi
from conftest import accedi
from models import (Camera, Canale, ChiusuraGiornataLab, ManutenzioneLab, PianoTariffario, Prenotazione, ProgressoAcademy, TurnoCassaLab, Utente, db)
from piattaforma import crea_spazio
from spazi import nello_spazio


class Allievo:
    def __init__(self, app, scenario, nome='anna-sett', parte_a=True):
        self.sid = crea_spazio(nome, 'formazione', dati=scenario, admin=('Anna', nome, 'password-test')).id
        self.c = accedi(app.test_client(), nome)
        self.c.get('/password')
        with self.c.session_transaction() as x:
            self.t = x['_csrf']
        with nello_spazio(self.sid):
            self.uid = Utente.query.filter_by(username=nome).one().id
            if parte_a:
                db.session.add_all([ProgressoAcademy(utente_id=self.uid, codice=f'A{i:02}', giorno=INIZIO, evidenza='{}') for i in range(1, 13)])
                db.session.commit()

    def post(self, url, **d):
        return self.c.post(url, data={'_csrf': self.t, **{k: str(v) for k, v in d.items()}})

    def bene(self, url, **d):
        r = self.post(url, **d)
        assert r.status_code == 302, (url, d, r.status_code, re.sub('<[^>]+>', ' ', r.data.decode())[-1500:])

    def scheda(self, pid, **d):
        self.bene(f'/prenotazioni/{pid}', **d)

    def paga_ed_esci(self, pid, metodo='carta'):
        with nello_spazio(self.sid):
            db.session.expire_all()
            saldo = h.conto(db.session.get(Prenotazione, pid))['saldo']
        if saldo > 0:
            token = re.search(r'name="token_pagamento" value="([^"]+)"', self.c.get(f'/prenotazioni/{pid}').data.decode()).group(1)
            self.scheda(pid, azione='pagamento', importo=saldo, metodo=metodo, token_pagamento=token)
        self.scheda(pid, azione='check_out')

    def alloggiati(self, pid, *persone):
        for nome, cognome, nascita in persone:
            self.scheda(pid, azione='alloggiato', nome=nome, cognome=cognome, data_nascita=nascita, sesso='F', numero_documento='LAB')

    def pulisci(self, cid):
        r = self.c.post(f'/api/camere/{cid}/stato', json={'stato': 'pulita'}, headers={'X-CSRF-Token': self.t})
        assert r.status_code == 200

    def prenota(self, rif, nome, cognome, da, a, adulti, stato, d):
        with nello_spazio(self.sid):
            tipo = s._tipo_libero(da, a, adulti).id
        self.bene('/prenotazioni/nuova', nome=nome, cognome=cognome, email=rif + '@example.invalid', arrivo=da, partenza=a, adulti=adulti, bambini=0,
                  tipo_id=tipo, piano_id=d['piano'], canale_id=d['diretto'], rif_canale=rif, stato=stato)
        with nello_spazio(self.sid):
            return Prenotazione.query.filter_by(rif_canale=rif).one().id


@pytest.mark.parametrize('scenario', ['academy_tenuta', 'academy_logge'])
def test_settimana_intera(app, scenario):
    a = Allievo(app, scenario)
    if scenario == 'academy_logge':                # le pratiche dimostrative ordinarie le completano i colleghi
        with nello_spazio(a.sid):
            from models import Impostazione
            Impostazione.scrivi('academy_checkin', '1'); Impostazione.scrivi('academy_checkout', '1')
            db.session.commit()
    pagina = '/academy/settimana'
    assert 'Comincia la settimana' in a.c.get(pagina).data.decode()
    assert 'Inizia la settimana di lavoro' in a.c.get('/oggi').data.decode()
    a.bene(pagina + '/prepara')
    a.bene(pagina + '/prepara')                     # seconda volta: nessun doppione
    with nello_spazio(a.sid):
        d = s.caso()
        assert Prenotazione.query.filter_by(rif_canale='SETT-FERRI').count() == 1
        conti = db.session.get(Prenotazione, d['conti'])
        assert (conti.partenza, conti.importo, len(conti.notti_vendute)) == (INIZIO + timedelta(days=4), 360, 3)
        assert conti.camera in h.camere_libere(None, conti.partenza, conti.partenza + timedelta(days=1), conti.id)
        tenuta = {p.rif_canale: p.id for p in Prenotazione.query.filter(Prenotazione.rif_canale.like('SETT-%')).all()}
    g = lambda i: INIZIO + timedelta(days=i)
    nuovi = {}

    def routine():
        """Arrivi e partenze ordinari, poi camere da rifare."""
        from vita_hotel import in_sospeso
        if scenario == 'academy_logge':
            a.bene('/oggi/colleghi', conferma=1)
        with nello_spazio(a.sid):
            db.session.expire_all()
            oggi = oggi_lavoro()
            arrivi, partenze = ([p.id for p in x] for x in in_sospeso(oggi, True))
        for i in partenze:
            a.paga_ed_esci(i)
        with nello_spazio(a.sid):
            db.session.expire_all()
            sporche = [c.id for c in Camera.query.filter_by(stato='sporca')]
        for i in sporche:
            a.pulisci(i)
        for i in arrivi:
            with nello_spazio(a.sid):
                p = db.session.get(Prenotazione, i)
                manca = p.persone - len(p.alloggiati)
            a.alloggiati(i, *[('Ospite', f'Numero{k}', '1980-01-01') for k in range(manca)])
            a.scheda(i, azione='check_in')

    def chiudi(n):
        cassa = '/laboratorio-avanzato/cassa'
        with nello_spazio(a.sid):
            db.session.expire_all()
            giorno = oggi_lavoro()
            assert giorno == g(n - 1)
        a.post(cassa, azione='chiudi', giorno=giorno, contato=100, motivo='prova')      # prima del rapporto: rifiutata
        with nello_spazio(a.sid):
            db.session.expire_all()
            assert oggi_lavoro() == giorno
            with app.test_request_context():
                assert not [v['testo'] for v in s.consegne(n, d) if not v['fatto']]
            giusti = s.attesi(n, d)
        r = a.post(pagina + '/rapporto', turno=n, **{**giusti, 'camere': 99})
        assert r.status_code == 422 and 'Camere occupate' in r.data.decode()
        a.bene(pagina + '/rapporto', turno=n, **{k: str(v).replace('.', ',') for k, v in giusti.items()})
        a.bene(pagina + '/rapporto', turno=n, **giusti)
        a.post(cassa, azione='chiudi', giorno=giorno, contato=giusti['contanti'] + 1, motivo='scarto')   # scarto: non si chiude
        with nello_spazio(a.sid):
            db.session.expire_all()
            assert oggi_lavoro() == giorno
        a.bene(cassa, azione='chiudi', giorno=giorno, contato=giusti['contanti'])
        with nello_spazio(a.sid):
            db.session.expire_all()
            assert oggi_lavoro() == g(n) and ChiusuraGiornataLab.query.filter_by(giorno=giorno).one()

    def apri():
        with nello_spazio(a.sid):
            db.session.expire_all()
            giorno = oggi_lavoro()
        html = a.c.get('/oggi').data.decode()
        assert 'Settimana di lavoro: giorno' in html and 'Virgilio · giorno' in html
        assert a.post(pagina + '/rapporto', turno=(giorno - INIZIO).days + 1, camere=1, contanti=100).status_code == 422
        a.bene('/laboratorio-avanzato/cassa', azione='apri', giorno=giorno, fondo=100)

    # 1
    apri()
    a.paga_ed_esci(d['ferri'], 'contanti')
    a.alloggiati(d['gallo'], ('Marta', 'Gallo', '1983-07-21'), ('Piero', 'Gallo', '1981-01-15'))
    a.scheda(d['gallo'], azione='check_in')
    nuovi['b'] = a.prenota('SETT-BIANCHI', 'Laura', 'Bianchi', g(3), g(5), 2, 'confermata', d)
    routine(); chiudi(1)
    # 2
    apri()
    with nello_spazio(a.sid):
        p = db.session.get(Prenotazione, d['gallo'])
        cam = next(c.id for c in h.camere_libere(None, p.arrivo, p.partenza, p.id) if c.id != d['gallo_camera'] and c.tipo.posti_max >= 2)
    a.scheda(d['gallo'], azione='camera', camera_id=cam)
    M = '/laboratorio-avanzato/manutenzione'
    a.bene(M, azione='crea', camera=d['gallo_camera'], dal=g(1), al=g(2), descrizione=s.GUASTO, assegnatario='Tecnico Demo', priorita='alta', costo=90)
    a.scheda(d['gallo'], azione='addebito', descrizione='Cena', reparto='ristorante', prezzo=45, quantita=1, iva=10)
    a.scheda(d['conti'], azione='check_in')
    routine(); chiudi(2)
    # 3
    apri()
    a.scheda(d['gallo'], azione='storna_addebito', id=d['minibar'], motivo='Minibar non consumato')
    a.paga_ed_esci(d['gallo'])
    a.scheda(d['conti'], azione='durata', partenza=g(5))
    with nello_spazio(a.sid):
        mid = ManutenzioneLab.query.filter_by(descrizione=s.GUASTO).one().id
    a.bene(M, azione='chiudi', id=mid, costo=80)
    routine(); chiudi(3)
    # 4
    apri()
    a.alloggiati(nuovi['b'], ('Laura', 'Bianchi', '1992-02-03'), ('Mirko', 'Bianchi', '1990-12-11'))
    a.scheda(d['weber'], azione='no_show')
    routine(); chiudi(4)
    # 5
    apri()
    a.scheda(d['riva'], azione='cancella')
    a.prenota('SETT-LENZI', 'Giulio', 'Lenzi', g(30), g(32), 1, 'preventivo', d)
    routine(); chiudi(5)
    # 6
    apri()
    a.paga_ed_esci(d['conti']); a.paga_ed_esci(nuovi['b'])
    x = a.prenota('SETT-SERRA', 'Luca', 'Serra', g(5), g(6), 1, 'confermata', d)
    a.alloggiati(x, ('Luca', 'Serra', '1977-08-17'))
    routine(); chiudi(6)
    # 7
    apri()
    routine(); chiudi(7)
    html = a.c.get(pagina).data.decode()
    assert 'Settimana completata' in html and '<b>0 su 7</b>' in html
    assert 'Settimana di lavoro: giorno' not in a.c.get('/oggi').data.decode()
    monitor = accedi(app.test_client()).get('/docente').data.decode()
    assert '7/7' in monitor
    # dopo la settimana le chiusure tornano libere e le Parti B e C si aprono
    assert s is not None and a.post('/academy/parte-b/prepara').status_code == 302


def test_prerequisiti_e_sblocco(app):
    a = Allievo(app, 'academy_tenuta', 'bruno-sett', parte_a=False)
    assert 'Completa prima la Parte A' in a.c.get('/academy/settimana').data.decode()
    assert a.post('/academy/settimana/prepara').status_code == 409
    b = Allievo(app, 'academy_tenuta', 'carla-sett')
    assert b.c.post('/academy/settimana/prepara').status_code == 403
    b.bene('/academy/settimana/prepara')
    doc = accedi(app.test_client())
    doc.get('/password')
    with doc.session_transaction() as x:
        t = x['_csrf']
    assert 'Sblocca giorno 1' in doc.get(f'/docente/allievo/{b.uid}').data.decode()
    sb = lambda codice: doc.post('/docente/academy-sblocca', data=dict(_csrf=t, spazio_id=b.sid, utente_id=b.uid, codice=codice, motivo='Pratica cancellata'),
                                 follow_redirects=True).data.decode()
    sb('S02')
    with nello_spazio(b.sid):
        assert not s.fatti(b.uid)
    assert 'S01 sbloccata: Pratica cancellata' in sb('S01')
    with nello_spazio(b.sid):
        assert set(s.fatti(b.uid)) == {'S01'} and s.chiusura_bloccata(INIZIO) is None
