"""Gestione della piattaforma (solo per il gestore): spazi di lavoro dei clienti e degli allievi,
scadenze degli abbonamenti, classi dei corsi. Esportazione dei dati per l'amministratore di ogni spazio."""
import csv
import io
import secrets
import zipfile
from datetime import date, datetime, timedelta

from flask import Blueprint, Response, abort, flash, g, jsonify, redirect, render_template, request, session, url_for
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from models import Prenotazione, Spazio, Utente, db
from spazi import nello_spazio
from academy import SCENARI

bp = Blueprint('piattaforma', __name__)

TIPI = {'azienda': 'Azienda cliente', 'formazione': 'Allievo / formazione', 'demo': 'Dimostrazione'}
DATI = {'vuoto': 'Struttura da configurare (piani tariffari e canali di base)', 'demo': 'Hotel dimostrativo (Hotel Le Logge, Firenze)',
        'corso': 'Base del corso di hotel management', **SCENARI}


def password_casuale():
    alfabeto = 'abcdefghjkmnpqrstuvwxyz23456789'
    return '-'.join(''.join(secrets.choice(alfabeto) for _ in range(4)) for _ in range(3))


def _csrf():
    from accesso import _csrf_ok
    if not _csrf_ok():
        flash('Sessione scaduta: riprova', 'err')
        return False
    return True


def crea_spazio(nome, tipo='azienda', scadenza=None, email='', dati='vuoto', admin=None):
    """Crea uno spazio con il suo amministratore. admin = (nome, username, password). Ritorna lo spazio."""
    from accesso import _valida
    if admin:
        err = _valida(admin[1], admin[2])
        if err:
            raise ValueError(err)
    if dati in SCENARI and (tipo != 'formazione' or email):
        raise ValueError('Per Academy scegli formazione e lascia vuota l’email: solo dati sintetici.')
    sp = Spazio(nome=nome.strip()[:120] or 'Nuovo spazio', tipo=tipo if tipo in TIPI else 'azienda', scadenza=scadenza,
                email=(email or '').strip()[:200])
    db.session.add(sp)
    db.session.flush()
    if admin:
        db.session.add(Utente(nome=admin[0].strip()[:120] or admin[1], username=admin[1].strip()[:60], ruolo='admin',
                              password_hash=generate_password_hash(admin[2]), spazio_id=sp.id))
    if dati not in SCENARI:
        db.session.commit()
    with nello_spazio(sp.id):
        if dati in SCENARI:
            from academy import carica_scenario
            carica_scenario(dati)
            db.session.commit()
        elif dati == 'demo':
            from seed_demo import carica_demo
            carica_demo()
        elif dati == 'corso':
            from corso import carica_base_corso
            carica_base_corso()
        else:
            from seed_demo import struttura_iniziale
            struttura_iniziale(nome)
    return sp


def nome_utente(nome, prefisso='allievo'):
    """maria.rossi da «Maria Rossi»; se è già preso aggiunge un numero."""
    import re
    import unicodedata
    base = unicodedata.normalize('NFKD', nome or '').encode('ascii', 'ignore').decode().lower()
    base = '.'.join(re.findall(r'[a-z0-9]+', base))[:40]
    k, candidato = 1, base or f'{prefisso}01'
    while Utente.query.filter(db.func.lower(Utente.username) == candidato).first():
        k += 1
        candidato = f'{base}{k}' if base else f'{prefisso}{k:02d}'
    return candidato


@bp.route('/api/classe/allievo', methods=['POST'])
def api_classe_allievo():
    """Crea un solo allievo Academy: la pagina chiama questa funzione in sequenza, così una classe grande non scade."""
    if not g.get('utente') or not g.utente.gestore:
        abort(403)
    b = request.get_json(silent=True) or {}
    dati = b.get('dati')
    if dati not in SCENARI:
        return jsonify({'ok': False, 'error': 'Scegli uno dei due alberghi Academy.'}), 400
    corso = ' '.join(str(b.get('corso') or '').split())[:60] or 'Corso Academy'
    nome = ' '.join(str(b.get('nome') or '').split())[:60]
    prefisso = ''.join(ch for ch in str(b.get('prefisso') or 'allievo').lower() if ch.isalnum())[:30] or 'allievo'
    scad = str(b.get('scadenza') or '')
    if scad and not _data(scad):
        return jsonify({'ok': False, 'error': 'La data di fine accesso non è valida.'}), 400
    username, pw = nome_utente(nome, prefisso), password_casuale()
    try:
        sp = crea_spazio(f'{corso} · {nome or username}', 'formazione', _data(scad), '', dati, (nome or f'Allievo {username}', username, pw))
    except (ValueError, IntegrityError) as e:
        db.session.rollback()
        return jsonify({'ok': False, 'error': str(e) if isinstance(e, ValueError) else 'Nome utente appena occupato: riprova.'}), 409
    return jsonify({'ok': True, 'nome': nome or f'Allievo {username}', 'username': username, 'password': pw, 'spazio': sp.nome})


def _data(s):
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        return None


@bp.route('/spazi', methods=['GET', 'POST'])
def pagina():
    credenziali = None
    if request.method == 'POST' and _csrf():
        azione = request.form.get('azione')
        try:
            if azione in ('attiva_richiesta', 'rifiuta_richiesta'):
                from abbonamento import Iscrizione, attiva
                isc = db.get_or_404(Iscrizione, request.form.get('token', ''))
                if isc.stato != 'attesa':
                    raise ValueError('richiesta già gestita')
                if azione == 'rifiuta_richiesta':
                    isc.stato = 'rifiutata'
                    db.session.commit()
                    flash(f'Richiesta {isc.codice} archiviata', 'ok')
                else:
                    piu = request.form.get('piu')
                    scad = (date.today() + timedelta(days=366) if piu == 'anno' else _data(request.form.get('data'))
                            if piu == 'data' else date.today() + timedelta(days=31))
                    sp = attiva(isc.token, scadenza=scad)
                    flash(f'Spazio «{sp.nome}» attivato fino al {scad.strftime("%d/%m/%Y") if scad else "—"}: il cliente entra con '
                          f'il nome utente «{isc.username}». Scrivigli a {isc.email}.', 'ok')
            elif azione == 'nuovo':
                sp = crea_spazio(request.form.get('nome', ''), request.form.get('tipo'), _data(request.form.get('scadenza')),
                                 request.form.get('email'), request.form.get('dati'),
                                 (request.form.get('admin_nome', ''), request.form.get('admin_username', ''),
                                  request.form.get('admin_password', '')))
                flash(f'Spazio «{sp.nome}» creato', 'ok')
            elif azione == 'classe':
                n = max(1, min(60, request.form.get('numero', type=int) or 1))
                prefisso = ''.join(ch for ch in (request.form.get('prefisso') or 'allievo').lower() if ch.isalnum() or ch in '._-')[:30] or 'allievo'
                scad = _data(request.form.get('scadenza'))
                corso = (request.form.get('corso') or 'Corso di hotel management').strip()[:80]
                credenziali = []
                k = 1
                while len(credenziali) < n:
                    username = f'{prefisso}{k:02d}'
                    k += 1
                    if Utente.query.filter(db.func.lower(Utente.username) == username).first():
                        continue
                    pw = password_casuale()
                    crea_spazio(f'{corso} · {username}', 'formazione', scad, '', 'corso', (f'Allievo {username}', username, pw))
                    credenziali.append((username, pw))
                flash(f'Creati {n} spazi allievo: stampa o copia le credenziali qui sotto, non verranno più mostrate.', 'ok')
            else:
                sp = db.get_or_404(Spazio, request.form.get('id', type=int))
                if azione == 'scadenza':
                    piu = request.form.get('piu')
                    base = max(sp.scadenza or date.today(), date.today())
                    sp.scadenza = None if piu == 'nessuna' else (base + timedelta(days=31) if piu == 'mese' else
                                                                 base + timedelta(days=366) if piu == 'anno' else _data(request.form.get('data')))
                    flash(f'Scadenza di «{sp.nome}» aggiornata', 'ok')
                elif azione == 'attivo':
                    if sp.id == 1:
                        raise ValueError('lo spazio principale non si può sospendere')
                    sp.attivo = not sp.attivo
                elif azione == 'entra':
                    session['spazio'] = sp.id
                    db.session.commit()
                    return redirect(url_for('index'))
                db.session.commit()
        except ValueError as e:
            db.session.rollback()
            flash(str(e), 'err')
        if not credenziali:
            return redirect(url_for('piattaforma.pagina'))
    spazi = Spazio.query.order_by(Spazio.tipo, Spazio.nome).all()
    utenti = {}
    for u in Utente.query.all():
        utenti.setdefault(u.spazio_id, []).append(u)
    commesse = dict(db.session.query(Prenotazione.spazio_id, db.func.count(Prenotazione.id))
                    .execution_options(tutti_gli_spazi=True).group_by(Prenotazione.spazio_id).all())
    from abbonamento import Iscrizione
    richieste = Iscrizione.query.filter_by(stato='attesa').order_by(Iscrizione.creato_il).all()
    return render_template('piattaforma/spazi.html', richieste=richieste, spazi=spazi, utenti=utenti, commesse=commesse, TIPI=TIPI, DATI=DATI,
                           credenziali=credenziali, oggi=date.today())


@bp.route('/docente', methods=['GET','POST'])
def docente():
    """Monitor soltanto per il gestore: ogni lettura è eseguita nello spazio corretto."""
    from corso import attivo, stato, _int, PASSI
    from models import TutorRisposta, ValutazioneCorso
    if request.method == 'POST':
        from accesso import _csrf_ok
        if not _csrf_ok(): abort(400)
        sp=Spazio.query.filter_by(id=request.form.get('spazio_id',type=int),tipo='formazione').first_or_404()
        with nello_spazio(sp.id):
            import hotel as h
            h.blocca_spazio()
            valore=request.form.get('voto','').strip()
            try:
                voto=h.numero(valore.replace(',','.'),'Voto',0,10) if valore else None
            except h.Errore as e:
                flash(str(e),'err'); return redirect(url_for('piattaforma.docente'))
            status=request.form.get('stato')
            if status not in ('in corso','da rivedere','completato'): abort(400)
            v=ValutazioneCorso.query.first()
            if v is None:
                v=ValutazioneCorso(); db.session.add(v)
            v.voto,v.stato,v.commento=voto,status,(request.form.get('commento') or '')[:1000]
            db.session.commit()
        flash('Valutazione salvata','ok')
        return redirect(url_for('piattaforma.docente'))
    righe = []
    for sp in Spazio.query.filter_by(tipo='formazione').order_by(Spazio.nome).all():
        with nello_spazio(sp.id):
            if not attivo():
                continue
            st = stato()
            risposte = TutorRisposta.query.order_by(TutorRisposta.il.desc()).limit(30).all()
            from models import EvidenzaAvanzataLab
            import json
            evidenze = [dict(json.loads(e.evidenza), quando=e.creato_il.isoformat()) for e in EvidenzaAvanzataLab.query.filter_by(blocco='H1').order_by(EvidenzaAvanzataLab.id).all()]
            evidenze_h2 = [dict(json.loads(e.evidenza), quando=e.creato_il.isoformat()) for e in EvidenzaAvanzataLab.query.filter_by(blocco="H2").order_by(EvidenzaAvanzataLab.id).all()]
            from models import TentativoH3Lab
            tentativi_h3 = {}
            for t in TentativoH3Lab.query.order_by(TentativoH3Lab.id).all():
                k = tentativi_h3.setdefault(t.utente_id, dict(riusciti=0, errori=0))
                k['riusciti' if t.riuscito else 'errori'] += 1
            evidenze_h3 = [dict(json.loads(e.evidenza), quando=e.creato_il.isoformat(), utente_id=e.utente_id) for e in EvidenzaAvanzataLab.query.filter_by(blocco='H3').order_by(EvidenzaAvanzataLab.id).all()]
            from models import TentativoH6Lab
            tentativi_h6 = [dict(utente=t.utente_id, intervento=t.intervento_id, punti=t.punti, esiti=json.loads(t.esiti), quando=t.creato_il.isoformat()) for t in TentativoH6Lab.query.order_by(TentativoH6Lab.id.desc()).all()]
            from models import TentativoH7Lab
            tentativi_h7 = [dict(utente=t.utente_id,punti=t.punti,esiti=json.loads(t.esiti),quando=t.creato_il.isoformat()) for t in TentativoH7Lab.query.order_by(TentativoH7Lab.id.desc()).all()]
            from models import TentativoH4Lab
            tentativi_h4 = [dict(utente=t.utente_id,gruppo=t.gruppo_id,punti=t.punti,esiti=json.loads(t.esiti),quando=t.creato_il.isoformat()) for t in TentativoH4Lab.query.order_by(TentativoH4Lab.id.desc()).all()]
            from models import TentativoH5Lab
            tentativi_h5 = [dict(utente=t.utente_id,contratto=t.contratto_id,punti=t.punti,esiti=json.loads(t.esiti),quando=t.creato_il.isoformat()) for t in TentativoH5Lab.query.order_by(TentativoH5Lab.id.desc()).all()]
            from models import TentativoH8Lab
            tentativi_h8 = [dict(utente=t.utente_id,ospite=t.ospite_id,punti=t.punti,esiti=json.loads(t.esiti),quando=t.creato_il.isoformat()) for t in TentativoH8Lab.query.order_by(TentativoH8Lab.id.desc()).all()]
            from models import TentativoH9Lab
            tentativi_h9 = [dict(utente=t.utente_id,export=t.export_id,punti=t.punti,esiti=json.loads(t.esiti),quando=t.creato_il.isoformat()) for t in TentativoH9Lab.query.order_by(TentativoH9Lab.id.desc()).all()]
            righe.append(dict(tentativi_h9=tentativi_h9,tentativi_h8=tentativi_h8,tentativi_h5=tentativi_h5,tentativi_h4=tentativi_h4,tentativi_h7=tentativi_h7,tentativi_h6=tentativi_h6, avanzato_h1=evidenze, avanzato_h2=evidenze_h2, avanzato_h3=evidenze_h3, tentativi_h3=tentativi_h3, sid=sp.id, valutazione=ValutazioneCorso.query.first(), spazio=sp.nome, utenti=[u.username for u in Utente.query.filter_by(spazio_id=sp.id).all()],
                             massimo=st['massimo'], totale=st['totale'], passo=st.get('passo', {}).get('titolo', 'Fine'),
                             secondi=_int('tutor_secondi'), risposte=[dict(passo=PASSI[x.passo][1]['titolo'] if 0<=x.passo<len(PASSI) else str(x.passo+1),
                             risposta=x.risposta, riuscita=x.riuscita, il=x.il) for x in risposte]))
    if request.args.get('formato') == 'csv':
        out=io.StringIO(); w=csv.writer(out,delimiter=';')
        w.writerow(['Spazio','Utenti','Passi verificati','Totale','Minuti osservati','Voto','Stato','Commento'])
        def safe(x):
            return "'"+x if isinstance(x,str) and x.lstrip().startswith(('=','+','-','@')) else x
        for r in righe:
            v=r['valutazione']
            w.writerow([safe(x) for x in (r['spazio'],', '.join(r['utenti']),r['massimo'],r['totale'],round(r['secondi']/60,1),v.voto if v else '',v.stato if v else '',v.commento if v else '')])
        return Response('\ufeff'+out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename="hospitality_valutazioni.csv"'})
    from academy_docente import riepilogo, sintesi
    academy = riepilogo()
    classi = sorted({x['classe'] for x in academy})
    scelta = request.args.get('classe') if request.args.get('classe') in classi else ''
    academy = [x for x in academy if not scelta or x['classe'] == scelta]
    return render_template('piattaforma/docente.html', righe=righe, academy=academy, classi=classi, classe=scelta, sintesi=sintesi(academy))


def _csv(nome, righe):
    def safe(x):
        return "'" + x if isinstance(x, str) and x.lstrip().startswith(('=', '+', '-', '@')) else x
    out = io.StringIO()
    w = csv.writer(out, delimiter=';')
    w.writerows([[safe(x) for x in r] for r in righe])
    return Response('\ufeff' + out.getvalue(), mimetype='text/csv', headers={'Content-Disposition': f'attachment; filename="{nome}"'})


@bp.route('/docente/academy.csv')
def academy_csv():
    from academy_docente import registro_csv
    return _csv('hospitality_academy.csv', registro_csv(request.args.get('classe', '')))


@bp.route('/docente/allievo/<int:uid>')
def allievo(uid):
    from academy_docente import dettaglio
    d = dettaglio(uid)
    if not d:
        abort(404)
    return render_template('piattaforma/allievo.html', a=d)


@bp.route('/docente/allievo/<int:uid>/relazione')
def allievo_relazione(uid):
    """La relazione professionale di un allievo, tutta o una sola operazione (?op=A05)."""
    from academy_docente import dettaglio
    from academy_registro import ora_italiana
    import academy_relazione as r
    d = dettaglio(uid)
    if not d:
        abort(404)
    solo, fatte = request.args.get('op', ''), request.args.get('fatte') == '1'
    if solo and solo not in r.TESTI:
        abort(404)
    with nello_spazio(d['sid']):
        schede = r.relazione(uid, docente=True, solo=solo)
    conti = r.sintesi(schede)
    return render_template('academy/relazione.html', schede=[x for x in schede if x['quando']] if fatte else schede, sintesi=conti, nome=d['nome'], corso=d['classe'],
                           ora=ora_italiana(datetime.utcnow()), docente=True, uid=uid, solo=solo, fatte=fatte)


@bp.route('/docente/allievo/<int:uid>/azione', methods=['POST'])
def allievo_azione(uid):
    from accesso import _csrf_ok
    from academy_docente import dettaglio
    if not _csrf_ok():
        abort(403)
    d = dettaglio(uid)
    if not d:
        abort(404)
    u = db.session.get(Utente, uid)
    azione = request.form.get('azione')
    if azione == 'password':
        pw = password_casuale()
        u.password_hash = generate_password_hash(pw)
        db.session.commit()
        return render_template('piattaforma/allievo.html', a=d, nuova_password=pw)
    if azione == 'attivo':
        u.attivo = not u.attivo
        db.session.commit()
        flash(f"Accesso di {u.nome} {'riaperto' if u.attivo else 'sospeso'}.", 'ok')
        return redirect(url_for('piattaforma.allievo', uid=uid))
    abort(400)


@bp.route('/docente/academy-sblocca', methods=['POST'])
def academy_sblocca():
    """L'allievo che ha reso irrecuperabile una pratica del caso può proseguire: decide il docente, con motivo."""
    from accesso import _csrf_ok
    from academy_docente import sblocca
    if not g.get('utente') or not g.utente.gestore or not _csrf_ok():
        abort(403)
    try:
        sblocca(request.form.get('spazio_id', type=int), request.form.get('utente_id', type=int), request.form.get('codice', ''),
                request.form.get('motivo'), g.utente.nome)
        flash(f"Lezione {request.form.get('codice')} sbloccata.", 'ok')
    except ValueError as e:
        db.session.rollback()
        flash(str(e), 'err')
    if request.form.get('scheda'):
        return redirect(url_for('piattaforma.allievo', uid=request.form.get('utente_id', type=int)))
    return redirect(url_for('piattaforma.docente'))


@bp.route('/spazi/torna')
def torna():
    session.pop('spazio', None)
    return redirect(url_for('piattaforma.pagina'))


@bp.route('/esporta.zip')
def esporta():
    """Tutti i dati dello spazio in CSV (uno per tabella), per l'amministratore: se il cliente se ne va, i dati sono suoi."""
    if not g.get('utente') or g.utente.ruolo != 'admin':
        abort(403)
    import models as m
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for mod in [m.TipoCamera, m.Camera, m.PianoTariffario, m.Stagione, m.Restrizione, m.TariffaGiorno, m.Canale, m.Evento,
                    m.CostoFisso, m.Ospite, m.Prenotazione, m.NotteVenduta, m.Addebito, m.Pagamento, m.Alloggiato]:
            colonne = [c.name for c in mod.__table__.columns]
            out = io.StringIO()
            w = csv.writer(out, delimiter=';')
            w.writerow(colonne)
            for r in mod.query.all():
                w.writerow(['' if getattr(r, c) is None else getattr(r, c) for c in colonne])
            z.writestr(f'{mod.__tablename__}.csv', '\ufeff' + out.getvalue())
    nome = (g.spazio.nome if g.get('spazio') else 'master-hospitality').replace(' ', '_')
    return Response(buf.getvalue(), mimetype='application/zip',
                    headers={'Content-Disposition': f'attachment; filename="{nome}_{date.today().isoformat()}.zip"'})
