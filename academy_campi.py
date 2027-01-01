"""Campi da illuminare: le operazioni che mancano nella lezione o nel turno, pagina per pagina.

Ogni gruppo è {'p': pagina, 'v': [voci]}; ogni voce è {'s': selettore, 't': cosa fare, 'a': valore atteso, 'k': modo}.
k: 'c' = basta compilare (il valore lo calcola l'allievo), 'd' = deve essere diverso da 'a'. Senza 'a' e 'k' è un pulsante.
Legge soltanto: non modifica dati e non decide se la lezione è superata.
"""
from datetime import date, timedelta
from decimal import Decimal

import academy_parte_a as A
import academy_parte_b as B
import academy_parte_c as C
import academy_settimana as S
import hotel as h
from models import (Addebito, Camera, ChiusuraPartenzaAcademy, ComandaLab, ContoPaganteLab, CopiaTariffeAcademy, EsitoFiscaleLab,
                    GruppoLab, GruppoPrenotazioneLab, ManutenzioneLab, Restrizione, RoomingGruppoLab, StopSaleCanaleAcademy,
                    StornoAddebitoLab, TurnoCassaLab)

CASSA, POS = '/laboratorio-avanzato/cassa', '/laboratorio-avanzato/pos'
MANUTENZIONE, GRUPPI = '/laboratorio-avanzato/manutenzione', '/laboratorio-avanzato/gruppi'
CONTI, AGENZIE = '/laboratorio-avanzato/conti', '/laboratorio-avanzato/agenzie'
LISTINO, CHANNEL, FISCALE = '/academy/listino', '/channel-manager', '/academy/parte-c/fiscale'


# ---------------- mattoni ----------------

def voce(s, t, a=None, k=None):
    v = {'s': s, 't': t}
    if a is not None:
        v['a'] = str(a)
    if k:
        v['k'] = k
    return v


def _f(azione, altro=''):
    return f'main form:has(input[name="azione"][value="{azione}"]){altro}'


def _it(d):
    return f'{d:%d/%m/%Y}'


def _pagina(p):
    return f'/prenotazioni/{p.id}'


def _modulo(pagina, form, campi, pulsante, selettore='button'):
    """campi: (name, cosa fare, valore atteso, modo)."""
    return {'p': pagina, 'v': [voce(f'{form} [name="{n}"]', t, a, k) for n, t, a, k in campi] + [voce(f'{form} {selettore}', pulsante)]}


def nuova(rif, nome, cognome, dal, al, adulti, stato, piano, canale, tipo=None):
    f = '#f-nuova'
    v = [('arrivo', f'Arrivo {_it(dal)}.', dal, None), ('partenza', f'Partenza {_it(al)}.', al, None), ('adulti', f'Adulti: {adulti}.', adulti, None),
         ('bambini', 'Nessun bambino.', 0, None)]
    if tipo:
        v.append(('tipo_id', f'Tipologia {tipo.nome}.', tipo.id, None))
    v += [('piano_id', f'Piano {piano.nome}.', piano.id, None), ('canale_id', f'Canale {canale.nome}.', canale.id, None),
          ('stato', f'Stato {stato.capitalize()}.', stato, None), ('rif_canale', f'Riferimento {rif}.', rif, None),
          ('cognome', f'Cognome {cognome}.', cognome, None), ('nome', f'Nome {nome}.', nome, None)]
    if not rif.startswith('SETT-'):      # nella settimana l'email non si controlla
        v.append(('email', f'Email {rif.lower()}@example.invalid.', f'{rif.lower()}@example.invalid', None))
    return _modulo('/prenotazioni/nuova', f, v, 'Salva la prenotazione.', '.riga-az button')


def conferma(p):
    return {'p': _pagina(p), 'v': [voce(_f('conferma', ' button'), 'È ancora un preventivo: premi Conferma.')]}


def cassa_apri(g):
    return _modulo(CASSA, _f('apri'), [('fondo', 'Fondo iniziale: 100 euro.', 100, None)], 'Apri il turno.')


def cassa_chiudi():
    return _modulo(CASSA, _f('chiudi'), [('contato', 'Conta i contanti: fondo più incassi in contanti.', None, 'c')], 'Chiudi il turno.')


def pulisci(cid, numero):
    return {'p': '/housekeeping', 'v': [voce(f'#cam-{cid} button[onclick*="pulita"]', f'Camera {numero}: premi Pulita.')]}


def storna(p, addebito, motivo, testo):
    f = f'#conto form:has(input[value="storna_addebito"]):has(input[name="id"][value="{addebito}"])'
    return {'p': _pagina(p), 'v': [voce(f + ' [name="motivo"]', f'{testo} Scrivi il motivo: {motivo}.', None, 'c'), voce(f + ' button', 'Conferma lo storno.')]}


def esci(p, nota=''):
    """Saldo e check-out, un passo alla volta."""
    saldo = h.conto(p)['saldo']
    f = '#conto form:has(input[value="pagamento"])'
    if abs(saldo) >= 0.01:
        v = [voce(f + ' [name="importo"]', f'{"Incassa" if saldo > 0 else "Rimborsa"} {abs(saldo):.2f} euro.'.replace('.', ',', 1), f'{abs(saldo):.2f}'),
             voce(f + ' [name="metodo"]', 'Scegli come paga.', None, 'c')]
        if saldo < 0:
            v += [voce(f + ' [name="rimborso"]', 'Spunta: è un rimborso.', 1), voce(f + ' [name="nota"]', 'Scrivi la nota: Rimborso LAB A12.', None, 'c')]
        elif nota:
            v.append(voce(f + ' [name="nota"]', f'Nota: {nota}.', None, 'c'))
        return {'p': _pagina(p), 'v': v + [voce(f + ' button', 'Registra il pagamento.')]}
    return {'p': _pagina(p), 'v': [voce(_f('check_out', ' button'), 'Il saldo è zero: fai il check-out.')]}


def arriva(p, persone=()):
    """Documenti mancanti, camera pronta, check-in. persone: (nome, cognome, nascita, sesso, documento)."""
    if len(p.alloggiati) < p.persone:
        presenti = {a.data_nascita for a in p.alloggiati}
        x = next((x for x in persone if x[2] not in presenti), None)
        f = '#alloggiati form:has(input[value="alloggiato"])'
        campi = ([('cognome', f'Cognome {x[1]}.', x[1], None), ('nome', f'Nome {x[0]}.', x[0], None), ('sesso', f'Sesso {x[3]}.', x[3], None),
                  ('data_nascita', f'Nascita {_it(x[2])}.', x[2], None), ('numero_documento', f'Documento {x[4]}.', x[4], None)] if x else
                 [('cognome', 'Cognome dell’ospite.', None, 'c'), ('nome', 'Nome dell’ospite.', None, 'c'),
                  ('data_nascita', 'Data di nascita fittizia.', None, 'c')])
        return [_modulo(_pagina(p), f, campi, 'Aggiungi l’alloggiato.')]
    if not p.camera_id:
        return [{'p': _pagina(p), 'v': [voce(_f('camera', ' button'), 'Assegna una camera libera.')]}]
    if p.camera.stato in ('sporca', 'fuori_servizio'):
        return [pulisci(p.camera_id, p.camera.numero)]
    return [{'p': _pagina(p), 'v': [voce(_f('check_in', ' button'), 'Documenti a posto: fai il check-in.')]}]


def no_show(p):
    return {'p': _pagina(p), 'v': [voce(_f('no_show', ' button'), 'Non si è presentato: premi No show.')]}


def intervento(camera, dal, al, descrizione, costo):
    return _modulo(MANUTENZIONE, _f('crea'), [
        ('camera', f'Camera {camera.numero}.', camera.id, None), ('dal', f'Dal {_it(dal)}.', dal, None), ('al', f'Al {_it(al)}.', al, None),
        ('descrizione', f'Guasto: {descrizione}.', descrizione, None), ('assegnatario', 'Assegnatario: Tecnico Demo.', 'Tecnico Demo', None),
        ('priorita', 'Priorità alta.', 'alta', None), ('costo', f'Costo previsto {costo} euro.', costo, None)], 'Apri l’intervento.')


def intervento_chiudi(m, costo):
    return _modulo(MANUTENZIONE, f'main form:has(input[name="id"][value="{m.id}"]):has(input[value="chiudi"])',
                   [('costo', f'Costo finale {costo} euro.', costo, None)], 'Chiudi l’intervento.')


def _trova(modello, ident):
    return modello.query.filter_by(id=ident).first()


# ---------------- Parte A ----------------

def _parte_a(codice, d):
    from models import Canale, PianoTariffario, TipoCamera
    g = date.fromisoformat(d['giorno'])
    f, p, fam, usc = d['a01'], A._a01(d), A._p(d['famiglia']), A._p(d['uscita'])
    if codice == 'A01':
        if p and p.stato in ('preventivo', 'opzione'):
            return [conferma(p)]
        if p:
            return []
        v = nuova(f['rif'], f['nome'], f['cognome'], date.fromisoformat(f['arrivo']), date.fromisoformat(f['partenza']), 1, 'preventivo',
                  _trova(PianoTariffario, f['piano_id']), _trova(Canale, f['canale_id']), _trova(TipoCamera, f['tipo_id']))
        for x in v['v']:
            if x['s'].endswith('[name="stato"]'):
                x.update(t='Stato Preventivo: lo confermerai dalla scheda.', k='c')
        return [v]
    if codice == 'A02' and p:
        dal, al = (date.fromisoformat(f[k]) + timedelta(days=1) for k in ('arrivo', 'partenza'))
        return [{'p': '/planner', 'v': [voce(f'.pl-bar[data-id="{p.id}"]', f'Trascina la barra di Corsi un giorno avanti, al {_it(dal)}.')]},
                _modulo(_pagina(p), '#modifica form', [('arrivo', f'Nuovo arrivo {_it(dal)}.', dal, None), ('partenza', f'Nuova partenza {_it(al)}.', al, None)],
                        'Ricalcola e salva.')]
    if codice == 'A03':
        ob, dal, al = A._p(d['overbooking']), date.fromisoformat(d['ob_dal']), date.fromisoformat(d['ob_al'])
        if not ob:
            return []
        libere = A._camere(dal, al)
        cam = next((c for c in libere if c.tipo_id != d['ob_tipo']), None)
        return [{'p': _pagina(ob), 'v': [voce(_f('camera', ' [name="camera_id"]'), 'Scegli una camera libera di un’altra tipologia' +
                                              (f', per esempio la {cam.numero}.' if cam else '.'), '', 'd'), voce(_f('camera', ' button'), 'Premi Assegna.')]},
                {'p': '/planner', 'v': [voce(f'.pl-bar[data-id="{ob.id}"]', 'Trascina Demo OTA su una camera libera.')]}]
    if codice == 'A04' and fam:
        return arriva(fam, (('Marco', 'Rossi', date(1985, 5, 10), 'M', 'LAB-MARCO'), ('Giulia', 'Rossi', date(1987, 4, 5), 'F', 'LAB-GIULIA'),
                            ('Leo', 'Rossi', date(2019, 3, 8), 'M', 'LAB-LEO')))
    if codice == 'A06' and usc:
        if not StornoAddebitoLab.query.filter_by(originale_id=d['errato']).first():
            return [storna(usc, d['errato'], 'Addebito duplicato per errore', 'Riga da 25 euro sbagliata.')]
        return [esci(usc, 'Saldo LAB A06')] if usc.stato == 'in_casa' else []
    if codice == 'A07' and usc and usc.camera:
        return [pulisci(usc.camera_id, usc.camera.numero)]
    if codice == 'A08' and usc and usc.camera:
        m = ManutenzioneLab.query.filter_by(camera_id=usc.camera_id, descrizione=A.TICKET).first()
        return [intervento_chiudi(m, 95)] if m else [intervento(usc.camera, g + timedelta(days=1), g + timedelta(days=2), A.TICKET, 120)]
    if codice == 'A09':
        if not TurnoCassaLab.query.filter_by(giorno=g).first():
            return [cassa_apri(g)]
        for modo, desc, prezzo, testo in (('immediato', A.BANCO, Decimal('27.50'), 'Incasso immediato'), ('camera', A.CAMERA_POS, Decimal('30'), 'Addebito camera')):
            c = next((x for x in ComandaLab.query.filter_by(modalita=modo).filter(ComandaLab.stato != 'stornata').order_by(ComandaLab.id.desc())
                      if A._pos_corrisponde(x, desc, prezzo)), None)
            if not c:
                campi = [('descrizione_1', f'Prodotto: {desc}.', desc, None), ('quantita_1', 'Quantità 1.', 1, None),
                         ('prezzo_1', f'Prezzo {prezzo} euro.'.replace('.', ',', 1) if modo == 'immediato' else 'Prezzo 30 euro.', prezzo, None),
                         ('iva_1', 'IVA 10%.', 10, None), ('modalita', f'Modalità: {testo}.', modo, None)]
                if modo == 'camera':
                    campi.append(('prenotazione', f'Scegli la prenotazione Rossi, {fam.codice}.', fam.id, None))
                return [_modulo(POS, _f('crea'), campi, 'Crea la comanda.')]
            if c.stato == 'aperta':
                form = f'main form:has(input[name="id"][value="{c.id}"]):has(input[value="chiudi"])'
                v = [voce(form + ' [name="metodo"]', 'Scegli carta o contanti, e ricordalo: serve alla chiusura.', None, 'c')] if modo == 'immediato' else []
                return [{'p': POS, 'v': v + [voce(form + ' button', 'Chiudi la comanda.')]}]
        return []
    if codice == 'A10' and usc:
        conti = {c.intestatario: c for c in ContoPaganteLab.query.filter_by(prenotazione_id=usc.id).all()}
        for nome in (A.AZIENDA, A.OSPITE):
            if nome not in conti:
                return [_modulo(CONTI, _f('crea'), [('nome', f'Intestatario: {nome}.', nome, None)], 'Crea il conto.')]
        from conti_paganti import quadratura_finale
        r, a, b = quadratura_finale(usc.id), conti[A.AZIENDA].id, conti[A.OSPITE].id
        extra = Addebito.query.filter_by(prenotazione_id=usc.id, descrizione=A.EXTRA).first()
        tassa = int(Decimal(d['tassa']) * 200)
        righe = [('notti', usc.notti_vendute[0].id, 20000, 0, 'Notte: tutta all’azienda')] + ([('extra', extra.id, 0, 4000, 'Servizio: tutto all’ospite')] if extra else [])
        for gruppo, ident, qa, qb, testo in righe:
            riga = next((x for x in r[gruppo] if x['id'] == ident), None)
            if riga and riga['residuo']:
                form = f'main form:has(input[value="{gruppo}"]):has(input[name="riga"][value="{ident}"])'
                return [_modulo(CONTI, form, [(f'q_{a}', f'{testo}. Azienda: {qa} centesimi.', qa, None), (f'q_{b}', f'{testo}. Ospite: {qb} centesimi.', qb, None)], 'Attribuisci la riga.')]
        if not r.get('quadrato'):
            return [_modulo(CONTI, _f('saldo'), [(f't_{a}', 'Imposta dell’azienda: 0.', 0, None), (f'i_{a}', 'Incassi dell’azienda: 20000 centesimi.', 20000, None),
                                                 (f't_{b}', f'Imposta dell’ospite: {tassa} centesimi.', tassa, None),
                                                 (f'i_{b}', f'Incassi dell’ospite: {4000 + tassa} centesimi.', 4000 + tassa, None)], 'Attribuisci imposta e incassi.')]
        return [{'p': CONTI, 'v': [voce(_f('chiudi', ' button'), 'I saldi sono zero: chiudi i conti ed emetti i prospetti.')]}]
    if codice == 'A11':
        gr = GruppoLab.query.filter_by(nome=A.GRUPPO).first()
        if not gr:
            dal, al = date.fromisoformat(d['gr_dal']), date.fromisoformat(d['gr_al'])
            return [_modulo(GRUPPI, _f('crea'), [
                ('nome', f'Azienda: {A.GRUPPO}.', A.GRUPPO, None), ('referente', f'Referente: {A.REFERENTE}.', A.REFERENTE, None), ('arrivo', f'Arrivo {_it(dal)}.', dal, None),
                ('partenza', f'Partenza {_it(al)}.', al, None), ('opzione', f'Scadenza opzione {_it(g + timedelta(days=1))}.', g + timedelta(days=1), None)], 'Crea il gruppo.')]
        form = f'main form:has(input[name="id"][value="{gr.id}"])'
        links = {x.prenotazione_id for x in GruppoPrenotazioneLab.query.filter_by(gruppo_id=gr.id).all()}
        for i in d['gruppo']:
            p = A._p(i)
            if p and i not in links:
                return [{'p': GRUPPI, 'v': [voce(form + ' [name="prenotazione"]', f'Scegli {p.codice}, {p.ospite.nominativo}.', i), voce(form + ' button[value="collega"]', 'Premi Collega.')]}]
        if gr.stato == 'opzione':
            return [{'p': GRUPPI, 'v': [voce(form + ' button[value="conferma"]', 'Le due camere ci sono: conferma il gruppo.')]}]
        if not RoomingGruppoLab.query.filter_by(gruppo_id=gr.id).first():
            return [{'p': GRUPPI, 'v': [voce(form + ' [name="csv"]', 'Incolla qui la rooming list che vedi nella guida.', 'camera;ospite', 'd'),
                                        voce(form + ' button[value="rooming"]', 'Importa la rooming list.')]}]
        return []
    if codice == 'A12':
        from vita_hotel import in_sospeso
        ns = A._p(d['no_show'])
        arrivi, partenze = in_sospeso(g, True)
        out = [no_show(x) for x in ([ns] if ns and ns.stato == 'confermata' else []) + [x for x in arrivi if x.id != d['no_show']]]
        return out + [esci(x) for x in partenze] or [cassa_chiudi()]
    return []


# ---------------- Parte B ----------------

def _parte_b(codice, d):
    from models import Canale, PianoTariffario, TipoCamera
    tipo, ro, bb = _trova(TipoCamera, d['tipo']), _trova(PianoTariffario, d['ro']), _trova(PianoTariffario, d['bb'])
    diretto, ota = _trova(Canale, d['diretto']), _trova(Canale, d['ota'])
    g = lambda i: B._giorno(d, i)

    def stagione(nome, i, j, priorita):
        return _modulo(LISTINO, _f('stagione'), [('nome', f'Nome: {nome}.', nome, None), ('dal', f'Dal {_it(g(i))}.', g(i), None), ('al', f'Al {_it(g(j))}.', g(j), None),
                                                 ('priorita', f'Priorità {priorita}.', priorita, None)], 'Salva la stagione.')

    def tariffa(st, piano, prezzo):
        return _modulo(LISTINO, _f('tariffa'), [('stagione_id', f'Stagione: {st.nome}.', st.id, None), ('tipo_id', f'Tipologia {tipo.nome}.', tipo.id, None),
                                                ('piano_id', f'Piano {piano.nome}.', piano.id, None), ('prezzo', f'Prezzo {prezzo} euro.', prezzo, None)], 'Salva la tariffa.')

    base = B._stagione(B.BASE, d, 0, 7, 10)
    if codice == 'B01' or not base:
        return [stagione(B.BASE, 0, 7, 10)]
    if codice == 'B02':
        return [tariffa(base, ro, 120)]
    if codice == 'B03':
        return [tariffa(base, bb, 150)]
    if codice == 'B04':
        ev = B._stagione(B.EVENTO, d, 2, 3, 20)
        return [tariffa(ev, ro, 180)] if ev else [stagione(B.EVENTO, 2, 3, 20)]
    if codice == 'B05':
        copia = B._stagione(B.COPIA, d, 10, 17, 10)
        if not copia:
            return [stagione(B.COPIA, 10, 17, 10)]
        if CopiaTariffeAcademy.query.filter_by(origine_id=base.id, destinazione_id=copia.id).first():
            return []
        return [{'p': LISTINO, 'v': [voce('#anteprima form button', 'Controlla 120 e 150 euro, poi conferma la copia.')]},
                _modulo(LISTINO, _f('anteprima'), [('origine', f'Origine: {base.nome}.', base.id, None), ('destinazione', f'Destinazione: {copia.nome}.', copia.id, None)], 'Genera l’anteprima.')]
    if codice == 'B06':
        for i, notti, chiuso in ((0, 2, False), (1, 1, True)):
            if not any(x.min_notti == notti and bool(x.chiuso_arrivo) == chiuso for x in Restrizione.query.filter_by(tipo_id=tipo.id, data=g(i)).all()):
                campi = [('tipo_id', f'Tipologia {tipo.nome}.', tipo.id, None), ('data', f'Data {_it(g(i))}.', g(i), None), ('min_notti', f'Minimo notti: {notti}.', notti, None)]
                if chiuso:
                    campi.append(('chiuso_arrivo', 'Spunta Chiudi arrivi.', 1, None))
                return [_modulo(LISTINO, _f('regola'), campi, 'Salva la regola.')]
        return []
    if codice == 'B07':
        return [] if ChiusuraPartenzaAcademy.query.filter_by(tipo_id=tipo.id, data=g(4), chiusa=True).first() else [_modulo(LISTINO, _f('partenza'), [
            ('tipo_id', f'Tipologia {tipo.nome}.', tipo.id, None), ('data', f'Data di partenza {_it(g(4))}.', g(4), None), ('chiusa', 'Stato Chiusa.', 1, None)], 'Salva le partenze.')]
    if codice == 'B08':
        return [] if StopSaleCanaleAcademy.query.filter_by(tipo_id=tipo.id, canale_id=ota.id, data=g(6), chiuso=True).first() else [_modulo(LISTINO, _f('stop'), [
            ('tipo_id', f'Tipologia {tipo.nome}.', tipo.id, None), ('canale_id', f'Canale {ota.nome}.', ota.id, None), ('data', f'Notte {_it(g(6))}.', g(6), None),
            ('chiuso', 'Stato Chiuso.', 1, None)], 'Salva lo stop sale.')]
    if codice == 'B09':
        return [{'p': CHANNEL, 'v': [voce('#canale', f'Canale {ota.nome}.', ota.id), voce('#tipo', f'Tipologia {tipo.nome}.', tipo.id), voce('#piano', f'Piano {ro.nome}.', ro.id),
                                     voce('#arrivo', f'Arrivo {_it(g(5))}.', g(5)), voce('#partenza', f'Partenza {_it(g(6))}.', g(6)), voce('#ref', f'Riferimento {B.RIF_OTA}.', B.RIF_OTA),
                                     voce('#cognome', 'Cognome Demo OTA.', 'Demo OTA'), voce('#nome', 'Nome Sara.', 'Sara'),
                                     voce('button[onclick="invia(false)"]', 'Importa la prenotazione.')]}]
    if codice == 'B11':
        return [_modulo(AGENZIE, _f('crea'), [
            ('agenzia', f'Agenzia: {B.AGENZIA}.', B.AGENZIA, None), ('tipo', f'Tipologia {tipo.nome}.', tipo.id, None), ('dal', f'Dal {_it(g(20))}.', g(20), None),
            ('al', f'Al {_it(g(22))}.', g(22), None), ('quota', 'Quota: 1 camera.', 1, None), ('release', 'Release: 7 giorni.', 7, None), ('pct', 'Commissione 10%.', 10, None)], 'Crea il contratto.')]
    if codice == 'B12' and not B._pren(d, B.RIF_DIR, 6, 'diretto', 'Luca', 'Demo Diretto'):
        return [nuova(B.RIF_DIR, 'Luca', 'Demo Diretto', g(6), g(7), 2, 'confermata', ro, diretto, tipo)]
    return []


# ---------------- Parte C ----------------

def _parte_c(codice, uid):
    from models import NotaCreditoLab, ResidenzaLab
    a, p, mov, b10, ota = C._stato(uid)
    c = lambda nome, testo: (nome, testo, None, 'c')
    registro = lambda cod: f'main form:has(input[name="codice"][value="{cod}"])'
    if C.registro(codice)[0]:
        return []
    if codice == 'C01':
        return [_modulo(FISCALE, registro('C01'), [
            ('pos', 'Terminale LAB-POS-01.', 'LAB-POS-01', None), ('rt', 'Registratore LAB-RT-01.', 'LAB-RT-01', None), ('collegamento', 'Collegamento logico.', 'logico', None),
            ('metodo', f'Metodo usato alla A09: {mov.metodo}.', mov.metodo, None), ('corrispettivo', 'Corrispettivo 27,50 euro.', '27.5', None),
            c('elettronico', 'Solo la parte pagata con carta: zero se era in contanti.')], 'Registra l’associazione.')]
    if codice == 'C02':
        campi = []
        for x in p.alloggiati:
            r = ResidenzaLab.query.filter_by(alloggiato_id=x.id).first()
            paese = 'Italia' if x.nome == 'Paolo' else 'Germania'
            if r and r.paese == paese and (paese != 'Italia' or r.regione == 'Toscana'):
                continue
            campi.append((f'paese_{x.id}', f'{x.nome}: residente in {paese}.', paese, None))
            if paese == 'Italia':
                campi.append((f'regione_{x.id}', f'{x.nome}: regione Toscana.', 'Toscana', None))
        return [_modulo(f'/adempimenti/{p.id}/residenze', 'main form.card', campi, 'Salva le residenze.')] if campi else []
    if codice == 'C03':
        pagina = f'/adempimenti/{p.id}/documento'
        d, s, note, ok = C._documento_neri(p)
        if not d:
            form = 'main form:has([name="tipo_documento"])'
            return [_modulo(pagina, form, [
                ('tipo_documento', 'Tipo: Fattura elettronica simulata.', 'elettronica', None), ('categoria', 'Categoria: Privato.', 'privato', None),
                ('nome', f'Nominativo: {C.CLIENTE}.', C.CLIENTE, None), ('indirizzo', f'Indirizzo: {C.INDIRIZZO}.', C.INDIRIZZO, None), ('paese', 'Paese IT.', 'IT', None),
                ('identificativo', f'Identificativo {C.IDENT}.', C.IDENT, None), ('conferma', 'Spunta la conferma.', 'on', None)], 'Emetti la copia.')]
        esito = EsitoFiscaleLab.query.filter_by(documento_id=d.id).order_by(EsitoFiscaleLab.id.desc()).first()
        if not esito or esito.stato != 'accettato':
            return [_modulo(pagina, _f('esito'), [('stato', 'Esito: Accettato.', 'accettato', None), c('motivo', 'Motivo: Esito LAB C03.')], 'Registra l’esito.')]
        if not NotaCreditoLab.query.filter_by(documento_id=d.id).first():
            return [_modulo(pagina, _f('credito'), [c('aliquota', 'Aliquota 10%.'), ('importo', 'Importo 11 euro, IVA compresa.', 11, None),
                                                    ('motivo', f'Motivazione: {C.MOTIVO}.', C.MOTIVO, None)], 'Registra la nota di credito.')]
        return []
    if codice == 'C04':
        return [_modulo(FISCALE, registro('C04'), [
            ('formato', 'Formato per la PA: FPA12.', 'FPA12', None), ('esigibilita', 'Scissione dei pagamenti: S.', 'S', None), ('imponibile', 'Imponibile 500 euro.', 500, None),
            ('aliquota', 'Aliquota 10%.', 10, None), c('iva', 'Calcola l’IVA.'), c('totale', 'Imponibile più IVA.'), c('pagamento_fornitore', 'Quanto paga il Comune all’albergo?'),
            c('iva_erario', 'Quanta IVA versa il Comune?')], 'Registra la fattura.')]
    if codice == 'C05':
        return [_modulo(FISCALE, registro('C05'), [
            ('tipo', 'Documento TD17.', 'TD17', None), ('formato', 'Formato FPR12.', 'FPR12', None), c('imponibile', 'La base è la commissione della B10, non il soggiorno.'),
            ('aliquota', 'Aliquota 22%.', 22, None), c('iva', 'Calcola l’IVA.'), c('totale', 'Imponibile più IVA.'), c('pagamento_fornitore', 'Quanto si paga al portale?')], 'Registra il TD17.')]
    return []


# ---------------- settimana ----------------

GALLO = (('Marta', 'Gallo', date(1983, 7, 21), 'F', 'LAB-MARTA'), ('Piero', 'Gallo', date(1981, 1, 15), 'M', 'LAB-PIERO'))
BIANCHI = (('Laura', 'Bianchi', date(1992, 2, 3), 'F', 'LAB-LAURA'), ('Mirko', 'Bianchi', date(1990, 12, 11), 'M', 'LAB-MIRKO'))
SERRA = (('Luca', 'Serra', date(1977, 8, 17), 'M', 'LAB-LUCA'),)


def _settimana(d, n):
    from models import Canale, PianoTariffario
    from vita_hotel import in_sospeso
    g0 = S._inizio(d)
    g = g0 + timedelta(days=n - 1)
    piano, diretto = _trova(PianoTariffario, d['piano']), _trova(Canale, d['diretto'])
    gallo, conti = S._p(d['gallo']), S._p(d['conti'])
    out = []
    if S._rapporto_fatto(n):
        return [cassa_chiudi()]
    if not TurnoCassaLab.query.filter_by(giorno=g).first():
        out.append(cassa_apri(g))

    def parte(p):
        if p and p.stato == 'in_casa':
            out.append(esci(p))

    def entra(p, persone=()):
        if p and p.stato == 'confermata' and p.arrivo <= g:
            out.extend(arriva(p, persone))

    def prenota(rif, nome, cognome, da, a, adulti, stato):
        p = S._rif(rif)
        dal, al = g0 + timedelta(days=da), g0 + timedelta(days=a)
        if not p:
            out.append(nuova(rif, nome, cognome, dal, al, adulti, stato, piano, diretto, S._tipo_libero(dal, al, adulti)))
        elif stato == 'confermata' and p.stato in ('preventivo', 'opzione'):
            out.append(conferma(p))
        return p

    persone = {d['gallo']: GALLO}
    if n == 1:
        parte(S._p(d['ferri'])); entra(gallo, GALLO)
        prenota('SETT-BIANCHI', 'Laura', 'Bianchi', 3, 5, 2, 'confermata')
    elif n == 2:
        cam = _trova(Camera, d['gallo_camera'])
        if gallo and gallo.stato == 'in_casa' and gallo.camera_id == d['gallo_camera']:
            out.append({'p': _pagina(gallo), 'v': [voce(_f('camera', ' [name="camera_id"]'), 'Scegli un’altra camera, libera e pulita.', d['gallo_camera'], 'd'),
                                                   voce(_f('camera', ' button'), 'Premi Assegna.')]})
        if cam and not ManutenzioneLab.query.filter_by(camera_id=cam.id, descrizione=S.GUASTO).first():
            out.append(intervento(cam, g, g + timedelta(days=1), S.GUASTO, 90))
        if gallo and gallo.stato == 'in_casa' and not any(a.data == g and abs(a.totale - 45) < 0.01 for a in gallo.addebiti):
            out.append(_modulo(_pagina(gallo), '#conto form:has(input[value="addebito"])', [
                ('reparto', 'Reparto Ristorante.', 'ristorante', None), ('descrizione', 'Descrizione: Cena.', None, 'c'), ('quantita', 'Quantità 1.', 1, None),
                ('prezzo', 'Prezzo 45 euro.', 45, None), ('iva', 'IVA 10%.', 10, None)], 'Addebita.'))
        entra(conti)
    elif n == 3:
        if gallo and gallo.stato == 'in_casa' and not StornoAddebitoLab.query.filter_by(originale_id=d['minibar']).first():
            out.append(storna(gallo, d['minibar'], 'Minibar non consumato', 'Minibar contestato, 12 euro.'))
        else:
            parte(gallo)
        fine = g0 + timedelta(days=5)
        if conti and conti.stato == 'in_casa' and conti.partenza != fine:
            out.append(_modulo(_pagina(conti), _f('durata'), [('partenza', f'Nuova partenza {_it(fine)}.', fine, None)], 'Modifica la durata.'))
        m = ManutenzioneLab.query.filter_by(camera_id=d['gallo_camera'], descrizione=S.GUASTO).first()
        if m and m.stato == 'aperto':
            out.append(intervento_chiudi(m, 80))
    elif n == 4:
        b, w = S._rif('SETT-BIANCHI'), S._p(d['weber'])
        entra(b, BIANCHI); entra(S._p(d['moretti']))
        if b:
            persone[b.id] = BIANCHI
        if w and w.stato == 'confermata':
            out.append(no_show(w))
    elif n == 5:
        riva = S._p(d['riva'])
        if riva and riva.stato == 'confermata':
            out.append(_modulo(_pagina(riva), _f('cancella'), [('penale', 'Penale zero: ha avvisato in tempo.', 0, None)], 'Cancella la prenotazione.'))
        prenota('SETT-LENZI', 'Giulio', 'Lenzi', 30, 32, 1, 'preventivo')
    elif n == 6:
        parte(conti); parte(S._rif('SETT-BIANCHI'))
        entra(prenota('SETT-SERRA', 'Luca', 'Serra', 5, 6, 1, 'confermata'), SERRA)
    elif n == 7:
        parte(S._rif('SETT-SERRA'))
    fatte = {x['p'] for x in out}
    arrivi, partenze = in_sospeso(g, True)
    for p in partenze:
        if _pagina(p) not in fatte:
            out.append(esci(p))
    for p in arrivi:
        if _pagina(p) not in fatte:
            out.extend(arriva(p, persone.get(p.id, ())))
    for v in S.consegne(n, d):
        if v['testo'] == 'Camere dei partiti rifatte' and not v['fatto']:
            numeri = v['dettaglio'].replace('Da rifare: ', '').split(', ')
            out += [pulisci(c.id, c.numero) for c in Camera.query.filter(Camera.numero.in_(numeri)).order_by(Camera.numero)]
    if not out:
        out.append({'p': '/academy/settimana', 'v': [voce(f'.academy-check [name="{k}"]', f'{t}. {dove}.', None, 'c') for k, t, dove in S.domande(n, d)] +
                    [voce('.academy-check button', 'Invia il rapporto.')]})
    return out


# ---------------- ingresso ----------------

def gruppi(uid, area, settimana=None):
    """area: 'A', 'B', 'C' oppure 'S'. Lista vuota quando resta solo da verificare."""
    if area == 'S':
        return _settimana(S.caso(), settimana['n']) if settimana and settimana.get('n') else []
    if area == 'E':
        import academy_parte_e as E
        xs, d = E.fatti(uid), E.caso()
        l = next((l for l in E.LEZIONI if l.codice not in xs), None)
        return E.campi(l.codice, d) if d and l and not E.valida(l.codice, d, '', xs)[0] else []
    modulo, fatti, caso = {'A': (A, A.progressi, A.caso), 'B': (B, B.fatti, B.caso), 'C': (C, C.fatti, C.attivo)}[area]
    xs = fatti(uid)
    lezione = next((l for l in modulo.LEZIONI if l.codice not in xs), None)
    d = caso()
    if not lezione or not d:
        return []
    if area == 'A':
        return [] if A.valida(lezione.codice, d, xs)[0] else _parte_a(lezione.codice, d)
    if area == 'B':
        return [] if B.valida(lezione.codice, d, '', xs)[0] else _parte_b(lezione.codice, d)
    return [] if C.valida(uid, lezione.codice)[0] else _parte_c(lezione.codice, uid)


def per_pagina(uid, blueprint, settimana, guida):
    """Ciò che serve alla pagina aperta. Un dato incoerente spegne le luci, non blocca la pagina."""
    area = {'academy_a': 'A', 'academy_b': 'B', 'academy_c': 'C', 'academy_settimana': 'S', 'academy_e': 'E'}.get(blueprint)
    if not area:
        area = 'S' if settimana and settimana.get('n') else (guida or {}).get('parte', 'A') if guida and guida.get('lezione') else None
    if not area:
        return None
    try:
        return gruppi(uid, area, settimana)
    except (ValueError, KeyError, AttributeError, TypeError, IndexError):
        return []
