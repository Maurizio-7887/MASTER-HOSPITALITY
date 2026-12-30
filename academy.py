"""Calendario operativo e confine delle integrazioni negli spazi Academy sintetici."""
from datetime import date, datetime, timedelta
from flask import has_app_context, has_request_context, g, session

INIZIO = date(2027, 6, 22)
SCENARI = {'academy_tenuta': 'Academy — Tenuta Valdichiana (10 alloggi)',
           'academy_logge': 'Academy — Hotel Le Logge (hotel urbano)'}


def configurazione():
    from models import AcademySpazio
    return AcademySpazio.query.first() if has_app_context() else None


def academy_attiva():
    stato = configurazione()
    return bool(stato and stato.attivo)


def oggi_lavoro(orologio=None):
    """Unica fonte della data operativa. L'orologio reale resta la fonte fuori Academy."""
    stato = configurazione()
    return stato.data_lavoro if stato and stato.attivo else (orologio or date.today)()


def istante_lavoro(giorno=None):
    """Data dell'operazione, non timestamp di creazione o accesso."""
    reale = datetime.utcnow()
    if not academy_attiva():
        return reale
    return datetime.combine(giorno or oggi_lavoro(), reale.time())


def acquisizione(p):
    """Data commerciale nella simulazione; timestamp reale invariato altrove."""
    if academy_attiva():
        from models import AcquisizioneAcademy
        r = AcquisizioneAcademy.query.filter_by(prenotazione_id=p.id).first()
        if r:
            return r.giorno
    return p.creato_il.date() if p.creato_il else oggi_lavoro()


def avanza_giornata(giorno):
    """Confronto atomico sulla data attesa; da usare nella stessa transazione della fotografia."""
    from models import AcademySpazio, db
    from spazi import spazio_corrente
    if not academy_attiva():
        return
    n = db.session.query(AcademySpazio).filter_by(
        spazio_id=spazio_corrente(), attivo=True, data_lavoro=giorno
    ).update({AcademySpazio.data_lavoro: giorno + timedelta(days=1)}, synchronize_session='fetch')
    if n != 1:
        raise ValueError('Giornata già chiusa oppure modulo non aggiornato.')


def aiuto_colleghi():
    """None: scenario senza pratiche dimostrative; False: l'allievo deve ancora provare; True: disponibile."""
    from models import Impostazione
    if not academy_attiva() or not int(Impostazione.leggi('academy_demo_fino') or 0):
        return None
    return Impostazione.leggi('academy_checkin') == '1' and Impostazione.leggi('academy_checkout') == '1'


def esterno_consentito(spazio_id=None):
    """Unico controllo per ogni adattatore esterno. Anche un'Academy disattivata resta sintetica.
    Le pagine pubbliche non percorrono il normale middleware: risolvi anche l'identità in sessione.
    """
    if not has_app_context():
        return True
    from models import AcademySpazio, Utente, db
    from spazi import spazio_corrente
    ids = {spazio_corrente()}
    if spazio_id is not None:
        ids.add(spazio_id)
    if has_request_context() and not g.get('spazio_id') and session.get('uid'):
        u = db.session.get(Utente, session['uid'])
        if u and u.attivo:
            ids.add((session.get('spazio') or u.spazio_id) if u.gestore else u.spazio_id)
    return not db.session.query(AcademySpazio.id).execution_options(tutti_gli_spazi=True).filter(
        AcademySpazio.spazio_id.in_(ids)).first()


def carica_scenario(scenario):
    """Solo in uno spazio appena creato, senza importare dati o progressi esistenti."""
    from models import AcademySpazio, Camera, TipoCamera, Prenotazione, Impostazione, Spazio, db
    from spazi import spazio_corrente
    from seed_demo import carica_demo, struttura_iniziale
    sp = db.session.get(Spazio, spazio_corrente())
    if (not sp or sp.tipo != 'formazione' or sp.email or sp.stripe_cliente or sp.stripe_abbonamento
            or scenario not in SCENARI or configurazione() or TipoCamera.query.first() or Prenotazione.query.first()):
        raise ValueError('Scenario Academy non valido o spazio non vuoto.')
    db.session.add(AcademySpazio(attivo=True, scenario=scenario, data_lavoro=INIZIO))
    db.session.flush()
    if scenario == 'academy_logge':
        carica_demo(oggi=INIZIO, commit=False, utenti_demo=False)
        Impostazione.scrivi("nome_struttura", "Hotel Le Logge")
        # Confine tra pratiche dimostrative e pratiche dell'allievo.
        Impostazione.scrivi('academy_demo_fino', db.session.query(db.func.max(Prenotazione.id)).scalar() or 0)
        return
    struttura_iniziale('Tenuta Valdichiana', commit=False)
    for k, v in [('categoria', 'Agriturismo'), ('comune', 'Cortona'), ('tassa_importo', 4),
                 ('tassa_max_notti', 7), ('tassa_eta_esenti', 11)]:
        Impostazione.scrivi(k, v)
    tipi = [
        ('APP', 'Appartamento', 4, 4, 300, ['A01', 'A02', 'A03', 'A04'], ['Tinaia','Loggia','Limonaia','Il Pozzo']),
        ('CAM', 'Camera', 2, 2, 150, ['C01', 'C02', 'C03', 'C04'], ['Glicine','Ulivo','Melograno','Lavanda']),
        ('SUI', 'Suite', 2, 4, 250, ['S01', 'S02'], ['Cantina','Fienile']),
    ]
    for i, (cod, nome, base, max_, prezzo, numeri, nomi) in enumerate(tipi):
        t = TipoCamera(codice=cod, nome=nome, posti_base=base, posti_max=max_, prezzo_base=prezzo,
                       costo_variabile=35, ordine=i)
        db.session.add(t)
        db.session.flush()
        for numero, label in zip(numeri, nomi):
            db.session.add(Camera(numero=numero, tipo_id=t.id, stato='pulita', note=label))
    db.session.flush()
    _caso_rossi()
    from capacita import registra_demo
    registra_demo(INIZIO, INIZIO)
    db.session.flush()


def _caso_rossi():
    import hotel as h
    from models import Ospite, Alloggiato, Camera, Canale, PianoTariffario, db
    cam = Camera.query.filter_by(numero='A01').one()
    piano = PianoTariffario.query.filter_by(codice='RO').one()
    canale = Canale.query.filter_by(tipo='diretto').first()
    ospite = Ospite(nome='Marco', cognome='Rossi', email='rossi.academy@example.invalid',
                    paese='Italia', data_nascita=date(1985, 5, 10))
    db.session.add(ospite)
    p = h.crea_prenotazione(ospite, cam.tipo_id, piano.id, canale.id, INIZIO, INIZIO + timedelta(days=3),
                            adulti=2, bambini=1, camera_id=cam.id, prezzo_totale=900,
                            rif_canale='ACADEMY-ROSSI', note='Caso sintetico: famiglia Rossi, tre notti.')
    for nome, nascita, tipo in [('Marco', date(1985, 5, 10), '17'), ('Giulia', date(1987, 4, 5), '19'),
                                ('Leo', date(2019, 3, 8), '19')]:
        p.alloggiati.append(Alloggiato(nome=nome, cognome='Rossi', tipo=tipo, data_nascita=nascita))
    p.caparra = 300
    h.aggiungi_addebito(p, 'Extra degustazione e servizi', 100)
    h.registra_pagamento(p, 300, 'carta', 'Caparra sintetica')
