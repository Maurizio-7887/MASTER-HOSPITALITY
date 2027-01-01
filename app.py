"""MASTER HOSPITALITY — gestionale per hotel e B&B: prenotazioni e planner, front office, housekeeping,
DynaPrice (revenue management con previsione e prezzo dinamico a margine garantito) e controllo di gestione."""
from academy import oggi_lavoro, academy_attiva, esterno_consentito
from datetime import date, timedelta
import os

from flask import Flask, jsonify, redirect, url_for

from config import Config
from models import db

TABELLE_PER_SPAZIO = ['tipi_camera', 'camere', 'piani_tariffari', 'stagioni', 'restrizioni', 'tariffe_giorno', 'canali', 'eventi',
                      'costi_fissi', 'ota_eventi', 'ospiti', 'prenotazioni', 'notti_vendute', 'addebiti', 'pagamenti', 'alloggiati']


def _aggiorna_vincoli():
    """Database creati prima della riemissione: si toglie il vincolo «un solo documento per prenotazione».
    Non cancella né modifica righe; su un database nuovo non trova nulla e non fa nulla."""
    if db.engine.dialect.name != 'postgresql':
        return
    from sqlalchemy import inspect, text
    for v in inspect(db.engine).get_unique_constraints('documenti_lab'):
        if sorted(v['column_names']) == ['prenotazione_id', 'spazio_id']:
            db.session.execute(text(f'ALTER TABLE documenti_lab DROP CONSTRAINT IF EXISTS "{v["name"]}"'))
    db.session.commit()


def create_app(config=None):
    if not config and (os.environ.get('DATABASE_URL') or os.environ.get('RAILWAY_ENVIRONMENT')) and not os.environ.get('SECRET_KEY'):
        raise RuntimeError('SECRET_KEY obbligatoria nell’ambiente di produzione.')
    app = Flask(__name__)
    app.config.from_object(Config)
    if config:
        app.config.update(config)
    app.config.setdefault('PERMANENT_SESSION_LIFETIME', timedelta(hours=12))
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
    app.config['SESSION_COOKIE_HTTPONLY'] = True

    db.init_app(app)

    import abbonamento
    import accesso
    import corso
    import ingresso_corso
    import channel_manager
    import ota_sync
    import piattaforma
    from blueprints import front, report, revenue, struttura, adempimenti, academy_a, academy_b, academy_c, academy_e, academy_settimana, sito, messaggi, mercato, fiscale
    for bp in (accesso.bp, piattaforma.bp, corso.bp, channel_manager.bp, ota_sync.bp, abbonamento.bp, front.bp, struttura.bp, revenue.bp, report.bp, adempimenti.bp, academy_a.bp, academy_b.bp, academy_c.bp, academy_e.bp, academy_settimana.bp, sito.bp, messaggi.bp, mercato.bp, fiscale.bp, ingresso_corso.bp):
        app.register_blueprint(bp)
    from laboratorio_avanzato import bp as avanzato_bp
    app.register_blueprint(avanzato_bp)
    accesso.proteggi(app)

    import spazi  # noqa: F401  (filtro automatico per spazio di lavoro)
    with app.app_context():
        db.create_all()
        _aggiorna_vincoli()
        _spazio_principale()
        accesso.crea_admin_da_ambiente(app)
        if app.config.get('DEMO_DATA') and not app.config.get('TESTING'):
            from seed_demo import carica_demo
            carica_demo()

    @app.route('/')
    def index():
        from flask import g
        if g.get('utente') is not None and g.utente.ruolo == 'piani':
            return redirect(url_for('front.housekeeping'))
        return redirect(url_for('front.cruscotto'))

    @app.route('/manifest.webmanifest')
    def manifesto():
        # Permette «Aggiungi alla schermata Home»: il gestionale si apre come un'app, sempre online.
        r = jsonify(name='MASTER HOSPITALITY', short_name='Hospitality', start_url='/', scope='/', display='standalone', lang='it',
                    background_color='#12303a', theme_color='#12303a',
                    icons=[{'src': url_for('static', filename=f'icona-{n}.png'), 'sizes': f'{n}x{n}', 'type': 'image/png',
                            'purpose': 'any maskable'} for n in (192, 512)])
        r.mimetype = 'application/manifest+json'
        return r

    @app.route('/salute')
    def salute():
        return jsonify({'ok': True})

    from adempimenti_lab import codice_attuale
    app.add_template_filter(codice_attuale, 'codice_attuale')

    @app.template_filter('euro')
    def euro(v, dec=0):
        if v is None:
            return '—'
        s = f'{v:,.{dec}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')
        return f'{s} €'

    @app.template_filter('pct')
    def pct(v, dec=0):
        return '—' if v is None else f'{v * 100:.{dec}f}%'.replace('.', ',')

    @app.template_filter('dt')
    def dt(v):
        return v.strftime('%d/%m/%Y') if v else ''

    @app.context_processor
    def contesto():
        from flask import g, request
        nome, corso_attivo = '', False
        if g.get('utente') is not None:
            from corso import attivo
            from hotel import par
            nome, corso_attivo = par('nome_struttura'), attivo()
        academy_on=academy_attiva()
        guida_a=None
        guida_b=None
        guida_c=None
        if academy_on and g.get('utente') and g.utente.ruolo in ('admin','reception') and not g.utente.gestore and request.blueprint not in ('academy_a','accesso','piattaforma','abbonamento'):
            from academy_parte_a import guida
            guida_a=guida(g.utente.id)
            if g.utente.ruolo=='admin' and not guida_a.get('lezione') and request.endpoint!='academy_b.pagina':
                from academy_parte_b import guida as guida_parte_b
                guida_b=guida_parte_b(g.utente.id)
                if not guida_b.get('lezione') and (request.blueprint!='academy_c' or request.endpoint in ('academy_c.fiscale','academy_c.istat')):
                    from academy_parte_c import guida as guida_parte_c
                    guida_c=guida_parte_c(g.utente.id)
        # Chi sta facendo la Parte E la vede anche nelle pagine del PMS; aprendo un'altra parte il pannello torna a quella.
        in_e = False
        if academy_on and g.get('utente') and g.utente.ruolo == 'admin' and not g.utente.gestore:
            from flask import session
            if request.blueprint == 'academy_e':
                session['academy_parte'] = 'E'
            elif request.blueprint in ('academy_a', 'academy_settimana') or request.endpoint in ('academy_b.pagina', 'academy_c.pagina'):
                session.pop('academy_parte', None)
            in_e = session.get('academy_parte') == 'E'
        guida_operativa=guida_a if guida_a and guida_a.get('pronto') and guida_a.get('lezione') else (guida_b if guida_b and guida_b.get('pronto') and guida_b.get('lezione') else guida_c)
        if in_e:
            from academy_parte_e import guida as guida_parte_e
            e = guida_parte_e(g.utente.id)
            if e['pronto'] and e['lezione']:
                guida_operativa = e
            else:
                in_e = False
        settimana = None
        if academy_on and g.get('utente') and g.utente.ruolo == 'admin' and not g.utente.gestore \
                and request.blueprint not in ('accesso', 'piattaforma', 'abbonamento'):
            from academy_settimana import vista
            settimana = None if in_e else vista(g.utente.id)
        campi = None
        if academy_on and g.get('utente') and g.utente.ruolo in ('admin', 'reception') and not g.utente.gestore \
                and request.blueprint not in ('accesso', 'piattaforma', 'abbonamento'):
            from academy_campi import per_pagina
            campi = per_pagina(g.utente.id, request.blueprint, settimana, guida_operativa)
        from fatture import attive as fatture_attive
        return {'fiscale_vero': g.get('utente') is not None and fatture_attive(), 'campi_academy': campi, 'settimana': settimana, 'oggi': oggi_lavoro().isoformat(), 'data_lavoro': oggi_lavoro(), 'nome_struttura': nome, 'corso_attivo': corso_attivo, 'pms_academy': academy_on, 'esterno_consentito': esterno_consentito(), 'guida_a': guida_a, 'guida_b':guida_b, 'guida_c':guida_c, 'guida_operativa':guida_operativa}

    return app


def _spazio_principale():
    from models import Spazio
    if not db.session.get(Spazio, 1):
        db.session.add(Spazio(id=1, nome='Principale', tipo='azienda'))
        db.session.commit()
        if db.engine.dialect.name == 'postgresql':
            from sqlalchemy import text
            with db.engine.begin() as conn:
                conn.execute(text("SELECT setval(pg_get_serial_sequence('spazi','id'), GREATEST((SELECT MAX(id) FROM spazi), 1))"))


app = create_app()

if __name__ == '__main__':
    app.run(debug=True, port=5000)
