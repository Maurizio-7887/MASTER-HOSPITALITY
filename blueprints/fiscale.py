"""Pagine per hotel veri: fatture elettroniche e collegamento con la Questura. Nei corsi non esistono: lì c'è il laboratorio."""
import json
from datetime import date, timedelta

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError

import alloggiati_web as aw
import fatture as ft
import hotel as h
import ospite_online as oo
from academy import oggi_lavoro
from models import DatiFattura, FatturaHotel, Prenotazione, SchedinaInviata, TabellaAlloggiati, db

bp = Blueprint('fiscale', __name__)


@bp.before_request
def _accesso():
    if not ft.attive() and not (request.endpoint == 'fiscale.questura' and oo.simulato()):
        abort(404)
    if g.utente.ruolo not in ('admin', 'revenue', 'reception'):
        abort(403)
    if request.method == 'POST':
        from accesso import _csrf_ok
        if not _csrf_ok():
            abort(400, 'Sessione scaduta: ricarica la pagina e riprova.')


@bp.route('/fatture', methods=['GET', 'POST'])
def elenco():
    if request.method == 'POST':
        if g.utente.ruolo != 'admin':
            abort(403)
        try:
            h.blocca_spazio()
            ft.salva_dati(request.form)
            db.session.commit()
            flash('Dati fiscali salvati', 'ok')
        except (h.Errore, ValueError) as e:
            db.session.rollback()
            flash(str(e) if isinstance(e, h.Errore) else 'Controlla i dati inseriti', 'err')
        return redirect(url_for('fiscale.elenco'))
    oggi = oggi_lavoro()
    partite = Prenotazione.query.filter(Prenotazione.stato == 'partita', Prenotazione.partenza >= oggi - timedelta(days=30)).order_by(Prenotazione.partenza.desc()).limit(100).all()
    return render_template('fiscale/elenco.html', dati=DatiFattura.query.first(), STATI=ft.STATI, direzione=g.utente.ruolo == 'admin',
                           righe=FatturaHotel.query.order_by(FatturaHotel.id.desc()).limit(200).all(), da_fare=[p for p in partite if not ft.in_vigore(p.id)])


@bp.route('/fatture/prenotazione/<int:pid>', methods=['GET', 'POST'])
def nuova(pid):
    p = Prenotazione.query.filter_by(id=pid).first_or_404()
    if f := ft.in_vigore(pid):
        return redirect(url_for('fiscale.fattura', fid=f.id))
    if request.method == 'POST':
        try:
            if not request.form.get('conferma'):
                raise h.Errore('Conferma di aver controllato i dati')
            f = ft.emetti(p, ft.leggi_cliente(request.form), bool(request.form.get('bollo')))
            db.session.commit()
            flash(f'Fattura {f.sigla} pronta: scarica il file e caricalo sul portale del tuo intermediario.', 'ok')
            return redirect(url_for('fiscale.fattura', fid=f.id))
        except (h.Errore, IntegrityError) as e:
            db.session.rollback()
            flash(str(e) if isinstance(e, h.Errore) else 'Numero già usato da un’altra richiesta: riprova', 'err')
    try:
        conto, errore = ft.calcola(p), ''
    except h.Errore as e:
        conto, errore = None, str(e)
    scartata = FatturaHotel.query.filter_by(prenotazione_id=pid, tipo='TD01', stato='scartata').first()
    precedente = json.loads(scartata.dati)['cliente'] if scartata else {}
    v = request.form if request.method == 'POST' else {**{'nome': p.ospite.nome, 'cognome': p.ospite.cognome, 'nazione': 'IT', 'tipo': 'privato'}, **precedente}
    return render_template('fiscale/nuova.html', p=p, c=conto, errore=errore, v=v, dati=DatiFattura.query.first(), scartata=scartata)


@bp.route('/fatture/<int:fid>', methods=['GET', 'POST'])
def fattura(fid):
    f = FatturaHotel.query.filter_by(id=fid).first_or_404()
    if request.method == 'POST':
        try:
            if request.form.get('azione') == 'storna':
                n = ft.nota_credito(f)
                db.session.commit()
                flash(f'Nota di credito {n.sigla} pronta da scaricare e caricare.', 'ok')
                return redirect(url_for('fiscale.fattura', fid=n.id))
            ft.cambia_stato(f, request.form.get('azione'))
            db.session.commit()
            flash('Stato aggiornato', 'ok')
        except (h.Errore, IntegrityError) as e:
            db.session.rollback()
            flash(str(e) if isinstance(e, h.Errore) else 'Operazione già fatta: ricarica la pagina', 'err')
        return redirect(url_for('fiscale.fattura', fid=fid))
    if request.args.get('formato') == 'xml':
        return Response(f.xml, mimetype='application/xml', headers={'Content-Disposition': f'attachment; filename="{ft.nome_file(f)}"'})
    return render_template('fiscale/fattura.html', f=f, d=json.loads(f.dati), nome=ft.nome_file(f), STATI=ft.STATI, passaggi=ft.PASSAGGI[f.stato],
                           nota=FatturaHotel.query.filter_by(storna_id=f.id).first(), originale=FatturaHotel.query.filter_by(id=f.storna_id).first() if f.storna_id else None)


@bp.route('/questura', methods=['GET', 'POST'])
def questura():
    oggi = oggi_lavoro()
    try:
        giorno = date.fromisoformat(request.values.get('data') or oggi.isoformat())
    except ValueError:
        giorno = oggi
    esiti, inviato = None, False
    if request.method == 'POST':
        cred = {k: (request.form.get(k) or '').strip() for k in ('utente', 'password', 'wskey')}
        az = request.form.get('azione')
        try:
            if az in ('controlla', 'invia'):
                if az == 'invia' and not request.form.get('conferma'):
                    raise h.Errore('Spunta la conferma: l’invio alla Questura è una comunicazione ufficiale')
                esiti, inviato = aw.trasmetti(giorno, cred, invio=az == 'invia')
                if az == 'invia' and not inviato:
                    flash('Ci sono schedine da correggere: non è stato inviato niente.', 'err')
            elif az == 'ricevuta' and oo.simulato():
                import questura_prova
                questura_prova.token(cred)
                return Response(questura_prova.ricevuta(giorno, SchedinaInviata.query.filter_by(giorno=giorno, stato='acquisita').count()), mimetype='text/plain',
                                headers={'Content-Disposition': f'attachment; filename="ricevuta_PROVA_{giorno}.txt"'})
            elif az == 'ricevuta':
                return Response(aw.ricevuta(giorno, cred), mimetype='application/pdf',
                                headers={'Content-Disposition': f'attachment; filename="ricevuta_alloggiati_{giorno}.pdf"', 'Cache-Control': 'no-store'})
            elif az == 'tabelle':
                aw.aggiorna_tabelle(cred)
                flash('Tabelle ufficiali aggiornate', 'ok')
            elif az == 'converti':
                h.blocca_spazio()
                n, mancano = aw.converti(giorno)
                flash(f'{n} voci convertite in codici.' + (f' Non trovati o dubbi: {", ".join(mancano)}.' if mancano else ''), 'err' if mancano else 'ok')
            elif az in ('acquisite', 'da_rimandare'):
                n = aw.risolvi_incerte(giorno, az == 'acquisite')
                flash(f'{n} schedine sistemate', 'ok')
            db.session.commit()
        except h.Errore as e:
            db.session.rollback()
            flash(str(e), 'err')
        if esiti is None:
            return redirect(url_for('fiscale.questura', data=giorno))
    from adempimenti_lab import schedine
    pren, errori = aw.pronte(giorno)
    righe, _ = schedine(pren, giorno)
    from questura_prova import CREDENZIALI
    fatte = SchedinaInviata.query.filter_by(giorno=giorno).all()
    r = Response(render_template('fiscale/questura.html', giorno=giorno, prova=oo.simulato(), credenziali=CREDENZIALI, pren=pren, errori=errori, n=len(righe), a_meta=aw.a_meta(giorno), esiti=esiti, inviato=inviato,
                                 acquisite=sum(x.stato == 'acquisita' for x in fatte), incerte=sum(x.stato == 'incerta' for x in fatte),
                                 tabelle=TabellaAlloggiati.query.filter_by(tipo='Luoghi').first()))
    r.headers['Cache-Control'] = 'no-store'
    return r
