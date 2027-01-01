"""Lato struttura: pagina di prenotazione, messaggi agli ospiti e check-in online ricevuti."""
from urllib.parse import quote

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError

import hotel as h
import ospite_online as oo
from models import CheckinOnline, IncassoOnline, MessaggioOspite, ModelloMessaggio, Prenotazione, SitoPrenotazioni, db

bp = Blueprint('messaggi', __name__)


def _controlla(direzione=False):
    from accesso import _csrf_ok
    if direzione and g.utente.ruolo not in ('admin', 'revenue'):
        abort(403)
    if request.method == 'POST' and not _csrf_ok():
        abort(400, 'Sessione scaduta: ricarica la pagina e riprova.')


@bp.get('/ospite-online')
def pagina():
    if oo.pulizia():
        db.session.commit()
    ricevuti = [(r, Prenotazione.query.filter_by(id=r.prenotazione_id).first()) for r in CheckinOnline.query.filter_by(stato='ricevuto').order_by(CheckinOnline.ricevuto_il).all()]
    return render_template('messaggi/pagina.html', da_preparare=oo.da_preparare(), ricevuti=ricevuti, EVENTI=oo.EVENTI, STATI_M=oo.STATI_MESSAGGIO,
                           pronti=MessaggioOspite.query.filter(MessaggioOspite.stato.in_(('pronto', 'errore'))).order_by(MessaggioOspite.id).all(),
                           inviati=MessaggioOspite.query.filter(MessaggioOspite.stato.in_(('inviato', 'simulato', 'a_mano'))).order_by(MessaggioOspite.inviato_il.desc()).limit(30).all(),
                           simulato=oo.simulato(), posta=oo.posta_pronta(), sito=oo.sito(), direzione=g.utente.ruolo in ('admin', 'revenue'))


@bp.post('/ospite-online/prepara-oggi')
def prepara_oggi():
    _controlla()
    n = 0
    for p, e in oo.da_preparare():
        oo.prepara(p, e)
        n += 1
    db.session.commit()
    flash(f'{n} messaggi preparati: rileggili e inviali.' if n else 'Nessun messaggio da preparare oggi.', 'ok')
    return redirect(url_for('messaggi.pagina'))


@bp.post('/ospite-online/prenotazione/<int:pid>')
def dalla_scheda(pid):
    """Azioni dal riquadro «Ospite online» della scheda."""
    _controlla()
    p = Prenotazione.query.filter_by(id=pid).first_or_404()
    az = request.form.get('azione')
    try:
        if az == 'registra':
            n = oo.registra_checkin(p)
            db.session.commit()
            flash(f'{n} alloggiati registrati. Controlla i documenti e poi fai il check-in.', 'ok')
        elif (az or '').startswith('servizio-') and az[9:].isdigit():
            r = oo.metti_in_conto(p, int(az[9:]))
            db.session.commit()
            flash(f'{r.nome} messo in conto.', 'ok')
        elif az == 'link':
            if not oo.checkin_aperto(p):
                raise h.Errore('Il check-in online serve solo per prenotazioni confermate senza alloggiati')
            oo.link(p, 'checkin')
            db.session.commit()
            flash('Link per il check-in online creato.', 'ok')
        else:
            m = oo.prepara(p, az)
            db.session.commit()
            return redirect(url_for('messaggi.messaggio', mid=m.id))
    except (h.Errore, IntegrityError) as e:
        db.session.rollback()
        flash(str(e) if isinstance(e, h.Errore) else 'Messaggio già preparato: ricarica la pagina.', 'err')
    return redirect(url_for('front.scheda', pid=pid) + '#online')


@bp.route('/ospite-online/messaggio/<int:mid>', methods=['GET', 'POST'])
def messaggio(mid):
    _controlla()
    m = MessaggioOspite.query.filter_by(id=mid).first_or_404()
    if request.method == 'POST':
        az = request.form.get('azione')
        try:
            h.blocca_spazio()
            db.session.refresh(m)
            if m.stato not in ('pronto', 'errore'):
                raise h.Errore('Messaggio già inviato: non si modifica più')
            ogg, testo = ' '.join((request.form.get('oggetto') or '').split()), (request.form.get('testo') or '').strip()
            if not ogg or not testo:
                raise h.Errore('Oggetto e testo sono obbligatori')
            m.oggetto, m.testo = ogg[:200], testo.replace('\r\n', '\n')[:8000]
            if az == 'invia':
                # Prima si salva, poi si spedisce: se la posta si ferma il testo non si perde.
                db.session.commit()
                stato = oo.invia(m)
                db.session.commit()
                flash({'inviato': 'Messaggio inviato.', 'simulato': 'Invio simulato: nessuna email è partita.',
                       'errore': 'La posta non ha accettato il messaggio: riprova o invialo a mano.'}[stato], 'err' if stato == 'errore' else 'ok')
            elif az == 'a_mano':
                from datetime import datetime
                m.stato, m.inviato_il = 'a_mano', datetime.utcnow()
                db.session.commit()
                flash('Segnato come inviato a mano.', 'ok')
            else:
                db.session.commit()
                flash('Testo salvato.', 'ok')
        except h.Errore as e:
            db.session.rollback()
            flash(str(e), 'err')
        return redirect(url_for('messaggi.messaggio', mid=mid))
    mailto = f'mailto:{quote(m.destinatario)}?subject={quote(m.oggetto)}&body={quote(m.testo)}' if m.destinatario and not oo.simulato() else ''
    return render_template('messaggi/messaggio.html', m=m, p=m.prenotazione, EVENTI=oo.EVENTI, STATI_M=oo.STATI_MESSAGGIO, mailto=mailto,
                           simulato=oo.simulato(), posta=oo.posta_pronta(), aperto=m.stato in ('pronto', 'errore'))


@bp.route('/ospite-online/impostazioni', methods=['GET', 'POST'])
def impostazioni():
    _controlla(direzione=True)
    if request.method == 'POST':
        f = request.form
        try:
            if f.get('azione') == 'modello':
                e, lin = f.get('evento'), f.get('lingua')
                if e not in oo.EVENTI or lin not in oo.LINGUE:
                    abort(400)
                m = ModelloMessaggio.query.filter_by(evento=e, lingua=lin).first()
                if f.get('ripristina'):
                    if m:
                        db.session.delete(m)
                else:
                    ogg, testo = ' '.join((f.get('oggetto') or '').split()), (f.get('testo') or '').strip().replace('\r\n', '\n')
                    if not ogg or not testo:
                        raise h.Errore('Oggetto e testo sono obbligatori')
                    if e in ('preventivo', 'pre_arrivo') and '{link}' not in testo:
                        raise h.Errore('In questo messaggio lascia {link}: senza, l’ospite non può rispondere')
                    m = m or ModelloMessaggio(evento=e, lingua=lin)
                    m.oggetto, m.testo = ogg[:200], testo[:8000]
                    db.session.add(m)
            else:
                s = oo.sito(crea=True)
                for k, n in (('descrizione', 600), ('indirizzo', 200), ('telefono', 40), ('email', 200), ('url_privacy', 300), ('istruzioni_caparra', 500)):
                    setattr(s, k, (f.get(k) or '').strip()[:n])
                if s.url_privacy and not s.url_privacy.startswith('https://'):
                    raise h.Errore('L’indirizzo dell’informativa deve iniziare con https://')
                inc = IncassoOnline.query.first() or IncassoOnline()
                inc.url = (f.get('url_incasso') or '').strip()[:500]
                if inc.url and (not inc.url.startswith('https://') or ' ' in inc.url):
                    raise h.Errore('L’indirizzo per il pagamento deve iniziare con https://')
                db.session.add(inc)
                attivo = bool(f.get('attivo'))
                if attivo and not oo.canale_sito():
                    raise h.Errore('Serve un canale di tipo Diretto attivo: crealo in Struttura → Canali')
                if attivo and not oo.simulato() and not (s.url_privacy and s.email):
                    raise h.Errore('Prima di accendere la pagina indica email della struttura e informativa privacy')
                s.attivo, s.invio_auto = attivo, bool(f.get('invio_auto'))
            db.session.commit()
            flash('Salvato', 'ok')
        except h.Errore as e:
            db.session.rollback()
            flash(str(e), 'err')
        return redirect(url_for('messaggi.impostazioni'))
    s = oo.sito() or SitoPrenotazioni(token='', attivo=False, invio_auto=False)
    inc = IncassoOnline.query.first()
    return render_template('messaggi/impostazioni.html', s=s, url_incasso=inc.url if inc else '', url=oo.indirizzo('sito.cerca', token=s.token) if s.token else '', simulato=oo.simulato(),
                           EVENTI=oo.EVENTI, LINGUE=oo.LINGUE, modello=oo.modello, SEGNAPOSTO=oo.SEGNAPOSTO)
