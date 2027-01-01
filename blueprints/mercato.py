"""Prezzi dei concorrenti, servizi extra del sito e calendari dei portali: pagine della direzione e calendario pubblico."""
from datetime import date, timedelta

from flask import Blueprint, Response, abort, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError

import calendari as cal
import concorrenti as co
import hotel as h
import ospite_online as oo
from academy import oggi_lavoro
from models import REP_ADDEBITO, CalendarioPortale, Canale, Concorrente, ServizioExtra, TipoCamera, db

bp = Blueprint('mercato', __name__)


@bp.before_request
def _accesso():
    if request.endpoint == 'mercato.ics':
        return
    if g.utente.ruolo not in ('admin', 'revenue'):
        abort(403)
    if request.method == 'POST':
        from accesso import _csrf_ok
        if not _csrf_ok():
            abort(400, 'Sessione scaduta: ricarica la pagina e riprova.')


def _salva(azione, torna):
    """Esegue, salva e torna alla pagina: un errore annulla tutto."""
    try:
        h.blocca_spazio()
        msg = azione()
        db.session.commit()
        flash(msg, 'ok')
    except h.Errore as e:
        db.session.rollback()
        flash(str(e), 'err')
    except (ValueError, TypeError, KeyError, IntegrityError):
        db.session.rollback()
        flash('Controlla i dati inseriti', 'err')
    return redirect(torna)


@bp.route('/concorrenti', methods=['GET', 'POST'])
def concorrenti():
    try:
        da = date.fromisoformat(request.values.get('da') or '')
    except ValueError:
        da = oggi_lavoro()
    tipo_id = request.values.get('tipo_id', type=int)
    if request.method == 'POST':
        f = request.form

        def fai():
            az = f.get('azione')
            if az == 'aggiungi':
                co.aggiungi(f.get('nome'))
                return 'Concorrente aggiunto'
            if az == 'elimina':
                c = Concorrente.query.filter_by(id=int(f['id'])).first_or_404()
                from models import PrezzoConcorrente
                for x in PrezzoConcorrente.query.filter_by(concorrente_id=c.id).all():
                    db.session.delete(x)
                db.session.flush()
                db.session.delete(c)
                return 'Concorrente eliminato'
            if az == 'importa':
                return f'{co.importa(f.get("testo"))} prezzi importati'
            if az == 'esempio':
                if not oo.simulato():
                    raise h.Errore('I dati inventati si usano solo nel corso')
                co.esempio()
                return 'Caricati tre hotel inventati con 28 giorni di prezzi'
            n, elenco = 0, {c.id: c for c in Concorrente.query.all()}
            for k, v in f.items():
                if k.startswith('p_'):
                    _, cid, d = k.split('_')
                    if int(cid) in elenco and v.strip() != f.get('v' + k[1:], '').strip():
                        co.scrivi(elenco[int(cid)], date.fromisoformat(d), v)
                        n += 1
            return 'Un prezzo aggiornato' if n == 1 else f'{n} prezzi aggiornati'
        return _salva(fai, url_for('mercato.concorrenti', da=da, tipo_id=tipo_id))
    return render_template('mercato/concorrenti.html', t=co.tabella(da, 14, tipo_id), da=da, prima=da - timedelta(days=14), dopo=da + timedelta(days=14),
                           tipi=TipoCamera.query.order_by(TipoCamera.ordine, TipoCamera.id).all(), simulato=oo.simulato(),
                           GIORNI=['lun', 'mar', 'mer', 'gio', 'ven', 'sab', 'dom'])


@bp.route('/servizi-extra', methods=['GET', 'POST'])
def servizi():
    if request.method == 'POST':
        f = request.form

        def fai():
            s = ServizioExtra.query.filter_by(id=int(f['id'])).first_or_404() if f.get('id') else ServizioExtra()
            if f.get('azione') == 'elimina':
                db.session.delete(s)
                return 'Servizio eliminato'
            s.nome, s.nome_en = ' '.join((f.get('nome') or '').split())[:80], ' '.join((f.get('nome_en') or '').split())[:80]
            if not s.nome or f['unita'] not in oo.UNITA or f['reparto'] not in REP_ADDEBITO:
                raise h.Errore('Scrivi il nome del servizio')
            s.unita, s.reparto, s.attivo = f['unita'], f['reparto'], bool(f.get('attivo'))
            s.prezzo = round(h.numero(f['prezzo'].replace(',', '.'), 'Prezzo', 0.01, 10000), 2)
            s.costo = round(h.numero((f.get('costo') or '0').replace(',', '.'), 'Costo', 0, 10000), 2)
            s.iva_pct = h.numero(f['iva_pct'].replace(',', '.'), 'IVA', 0, 100)
            db.session.add(s)
            return 'Servizio salvato'
        return _salva(fai, url_for('mercato.servizi'))
    return render_template('mercato/servizi.html', righe=ServizioExtra.query.order_by(ServizioExtra.id).all(), UNITA=oo.UNITA, REPARTI=REP_ADDEBITO)


@bp.route('/calendari', methods=['GET', 'POST'])
def calendari():
    if request.method == 'POST':
        f = request.form

        def fai():
            az = f.get('azione')
            if az == 'crea':
                c = Canale.query.filter_by(id=int(f['canale_id']), tipo='ota').first()
                t = TipoCamera.query.filter_by(id=int(f['tipo_id'])).first()
                if not c or not t:
                    raise h.Errore('Scegli portale e tipologia')
                if CalendarioPortale.query.filter_by(canale_id=c.id, tipo_id=t.id).first():
                    raise h.Errore('Questo calendario c’è già')
                cal.crea(c, t)
                return 'Calendario creato'
            x = CalendarioPortale.query.filter_by(id=int(f['id'])).first_or_404()
            if az == 'elimina':
                db.session.delete(x)
                return 'Calendario scollegato. Le prenotazioni già arrivate restano.'
            if az == 'salva':
                x.url = cal.controlla_url(f['url']) if f.get('url', '').strip() else ''
                x.chiuse_come_prenotazioni = bool(f.get('chiuse'))
                return 'Salvato'
            if az == 'prova':
                if not oo.simulato():
                    raise h.Errore('Il calendario di prova esiste solo nei corsi')
                cal.importa(x, cal.prova(x))
                return f'Calendario di prova letto: {x.esito}'
            if az == 'file':
                up = request.files.get('file')
                dati = up.read(cal.MAX_BYTE + 1) if up else b''
                if not dati or len(dati) > cal.MAX_BYTE:
                    raise h.Errore('Scegli un file .ics (massimo 1 MB)')
                cal.importa(x, dati.decode('utf-8', 'replace'))
            else:
                cal.importa(x, cal.scarica(x))
            return f'Calendario letto: {x.esito}'
        return _salva(fai, url_for('mercato.calendari'))
    return render_template('mercato/calendari.html', righe=[(x, oo.indirizzo('mercato.ics', token=x.token)) for x in CalendarioPortale.query.order_by(CalendarioPortale.id).all()],
                           canali=Canale.query.filter_by(tipo='ota', attivo=True).all(), tipi=TipoCamera.query.order_by(TipoCamera.ordine).all(), simulato=oo.simulato())


@bp.get('/calendario/<token>.ics')
def ics(token):
    from blueprints.sito import _apri
    x = _apri(CalendarioPortale, token)
    return Response(cal.esporta(x), mimetype='text/calendar', headers={'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex'})
