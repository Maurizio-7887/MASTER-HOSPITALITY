"""H2 — quadratura cassa LAB; usa i pagamenti esistenti, non li modifica."""
from academy import oggi_lavoro, istante_lavoro, academy_attiva, avanza_giornata
from datetime import date, datetime
from decimal import Decimal
import json
import re
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from flask import abort, flash, g, redirect, render_template, request, url_for
from accesso import _csrf_ok
from fiscale_avanzato import centesimi
from hotel import blocca_spazio
from fotografia_giornata import fotografia
from models import (db, METODI, Pagamento, ChiusuraGiornataLab, TurnoCassaLab,
                    RettificaCassaLab, EvidenzaAvanzataLab)
from vita_hotel import in_sospeso


def importo(valore, negativo=False):
    v = centesimi(str(valore).replace(',', '.'))
    if abs(v) > Decimal('10000000') or (not negativo and v < 0):
        raise ValueError('Importo fuori limite.')
    return v


def totali_metodi(giorno):
    out = {k: Decimal('0.00') for k in METODI}
    for p in Pagamento.query.filter_by(data=giorno).all():
        out[p.metodo if p.metodo in out else 'altro'] += centesimi(p.importo)
    from models import MovimentoPosLab
    for p in MovimentoPosLab.query.filter_by(giorno=giorno).all():
        out[p.metodo if p.metodo in out else 'altro'] += centesimi(p.importo)
    return out


def _evidenza(blocco):
    return EvidenzaAvanzataLab.query.filter_by(utente_id=g.utente.id, blocco=blocco).first()


def pagina():
    if g.spazio.tipo not in ('formazione', 'demo'):
        abort(403)
    try:
        giorno = date.fromisoformat(request.values.get('giorno', oggi_lavoro().isoformat()))
        if giorno > oggi_lavoro():
            raise ValueError()
    except ValueError:
        abort(400, 'Scegli una data non futura.')
    if request.method == 'POST':
        if not _csrf_ok() or g.utente.gestore:
            abort(403)
        if not academy_attiva() and not _evidenza('H1'):
            abort(403, 'Completa prima H1 nel laboratorio avanzato.')
        blocca_spazio()
    turno = TurnoCassaLab.query.filter_by(giorno=giorno).first()
    precedente = ChiusuraGiornataLab.query.filter_by(giorno=giorno).first()
    totali = totali_metodi(giorno)
    if request.method == 'POST':
        try:
            azione = request.form.get('azione')
            if academy_attiva() and azione in ('apri', 'chiudi') and (
                    request.form.get('giorno') != oggi_lavoro().isoformat() or precedente):
                raise ValueError('Puoi aprire o chiudere solo la giornata di lavoro corrente.')
            motivo = request.form.get('motivo', '').strip()
            if len(motivo) > 240:
                raise ValueError('Motivazione troppo lunga.')
            if azione == 'apri':
                if turno:
                    raise ValueError('Turno già aperto o chiuso: nessuna seconda apertura.')
                db.session.add(TurnoCassaLab(giorno=giorno, fondo=importo(request.form.get('fondo')), aperto_da=g.utente.id))
            elif azione == 'chiudi':
                from academy_parte_a import chiusura_consentita, giornata_parte_a
                if not chiusura_consentita(g.utente.id, giorno):
                    raise ValueError('Completa le verifiche Academy A01–A11 prima di chiudere la giornata.')
                from academy_settimana import chiusura_bloccata, giorno_della_settimana
                if blocco := chiusura_bloccata(giorno):
                    raise ValueError(blocco)
                if not turno or turno.snapshot:
                    raise ValueError('Apri prima il turno; una chiusura archiviata non si modifica.')
                if not precedente and any(in_sospeso(giorno, True)):
                    raise ValueError('Completa prima gli arrivi e le partenze sospesi nella pagina Oggi.')
                contato = importo(request.form.get('contato'))
                atteso = turno.fondo + totali['contanti']
                scarto = contato - atteso
                if giornata_parte_a(giorno) and scarto:
                    raise ValueError('A12 richiede scarto zero: riconta i contanti. La giornata resta aperta.')
                if scarto and giorno_della_settimana(giorno):
                    raise ValueError('I contanti non quadrano: riconta. Devono essere fondo più incassi in contanti. Il turno resta aperto.')
                if scarto and not motivo:
                    raise ValueError('Motiva lo scostamento tra contanti contati e fondo atteso.')
                snap = dict(giorno=str(giorno), fondo=str(turno.fondo), metodi={k:str(v) for k,v in totali.items()},
                            incassi=str(sum(totali.values())), atteso=str(atteso), contato=str(contato),
                            scarto=str(scarto), motivo=motivo, chiuso_da=g.utente.id,
                            chiusura_precedente=bool(precedente))
                snap["giornata"] = fotografia(giorno, totali)
                turno.snapshot = json.dumps(snap, ensure_ascii=False)
                turno.chiuso_il = istante_lavoro(giorno)
                if not precedente:
                    db.session.add(ChiusuraGiornataLab(giorno=giorno, snapshot=json.dumps({**snap['giornata'], 'cassa_lab': snap}, ensure_ascii=False)))
                    avanza_giornata(giorno)
            elif azione == 'rettifica':
                if not turno or not turno.snapshot:
                    raise ValueError('Prima chiudi il turno.')
                token = request.form.get('token', '')
                if not re.fullmatch(r'[0-9a-f]{32}', token):
                    raise ValueError('Modulo scaduto, ricarica la pagina.')
                if RettificaCassaLab.query.filter_by(token=token).first():
                    return redirect(url_for('laboratorio_avanzato.cassa', giorno=giorno))
                metodo = request.form.get('metodo')
                valore = importo(request.form.get('importo'), negativo=True)
                if metodo not in METODI or not valore or not motivo:
                    raise ValueError('Indica metodo, importo con segno e motivazione.')
                db.session.add(RettificaCassaLab(turno_id=turno.id, token=token, metodo=metodo,
                                               importo=valore, motivo=motivo, utente_id=g.utente.id))
            elif azione == 'verifica':
                if not turno or not turno.snapshot:
                    raise ValueError('Chiudi il turno e reconcilia i contanti prima di verificare.')
                snap = json.loads(turno.snapshot)
                if importo(request.form.get('risposta'), negativo=True) != Decimal(snap['scarto']):
                    raise ValueError('Scarto = contanti contati meno fondo iniziale e incassi netti in contanti.')
                if not _evidenza('H2'):
                    db.session.add(EvidenzaAvanzataLab(utente_id=g.utente.id, blocco='H2', evidenza=json.dumps({
                        'utente':g.utente.username, 'giorno':str(giorno), 'scarto':snap['scarto'], 'turno':turno.id
                    })))
            else:
                abort(400)
            db.session.commit()
            flash('Operazione LAB registrata. Nessun movimento reale.', 'ok')
            if azione == 'chiudi':
                from academy_settimana import giorno_della_settimana
                if giorno_della_settimana(giorno):
                    return redirect(url_for('academy_settimana.pagina'))
        except IntegrityError:
            db.session.rollback()
            flash('Giornata o turno già registrati.', 'err')
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), 'err')
        return redirect(url_for('laboratorio_avanzato.cassa', giorno=giorno))
    snap = json.loads(turno.snapshot) if turno and turno.snapshot else None
    rettifiche = RettificaCassaLab.query.filter_by(turno_id=turno.id).order_by(RettificaCassaLab.id).all() if snap else []
    aggiornati = {k:Decimal(v) for k,v in snap['metodi'].items()} if snap else totali.copy()
    for r in rettifiche:
        aggiornati[r.metodo] += r.importo
    return render_template('adempimenti/cassa.html', giorno=giorno, turno=turno, snap=snap, totali=totali,
                           metodi=METODI, precedente=precedente, rettifiche=rettifiche, aggiornati=aggiornati,
                           token=uuid4().hex, abilitato=(academy_attiva() or bool(_evidenza('H1'))) and not g.utente.gestore,
                           completato=bool(_evidenza('H2')))
