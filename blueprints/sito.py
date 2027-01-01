"""Pagine per l'ospite, senza accesso al gestionale: prenotazione dal sito, preventivo da accettare, check-in online."""
from datetime import date, timedelta

from flask import Blueprint, abort, flash, g, make_response, redirect, render_template, request, session, url_for
from sqlalchemy.exc import IntegrityError

import hotel as h
import ospite_online as oo
from academy import oggi_lavoro
from models import LinkOspite, PianoTariffario, Prenotazione, SitoPrenotazioni, Spazio, TipoCamera, Utente, db
from testi_sito import TESTI

bp = Blueprint('sito', __name__)


@bp.after_request
def _riservate(r):
    """Indirizzi personali: niente copie in cache, niente motori di ricerca, niente indirizzo passato ad altri siti."""
    r.headers['Referrer-Policy'] = 'no-referrer'
    r.headers['Cache-Control'] = 'no-store'
    r.headers['X-Frame-Options'] = 'DENY'
    if request.endpoint != 'sito.cerca':
        r.headers['X-Robots-Tag'] = 'noindex, nofollow'
    return r


def _apri(modello, token):
    """Trova la riga dal codice segreto in qualunque spazio, poi lavora solo dentro quello spazio."""
    r = modello.query.execution_options(tutti_gli_spazi=True).filter_by(token=token).first()
    sp = db.session.get(Spazio, r.spazio_id) if r else None
    if not sp or sp.scaduto():
        abort(404)
    if sp.tipo != 'azienda':                     # corsi e demo: solo chi è collegato a quello spazio
        u = db.session.get(Utente, session['uid']) if session.get('uid') else None
        if not u or not u.attivo or not (u.gestore or u.spazio_id == sp.id):
            abort(404)
    g.spazio_id, g.spazio = sp.id, sp
    g.allievo = u if sp.tipo == 'formazione' and not u.gestore and u.ruolo == 'admin' else None
    return r


def _lingua():
    v = request.values.get('lang') or ''
    if v not in oo.LINGUE_SITO:
        v = request.accept_languages.best_match(oo.LINGUE_SITO, default='en' if request.accept_languages else 'it')
    return v


def _virgilio():
    """Guida e campi illuminati anche quando l'allievo fa la parte dell'ospite (solo Parte E)."""
    u = g.get('allievo')
    if not u or session.get('academy_parte') != 'E':
        return {}
    from academy_campi import per_pagina
    from academy_parte_e import guida
    e = guida(u.id)
    return {'virgilio': e, 'campi_virgilio': per_pagina(u.id, 'academy_e', None, e)} if e['pronto'] and e['lezione'] else {}


def _pagina(nome, stato=200, **kw):
    lingua = kw.pop('lingua', None) or _lingua()
    s = oo.sito()
    return make_response(render_template(f'sito/{nome}.html', t=TESTI[lingua], lingua=lingua, s=s, simulazione=oo.simulato(), url_incasso=oo.url_incasso(),
                                         hotel={k: h.par(k) for k in ('nome_struttura', 'categoria', 'comune', 'cin', 'ora_checkin', 'ora_checkout')},
                                         condizioni=lambda p: oo.condizioni(p, lingua), **_virgilio(), **kw), stato)


def _csrf():
    from accesso import _csrf_ok
    return _csrf_ok()


def _intero(v, minimo, massimo, default):
    try:
        return max(minimo, min(massimo, int(v)))
    except (TypeError, ValueError):
        return default


def _giorno(v):
    try:
        return date.fromisoformat(v or '')
    except ValueError:
        return None


def _aperto(token):
    s = _apri(SitoPrenotazioni, token)
    if not s.attivo:
        abort(404)
    return s


@bp.get('/prenota/<token>')
def cerca(token):
    _aperto(token)
    lingua, a, oggi = _lingua(), request.args, oggi_lavoro()
    t = TESTI[lingua]
    arrivo, partenza = _giorno(a.get('arrivo')), _giorno(a.get('partenza'))
    adulti, bambini = _intero(a.get('adulti'), 1, 8, 2), _intero(a.get('bambini'), 0, 6, 0)
    righe, errore = None, ''
    if a.get('arrivo') or a.get('partenza'):
        if not arrivo or not partenza or partenza <= arrivo:
            errore = t['err_date']
        elif arrivo < oggi:
            errore = t['err_passata']
        elif (partenza - arrivo).days > 30:
            errore = t['err_lungo']
        else:
            if h.scadi_opzioni():
                db.session.commit()
            righe = oo.offerte(arrivo, partenza, adulti, bambini)
    arrivo = arrivo or oggi + timedelta(days=7)
    partenza = partenza if partenza and partenza > arrivo else arrivo + timedelta(days=2)
    return _pagina('cerca', lingua=lingua, token=token, righe=righe, errore=errore, oggi_d=oggi, notti=(partenza - arrivo).days,
                   d={'arrivo': arrivo.isoformat(), 'partenza': partenza.isoformat(), 'adulti': adulti, 'bambini': bambini})


@bp.route('/prenota/<token>/dati', methods=['GET', 'POST'])
def dati(token):
    _aperto(token)
    f, lingua = request.values, _lingua()
    t = TESTI[lingua]
    scelta = {k: f.get(k, '') for k in ('tipo_id', 'piano_id', 'arrivo', 'partenza', 'adulti', 'bambini')}
    torna = url_for('sito.cerca', token=token, lang=lingua, **{k: scelta[k] for k in ('arrivo', 'partenza', 'adulti', 'bambini')})
    try:
        tipo = TipoCamera.query.filter_by(id=int(scelta['tipo_id'])).first()
        piano = PianoTariffario.query.filter_by(id=int(scelta['piano_id']), attivo=True).first()
        adulti, bambini, canale = int(scelta['adulti']), int(scelta['bambini'] or 0), oo.canale_sito()
        if not tipo or not piano or not canale or bambini < 0:
            raise ValueError
        q = h.preventivo(tipo.id, piano.id, scelta['arrivo'], scelta['partenza'], adulti, bambini, canale_id=canale.id)
        if not oo.vendibile(q) or _giorno(scelta['arrivo']) < oggi_lavoro():
            raise ValueError
    except (ValueError, TypeError, h.Errore):
        flash(t['err_scelta'], 'err')
        return redirect(torna)
    if request.method == 'POST':
        if f.get('sito_web'):                    # campo nascosto: lo riempiono solo i robot
            abort(400)
        d = {k: (f.get(k) or '').strip() for k in ('cognome', 'nome', 'email', 'telefono', 'paese', 'note')}
        d.update(lingua=lingua, marketing=bool(f.get('marketing')), servizi=[int(x) for x in request.form.getlist('servizi') if x.isdigit()])
        errore = ''
        if not _csrf():
            errore = t['err_sessione']
        elif not d['cognome'] or not d['nome'] or '@' not in d['email'] or '.' not in d['email'].split('@')[-1] or ' ' in d['email']:
            errore = t['err_dati']
        elif not f.get('condizioni'):
            errore = t['err_condizioni']
        if not errore:
            try:
                p = oo.prenota(d, tipo.id, piano.id, scelta['arrivo'], scelta['partenza'], adulti, bambini, float(f.get('totale') or 0))
                m = oo.prepara(p, 'conferma')
                db.session.commit()
                if oo.sito().invio_auto and (oo.simulato() or oo.posta_pronta()):
                    oo.invia(m)
                    db.session.commit()
                session['sito_ultima'] = [token, p.id]
                return redirect(url_for('sito.fatto', token=token, lang=lingua))
            except (h.Errore, ValueError, IntegrityError) as e:
                db.session.rollback()
                errore = str(e) if isinstance(e, h.Errore) else t['err_scelta']
        flash(errore, 'err')
        q = h.preventivo(tipo.id, piano.id, scelta['arrivo'], scelta['partenza'], adulti, bambini, canale_id=canale.id)
    return _pagina('dati', lingua=lingua, token=token, q=q, tipo=tipo, piano=piano, scelta=scelta, torna=torna, f=f,
                   servizi=oo.servizi_proposti(q['n_notti'], adulti + bambini, lingua), presi=request.form.getlist('servizi'),
                   dal=_giorno(scelta['arrivo']), al=_giorno(scelta['partenza']))


@bp.route('/prenota/<token>/fatto', methods=['GET', 'POST'])
def fatto(token):
    _aperto(token)
    ultima = session.get('sito_ultima') or [None, None]
    p = Prenotazione.query.filter_by(id=ultima[1]).first() if ultima[0] == token else None
    if not p:
        abort(404)
    if request.method == 'POST':
        _paga_prova(p)
        return redirect(url_for('sito.fatto', token=token, lang=_lingua()))
    from models import ServizioRichiesto
    return _pagina('fatto', token=token, p=p, richiesti=ServizioRichiesto.query.filter_by(prenotazione_id=p.id).all())


def _paga_prova(p):
    try:
        if not _csrf():
            raise h.Errore(TESTI[_lingua()]['err_sessione'])
        oo.paga_prova(p)
        db.session.commit()
    except h.Errore as e:
        db.session.rollback()
        flash(str(e), 'err')


def _personale(token, tipo):
    r = _apri(LinkOspite, token)
    if r.tipo != tipo:
        abort(404)
    p = Prenotazione.query.filter_by(id=r.prenotazione_id).first()
    if not p:
        abort(404)
    lingua = request.values.get('lang')
    return r, p, lingua if lingua in oo.LINGUE_SITO else (p.ospite.lingua if p.ospite.lingua in oo.LINGUE_SITO else oo.lingua_di(p))


@bp.route('/preventivo/<token>', methods=['GET', 'POST'])
def preventivo(token):
    r, p, lingua = _personale(token, 'preventivo')
    t = TESTI[lingua]
    scaduto = p.stato == 'preventivo' and (r.scade < oggi_lavoro() or p.arrivo < oggi_lavoro())
    if request.method == 'POST' and request.form.get('paga'):
        _paga_prova(p)
        return redirect(url_for('sito.preventivo', token=token, lang=lingua))
    if request.method == 'POST':
        try:
            if not _csrf():
                raise h.Errore(t['err_sessione'])
            if scaduto:
                raise h.Errore(t['prev_scaduto'])
            if not request.form.get('condizioni'):
                raise h.Errore(t['err_condizioni'])
            oo.accetta_preventivo(p)
            oo.prepara(p, 'conferma')
            db.session.commit()
        except h.Errore as e:
            db.session.rollback()
            flash(str(e), 'err')
        return redirect(url_for('sito.preventivo', token=token, lang=lingua))
    return _pagina('preventivo', lingua=lingua, token=token, p=p, r=r, scaduto=scaduto)


@bp.route('/checkin/<token>', methods=['GET', 'POST'])
def checkin(token):
    r, p, lingua = _personale(token, 'checkin')
    t = TESTI[lingua]
    aperto = oo.checkin_aperto(p) and r.scade >= oggi_lavoro()
    errori, f = [], request.form
    if request.method == 'POST':
        try:
            if not aperto:
                raise h.Errore(t['ci_chiuso'])
            if not _csrf():
                raise h.Errore(t['err_sessione'])
            persone, errori = oo.leggi_persone(f, p.persone)
            if errori:
                raise h.Errore(t['ci_errori'])
            oo.ricevi_checkin(p, persone, f.get('ora_arrivo') or '', (f.get('note') or '').strip())
            db.session.commit()
            return redirect(url_for('sito.checkin', token=token, lang=lingua, ok=1))
        except h.Errore as e:
            db.session.rollback()
            flash(str(e), 'err')
    from models import CheckinOnline
    inviato = CheckinOnline.query.filter_by(prenotazione_id=p.id, stato='ricevuto').first()
    return _pagina('checkin', lingua=lingua, token=token, p=p, aperto=aperto, f=f, mancanti=dict(errori), inviato=inviato,
                   documenti=oo.DOCUMENTI, rifai=bool(request.args.get('rifai')) or bool(errori))
