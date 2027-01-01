"""MASTER HOSPITALITY — modelli.

Struttura (tipologie, camere, piani tariffari, stagioni, canali, eventi, costi), ospiti, prenotazioni con le notti
vendute, conto (addebiti e pagamenti) e alloggiati. Tutte le tabelle operative sono divise per spazio di lavoro
(un hotel cliente, un allievo del corso, una demo): vedi spazi.py.

Prezzi: si registrano IVA inclusa, come li vede l'ospite; ricavi e margini si calcolano al netto dell'IVA.
"""
from datetime import date, datetime

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import declared_attr

db = SQLAlchemy()


class PerSpazio:
    """Tabelle divise per spazio di lavoro: vedi spazi.py."""
    @declared_attr
    def spazio_id(cls):
        return db.Column(db.Integer, db.ForeignKey('spazi.id', ondelete='CASCADE'), nullable=False, index=True, default=None)


class Spazio(db.Model):
    """Uno spazio di lavoro: un hotel o B&B cliente, un allievo di un corso, una demo."""
    __tablename__ = 'spazi'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(120), nullable=False)
    tipo = db.Column(db.String(20), default='azienda', nullable=False)   # azienda | formazione | demo
    scadenza = db.Column(db.Date, nullable=True)                         # oltre: sola lettura (None = senza scadenza)
    attivo = db.Column(db.Boolean, default=True, nullable=False)
    email = db.Column(db.String(200), default='')
    note = db.Column(db.String(500), default='')
    stripe_cliente = db.Column(db.String(80), default='')
    stripe_abbonamento = db.Column(db.String(80), default='')
    creato_il = db.Column(db.DateTime, default=datetime.utcnow)

    def scaduto(self, oggi=None):
        from datetime import date as _d
        return (not self.attivo) or (self.scadenza is not None and self.scadenza < (oggi or _d.today()))


class AcademySpazio(PerSpazio, db.Model):
    """Configurazione separata: nessuna modifica alle tabelle storiche."""
    __tablename__ = 'academy_spazi'
    id = db.Column(db.Integer, primary_key=True)
    attivo = db.Column(db.Boolean, nullable=False, default=False)
    scenario = db.Column(db.String(32), nullable=False)
    data_lavoro = db.Column(db.Date, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id', name='uq_academy_spazio'),)


class AcquisizioneAcademy(PerSpazio, db.Model):
    """Data commerciale distinta dal timestamp tecnico reale della prenotazione."""
    __tablename__ = 'acquisizioni_academy'
    id = db.Column(db.Integer, primary_key=True)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id', ondelete='CASCADE'), nullable=False, unique=True)
    giorno = db.Column(db.Date, nullable=False, index=True)


class CasoAcademyA(PerSpazio, db.Model):
    """Caso operativo sintetico preparato una sola volta nello spazio Academy."""
    __tablename__ = 'academy_casi_a'
    id = db.Column(db.Integer, primary_key=True)
    dati = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id', name='uq_academy_caso_a'),)


class ProgressoAcademy(PerSpazio, db.Model):
    """Esiti per allievo e codice A01…C06, indipendenti dal tutor storico."""
    __tablename__ = 'academy_progressi'
    id = db.Column(db.Integer, primary_key=True)
    utente_id = db.Column(db.Integer, db.ForeignKey('utenti.id', ondelete='CASCADE'), nullable=False, index=True)
    codice = db.Column(db.String(3), nullable=False)
    giorno = db.Column(db.Date, nullable=False)
    evidenza = db.Column(db.Text, nullable=False)
    completato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'utente_id', 'codice', name='uq_academy_progresso'),)


class RelazioneAcademy(PerSpazio, db.Model):
    """Relazione di un'operazione, fotografata quando viene superata. La riga X00 conserva l'ultima fotografia dell'albergo."""
    __tablename__ = 'academy_relazioni'
    id = db.Column(db.Integer, primary_key=True)
    utente_id = db.Column(db.Integer, db.ForeignKey('utenti.id', ondelete='CASCADE'), nullable=True, index=True)
    codice = db.Column(db.String(3), nullable=False)
    dati = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'utente_id', 'codice', name='uq_academy_relazione'),)


class Utente(db.Model):
    """Ruoli: admin (direzione, tutto), revenue (tutto tranne utenti), reception (front office), piani (housekeeping)."""
    __tablename__ = 'utenti'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(120), nullable=False)
    username = db.Column(db.String(60), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    ruolo = db.Column(db.String(20), nullable=False, default='reception')
    attivo = db.Column(db.Boolean, default=True, nullable=False)
    spazio_id = db.Column(db.Integer, db.ForeignKey('spazi.id', ondelete='CASCADE'), nullable=False, default=1, index=True)
    gestore = db.Column(db.Boolean, default=False, nullable=False)   # gestore della piattaforma: crea e gestisce gli spazi
    ultimo_accesso = db.Column(db.DateTime, nullable=True)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow)


class Impostazione(db.Model):
    """Coppie chiave/valore (parametri della struttura, stato del tutor...), con la chiave prefissata dallo spazio."""
    __tablename__ = 'impostazioni'
    chiave = db.Column(db.String(80), primary_key=True)
    valore = db.Column(db.String(500), default='')

    @staticmethod
    def leggi(chiave, default=None):
        from spazi import chiave as k
        r = db.session.get(Impostazione, k(chiave))
        return r.valore if r else default

    @staticmethod
    def scrivi(chiave, valore):
        from spazi import chiave as k
        chiave = k(chiave)
        r = db.session.get(Impostazione, chiave) or Impostazione(chiave=chiave)
        r.valore = '' if valore is None else str(valore)
        db.session.add(r)


# ---------------- struttura ----------------

class TipoCamera(PerSpazio, db.Model):
    __tablename__ = 'tipi_camera'
    id = db.Column(db.Integer, primary_key=True)
    codice = db.Column(db.String(10), nullable=False)
    nome = db.Column(db.String(80), nullable=False)
    posti_base = db.Column(db.Integer, default=2, nullable=False)       # occupazione compresa nel prezzo
    posti_max = db.Column(db.Integer, default=2, nullable=False)
    prezzo_base = db.Column(db.Float, default=100, nullable=False)      # prezzo di listino a notte (BAR), IVA inclusa
    supplemento_persona = db.Column(db.Float, default=0)                # per ogni persona oltre posti_base, a notte
    costo_variabile = db.Column(db.Float, default=0)                    # per camera venduta a notte: pulizia, biancheria, cortesie, energia
    prezzo_minimo = db.Column(db.Float, nullable=True)                  # facoltativo: sotto non si scende
    prezzo_massimo = db.Column(db.Float, nullable=True)
    descrizione = db.Column(db.String(300), default='')
    ordine = db.Column(db.Integer, default=0)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'codice', name='uq_tipo_spazio_codice'),)
    camere = db.relationship('Camera', back_populates='tipo', order_by='Camera.numero')


class Camera(PerSpazio, db.Model):
    __tablename__ = 'camere'
    id = db.Column(db.Integer, primary_key=True)
    numero = db.Column(db.String(10), nullable=False)
    tipo_id = db.Column(db.Integer, db.ForeignKey('tipi_camera.id', ondelete='CASCADE'), nullable=False)
    piano = db.Column(db.String(10), default='')
    stato = db.Column(db.String(16), default='pulita', nullable=False)   # pulita | sporca | ispezionata | fuori_servizio
    attiva = db.Column(db.Boolean, default=True, nullable=False)
    note = db.Column(db.String(200), default='')
    __table_args__ = (db.UniqueConstraint('spazio_id', 'numero', name='uq_camera_spazio_numero'),)
    tipo = db.relationship('TipoCamera', back_populates='camere')


class CapacitaStorica(PerSpazio, db.Model):
    __tablename__ = 'capacita_storica'
    id = db.Column(db.Integer, primary_key=True)
    dal = db.Column(db.Date, nullable=False)
    camere = db.Column(db.Integer, nullable=False)
    stimata = db.Column(db.Boolean, nullable=False, default=False)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'dal', name='uq_capacita_spazio_data'),)


class TutorRisposta(PerSpazio, db.Model):
    __tablename__ = 'tutor_risposte'
    id = db.Column(db.Integer, primary_key=True)
    passo = db.Column(db.Integer, nullable=False)
    risposta = db.Column(db.String(500), nullable=False)
    riuscita = db.Column(db.Boolean, nullable=False)
    il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class PianoTariffario(PerSpazio, db.Model):
    """Condizioni di vendita: variazione sul listino, colazione, cancellazione, caparra."""
    __tablename__ = 'piani_tariffari'
    id = db.Column(db.Integer, primary_key=True)
    codice = db.Column(db.String(10), nullable=False)
    nome = db.Column(db.String(80), nullable=False)
    variazione_pct = db.Column(db.Float, default=0)          # -12 = 12% in meno del listino
    colazione = db.Column(db.Boolean, default=True)          # colazione compresa
    prezzo_colazione = db.Column(db.Float, default=0)        # per persona a notte, IVA inclusa, aggiunto al prezzo camera
    costo_colazione = db.Column(db.Float, default=0)         # costo per persona (materie prime)
    rimborsabile = db.Column(db.Boolean, default=True)
    giorni_cancellazione = db.Column(db.Integer, default=2)  # cancellazione gratuita fino a N giorni prima dell'arrivo
    caparra_pct = db.Column(db.Float, default=0)             # % del soggiorno da versare alla conferma
    attivo = db.Column(db.Boolean, default=True)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'codice', name='uq_piano_spazio_codice'),)


class Stagione(PerSpazio, db.Model):
    __tablename__ = 'stagioni'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(60), nullable=False)
    dal = db.Column(db.Date, nullable=False)
    al = db.Column(db.Date, nullable=False)                  # compreso
    coefficiente = db.Column(db.Float, default=1.0)          # 1,20 = listino +20%


class Restrizione(PerSpazio, db.Model):
    """Per data (e tipologia, o tutte): soggiorno minimo all'arrivo, chiuso all'arrivo, chiuso alla vendita."""
    __tablename__ = 'restrizioni'
    id = db.Column(db.Integer, primary_key=True)
    data = db.Column(db.Date, nullable=False, index=True)
    tipo_id = db.Column(db.Integer, db.ForeignKey('tipi_camera.id', ondelete='CASCADE'), nullable=True)
    min_notti = db.Column(db.Integer, default=1)
    chiuso_arrivo = db.Column(db.Boolean, default=False)
    chiuso = db.Column(db.Boolean, default=False)


class TariffaGiorno(PerSpazio, db.Model):
    """Prezzo deciso per un giorno e una tipologia (da DynaPrice o a mano): sostituisce listino × stagione."""
    __tablename__ = 'tariffe_giorno'
    id = db.Column(db.Integer, primary_key=True)
    tipo_id = db.Column(db.Integer, db.ForeignKey('tipi_camera.id', ondelete='CASCADE'), nullable=False)
    data = db.Column(db.Date, nullable=False, index=True)
    prezzo = db.Column(db.Float, nullable=False)
    origine = db.Column(db.String(12), default='manuale')    # manuale | dynaprice
    __table_args__ = (db.UniqueConstraint('spazio_id', 'tipo_id', 'data', name='uq_tariffa_giorno'),)


class Canale(PerSpazio, db.Model):
    __tablename__ = 'canali'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(60), nullable=False)
    tipo = db.Column(db.String(12), default='diretto')       # diretto | ota | agenzia
    commissione_pct = db.Column(db.Float, default=0)          # sul prezzo pagato dall'ospite
    attivo = db.Column(db.Boolean, default=True)
    colore = db.Column(db.String(10), default='#1971c2')


class Evento(PerSpazio, db.Model):
    """Fiere, concerti, festività: spostano la domanda (impatto in % sulla domanda attesa)."""
    __tablename__ = 'eventi'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    dal = db.Column(db.Date, nullable=False)
    al = db.Column(db.Date, nullable=False)
    impatto_pct = db.Column(db.Float, default=20)
    note = db.Column(db.String(200), default='')


REPARTI = {'camere': 'Reparto camere', 'fb': 'Food & beverage', 'amministrazione': 'Amministrazione e direzione',
           'commerciale': 'Vendite e marketing', 'manutenzione': 'Manutenzioni', 'utenze': 'Utenze ed energia',
           'oneri': 'Affitti, leasing e assicurazioni (sotto il GOP)'}


class CostoFisso(PerSpazio, db.Model):
    """Costi mensili per reparto (schema USALI): personale, utenze, manutenzioni... servono per GOP e GOPPAR."""
    __tablename__ = 'costi_fissi'
    id = db.Column(db.Integer, primary_key=True)
    voce = db.Column(db.String(100), nullable=False)
    reparto = db.Column(db.String(20), default='camere', nullable=False)
    importo_mensile = db.Column(db.Float, default=0)


# ---------------- ospiti e prenotazioni ----------------

class Ospite(PerSpazio, db.Model):
    __tablename__ = 'ospiti'
    id = db.Column(db.Integer, primary_key=True)
    cognome = db.Column(db.String(60), nullable=False)
    nome = db.Column(db.String(60), default='')
    email = db.Column(db.String(200), default='')
    telefono = db.Column(db.String(40), default='')
    lingua = db.Column(db.String(20), default='it')
    paese = db.Column(db.String(60), default='')
    sesso = db.Column(db.String(1), default='')
    data_nascita = db.Column(db.Date, nullable=True)
    luogo_nascita = db.Column(db.String(80), default='')
    provincia_nascita = db.Column(db.String(4), default='')
    stato_nascita = db.Column(db.String(60), default='')
    cittadinanza = db.Column(db.String(60), default='')
    tipo_documento = db.Column(db.String(30), default='')
    numero_documento = db.Column(db.String(30), default='')
    luogo_rilascio = db.Column(db.String(80), default='')
    consenso_marketing = db.Column(db.Boolean, default=False)
    consenso_il = db.Column(db.DateTime, nullable=True)
    note = db.Column(db.String(500), default='')
    creato_il = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def nominativo(self):
        return f'{self.cognome} {self.nome}'.strip()


STATI = {'preventivo': 'Preventivo', 'opzione': 'Opzione', 'confermata': 'Confermata', 'in_casa': 'In casa',
         'partita': 'Partita', 'cancellata': 'Cancellata', 'no_show': 'No show'}
OCCUPANO = ('opzione', 'confermata', 'in_casa', 'partita')    # stati che tengono occupata la camera


class Prenotazione(PerSpazio, db.Model):
    __tablename__ = 'prenotazioni'
    id = db.Column(db.Integer, primary_key=True)
    codice = db.Column(db.String(16), nullable=False)
    ospite_id = db.Column(db.Integer, db.ForeignKey('ospiti.id', ondelete='RESTRICT'), nullable=False)
    arrivo = db.Column(db.Date, nullable=False, index=True)
    partenza = db.Column(db.Date, nullable=False, index=True)
    adulti = db.Column(db.Integer, default=2, nullable=False)
    bambini = db.Column(db.Integer, default=0, nullable=False)
    tipo_id = db.Column(db.Integer, db.ForeignKey('tipi_camera.id', ondelete='RESTRICT'), nullable=False)
    camera_id = db.Column(db.Integer, db.ForeignKey('camere.id', ondelete='SET NULL'), nullable=True)
    piano_id = db.Column(db.Integer, db.ForeignKey('piani_tariffari.id', ondelete='RESTRICT'), nullable=False)
    canale_id = db.Column(db.Integer, db.ForeignKey('canali.id', ondelete='RESTRICT'), nullable=False)
    stato = db.Column(db.String(12), default='confermata', nullable=False, index=True)
    opzione_fino = db.Column(db.Date, nullable=True)
    importo = db.Column(db.Float, default=0)                 # soggiorno (camera + colazione), IVA inclusa
    caparra = db.Column(db.Float, default=0)                 # richiesta alla conferma
    penale = db.Column(db.Float, default=0)                  # trattenuta in caso di cancellazione o no show
    gruppo = db.Column(db.String(80), default='')
    rif_canale = db.Column(db.String(40), default='')
    note = db.Column(db.String(500), default='')
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    cancellata_il = db.Column(db.DateTime, nullable=True)
    checkin_il = db.Column(db.DateTime, nullable=True)
    checkout_il = db.Column(db.DateTime, nullable=True)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'codice', name='uq_prenotazione_spazio_codice'),)

    ospite = db.relationship('Ospite', lazy='joined')
    tipo = db.relationship('TipoCamera', lazy='joined')
    camera = db.relationship('Camera', lazy='joined')
    piano = db.relationship('PianoTariffario', lazy='joined')
    canale = db.relationship('Canale', lazy='joined')
    notti_vendute = db.relationship('NotteVenduta', cascade='all, delete-orphan', order_by='NotteVenduta.data')
    addebiti = db.relationship('Addebito', cascade='all, delete-orphan', order_by='Addebito.data')
    pagamenti = db.relationship('Pagamento', cascade='all, delete-orphan', order_by='Pagamento.data')
    alloggiati = db.relationship('Alloggiato', cascade='all, delete-orphan', order_by='Alloggiato.id')

    @property
    def notti(self):
        return (self.partenza - self.arrivo).days

    @property
    def persone(self):
        return (self.adulti or 0) + (self.bambini or 0)


class NotteVenduta(PerSpazio, db.Model):
    """Una notte del soggiorno con il suo prezzo: base di occupazione, ADR, RevPAR e ricavi per data."""
    __tablename__ = 'notti_vendute'
    id = db.Column(db.Integer, primary_key=True)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id', ondelete='CASCADE'), nullable=False, index=True)
    data = db.Column(db.Date, nullable=False, index=True)
    prezzo = db.Column(db.Float, default=0)                  # camera + colazione, IVA inclusa
    colazione = db.Column(db.Float, default=0)               # di cui colazione


REP_ADDEBITO = {'colazione': 'Colazione', 'bar': 'Bar e minibar', 'ristorante': 'Ristorante', 'servizi': 'Servizi (parcheggio, transfer, lavanderia)',
                'extra': 'Altro'}


class Addebito(PerSpazio, db.Model):
    __tablename__ = 'addebiti'
    id = db.Column(db.Integer, primary_key=True)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id', ondelete='CASCADE'), nullable=False, index=True)
    data = db.Column(db.Date, nullable=False)
    descrizione = db.Column(db.String(120), nullable=False)
    reparto = db.Column(db.String(12), default='extra')
    quantita = db.Column(db.Float, default=1)
    prezzo = db.Column(db.Float, default=0)                  # unitario, IVA inclusa
    iva_pct = db.Column(db.Float, default=10)
    costo = db.Column(db.Float, default=0)                   # unitario: costo variabile per il margine

    @property
    def totale(self):
        return round((self.quantita or 0) * (self.prezzo or 0), 2)


class StornoAddebitoLab(PerSpazio, db.Model):
    """Relazione immutabile tra la riga originale e la rettifica: nessuna colonna legacy."""
    __tablename__ = 'storni_addebiti_lab'
    id = db.Column(db.Integer, primary_key=True)
    originale_id = db.Column(db.Integer, db.ForeignKey('addebiti.id', ondelete='CASCADE'), nullable=False, unique=True)
    storno_id = db.Column(db.Integer, db.ForeignKey('addebiti.id', ondelete='CASCADE'), nullable=False, unique=True)
    motivo = db.Column(db.String(500), nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.CheckConstraint('originale_id <> storno_id'),)


METODI = {'contanti': 'Contanti', 'carta': 'Carta', 'bonifico': 'Bonifico', 'ota': 'Incassato dal portale', 'altro': 'Altro'}


class Pagamento(PerSpazio, db.Model):
    __tablename__ = 'pagamenti'
    id = db.Column(db.Integer, primary_key=True)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id', ondelete='CASCADE'), nullable=False, index=True)
    data = db.Column(db.Date, nullable=False)
    importo = db.Column(db.Float, nullable=False)            # negativo = rimborso
    metodo = db.Column(db.String(12), default='carta')
    nota = db.Column(db.String(120), default='')


class InvioPagamento(PerSpazio, db.Model):
    """Chiave di idempotenza di un singolo invio di pagamento."""
    __tablename__ = 'invii_pagamento_lab'
    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(80), nullable=False)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id', ondelete='CASCADE'), nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'token'),)


class ValutazioneCorso(PerSpazio, db.Model):
    __tablename__ = 'valutazioni_corso_lab'
    id = db.Column(db.Integer, primary_key=True)
    voto = db.Column(db.Float, nullable=True)
    stato = db.Column(db.String(30), nullable=False, default='in corso')
    commento = db.Column(db.String(1000), default='')
    aggiornata = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('spazio_id'),)


class ChiusuraGiornataLab(PerSpazio, db.Model):
    __tablename__ = 'chiusure_giornata_lab'
    id = db.Column(db.Integer, primary_key=True)
    giorno = db.Column(db.Date, nullable=False)
    snapshot = db.Column(db.Text, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','giorno'),)


class RettificaDocumentoLab(PerSpazio, db.Model):
    """Annotazione di annullo didattico, separata dal documento immutabile."""
    __tablename__ = 'rettifiche_documenti_lab'
    id = db.Column(db.Integer, primary_key=True)
    documento_id = db.Column(db.Integer, db.ForeignKey('documenti_lab.id', ondelete='CASCADE'), nullable=False, unique=True)
    motivo = db.Column(db.String(240), nullable=False)
    data = db.Column(db.Date, nullable=False, default=date.today)


class Alloggiato(PerSpazio, db.Model):
    """Persona alloggiata, per la comunicazione alla Questura (Alloggiati Web) e l'imposta di soggiorno."""
    __tablename__ = 'alloggiati'
    id = db.Column(db.Integer, primary_key=True)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id', ondelete='CASCADE'), nullable=False, index=True)
    tipo = db.Column(db.String(2), default='16')             # 16 ospite singolo, 17 capofamiglia, 18 capogruppo, 19 familiare, 20 membro gruppo
    cognome = db.Column(db.String(60), nullable=False)
    nome = db.Column(db.String(60), nullable=False)
    sesso = db.Column(db.String(1), default='')
    data_nascita = db.Column(db.Date, nullable=True)
    luogo_nascita = db.Column(db.String(80), default='')
    provincia_nascita = db.Column(db.String(4), default='')
    stato_nascita = db.Column(db.String(60), default='')
    cittadinanza = db.Column(db.String(60), default='')
    tipo_documento = db.Column(db.String(30), default='')
    numero_documento = db.Column(db.String(30), default='')
    luogo_rilascio = db.Column(db.String(80), default='')
    esente_tassa = db.Column(db.Boolean, default=False)
    motivo_esenzione = db.Column(db.String(60), default='')


class ResidenzaLab(PerSpazio, db.Model):
    """Dato statistico distinto da cittadinanza e nazionalità."""
    __tablename__ = 'residenze_lab'
    id = db.Column(db.Integer, primary_key=True)
    alloggiato_id = db.Column(db.Integer, db.ForeignKey('alloggiati.id', ondelete='CASCADE'), nullable=False, unique=True)
    paese = db.Column(db.String(80), nullable=False)
    regione = db.Column(db.String(80), default='')


class DocumentoLab(PerSpazio, db.Model):
    """Documento fiscale simulato, immutabile e non trasmesso.
    Una prenotazione può averne più d'uno: ogni annullato resta in archivio e il successivo ha un numero nuovo (-R1, -R2…).
    Il numero unico nello spazio impedisce anche la doppia emissione simultanea."""
    __tablename__ = 'documenti_lab'
    id = db.Column(db.Integer, primary_key=True)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id', ondelete='CASCADE'), nullable=False)
    numero = db.Column(db.String(40), nullable=False)
    data = db.Column(db.Date, nullable=False, default=date.today)
    snapshot = db.Column(db.Text, nullable=False)
    __table_args__ = (db.Index('ix_documenti_lab_prenotazione', 'prenotazione_id'), db.UniqueConstraint('spazio_id','numero'))


class OTAEvento(PerSpazio, db.Model):
    """Eventi simulati di sincronizzazione OTA: non sono chiamate a portali reali."""
    __tablename__ = 'ota_eventi'
    id = db.Column(db.Integer, primary_key=True)
    canale_id = db.Column(db.Integer, db.ForeignKey('canali.id', ondelete='CASCADE'), nullable=False, index=True)
    tipo = db.Column(db.String(16), nullable=False)  # ari | errore | recupero
    stato = db.Column(db.String(16), nullable=False)  # inviato | errore | risolto
    messaggio = db.Column(db.String(240), nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    risolto_il = db.Column(db.DateTime, nullable=True)
    canale = db.relationship('Canale')


class TentativoAccesso(db.Model):
    """Tentativi falliti: chiave pseudonimizzata, finestra breve; nessuna password o IP in chiaro."""
    __tablename__ = "tentativi_accesso"
    id = db.Column(db.Integer, primary_key=True)
    chiave = db.Column(db.String(64), nullable=False, index=True)
    il = db.Column(db.DateTime, nullable=False, index=True)


class NotaCreditoLab(PerSpazio, db.Model):
    """Nota di credito didattica separata dallo snapshot originale."""
    __tablename__ = 'note_credito_lab'
    id = db.Column(db.Integer, primary_key=True)
    documento_id = db.Column(db.Integer, db.ForeignKey('documenti_lab.id', ondelete='RESTRICT'), nullable=False, index=True)
    numero = db.Column(db.String(80), nullable=False)
    importo = db.Column(db.Numeric(12, 2), nullable=False)
    motivo = db.Column(db.String(240), nullable=False)
    data = db.Column(db.Date, nullable=False, default=date.today)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'numero'), db.CheckConstraint('importo > 0'))


class EsitoFiscaleLab(PerSpazio, db.Model):
    """Registro locale degli esiti simulati: nessuna chiamata a SdI."""
    __tablename__ = 'esiti_fiscali_lab'
    id = db.Column(db.Integer, primary_key=True)
    documento_id = db.Column(db.Integer, db.ForeignKey('documenti_lab.id', ondelete='RESTRICT'), nullable=False, index=True)
    stato = db.Column(db.String(20), nullable=False)
    motivo = db.Column(db.String(240), nullable=False)
    creato_il = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class DettaglioCreditoLab(PerSpazio, db.Model):
    """Ripartizione IVA immutabile della nota didattica."""
    __tablename__ = 'dettagli_credito_lab'
    id = db.Column(db.Integer, primary_key=True)
    nota_id = db.Column(db.Integer, db.ForeignKey('note_credito_lab.id', ondelete='RESTRICT'), nullable=False, unique=True)
    aliquota = db.Column(db.Numeric(6, 2), nullable=False)
    imponibile = db.Column(db.Numeric(12, 2), nullable=False)
    iva = db.Column(db.Numeric(12, 2), nullable=False)


class OperazioneFiscaleLab(PerSpazio, db.Model):
    """Registro anti-doppio invio, aggiuntivo: nessuna colonna sulle tabelle preesistenti."""
    __tablename__ = 'operazioni_fiscali_lab'
    id = db.Column(db.Integer, primary_key=True)
    documento_id = db.Column(db.Integer, db.ForeignKey('documenti_lab.id', ondelete='RESTRICT'), nullable=False, index=True)
    token = db.Column(db.String(32), nullable=False)
    azione = db.Column(db.String(12), nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'token'),)


class EvidenzaAvanzataLab(PerSpazio, db.Model):
    """Conferme verificate per allievo e blocco, separate dai 41 passi storici."""
    __tablename__ = 'evidenze_avanzate_lab'
    id = db.Column(db.Integer, primary_key=True)
    utente_id = db.Column(db.Integer, nullable=False, index=True)
    blocco = db.Column(db.String(8), nullable=False)
    evidenza = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'utente_id', 'blocco'),)


class TurnoCassaLab(PerSpazio, db.Model):
    """Un turno giornaliero LAB per spazio; chiusura immutabile dopo il conteggio."""
    __tablename__ = 'turni_cassa_lab'
    id = db.Column(db.Integer, primary_key=True)
    giorno = db.Column(db.Date, nullable=False)
    fondo = db.Column(db.Numeric(12, 2), nullable=False)
    aperto_da = db.Column(db.Integer, nullable=False)
    aperto_il = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    chiuso_il = db.Column(db.DateTime)
    snapshot = db.Column(db.Text)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'giorno'), db.CheckConstraint('fondo >= 0'))


class RettificaCassaLab(PerSpazio, db.Model):
    """Annotazione dopo la chiusura: non riscrive il turno né i pagamenti."""
    __tablename__ = 'rettifiche_cassa_lab'
    id = db.Column(db.Integer, primary_key=True)
    turno_id = db.Column(db.Integer, db.ForeignKey('turni_cassa_lab.id', ondelete='RESTRICT'), nullable=False, index=True)
    token = db.Column(db.String(32), nullable=False)
    metodo = db.Column(db.String(12), nullable=False)
    importo = db.Column(db.Numeric(12, 2), nullable=False)
    motivo = db.Column(db.String(240), nullable=False)
    utente_id = db.Column(db.Integer, nullable=False)
    creato_il = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'token'), db.CheckConstraint('importo != 0'))


class ContoPaganteLab(PerSpazio, db.Model):
    """Conto pagante H3; non modifica gli addebiti originali."""
    __tablename__ = 'conti_paganti_lab'
    id = db.Column(db.Integer, primary_key=True)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id', ondelete='RESTRICT'), nullable=False, index=True)
    intestatario = db.Column(db.String(120), nullable=False)
    chiuso_il = db.Column(db.DateTime, nullable=True)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'prenotazione_id', 'intestatario'),)


class QuotaAddebitoLab(PerSpazio, db.Model):
    """Allocazione in centesimi di un extra esistente; nessun nuovo ricavo."""
    __tablename__ = 'quote_addebito_lab'
    id = db.Column(db.Integer, primary_key=True)
    conto_id = db.Column(db.Integer, db.ForeignKey('conti_paganti_lab.id', ondelete='RESTRICT'), nullable=False, index=True)
    addebito_id = db.Column(db.Integer, db.ForeignKey('addebiti.id', ondelete='RESTRICT'), nullable=False, index=True)
    centesimi = db.Column(db.Integer, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'conto_id', 'addebito_id'), db.CheckConstraint('centesimi >= 0'))


class QuotaNotteLab(PerSpazio, db.Model):
    """Ripartizione del prezzo di una notte senza duplicare il ricavo."""
    __tablename__ = 'quote_notti_lab'
    id = db.Column(db.Integer, primary_key=True)
    conto_id = db.Column(db.Integer, db.ForeignKey('conti_paganti_lab.id', ondelete='RESTRICT'), nullable=False, index=True)
    notte_id = db.Column(db.Integer, db.ForeignKey('notti_vendute.id', ondelete='RESTRICT'), nullable=False, index=True)
    centesimi = db.Column(db.Integer, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'conto_id', 'notte_id'), db.CheckConstraint('centesimi >= 0'))


class QuotaSaldoLab(PerSpazio, db.Model):
    """Attribuzione didattica di tassa e incassi già presenti nel PMS."""
    __tablename__ = 'quote_saldo_lab'
    id = db.Column(db.Integer, primary_key=True)
    conto_id = db.Column(db.Integer, db.ForeignKey('conti_paganti_lab.id', ondelete='RESTRICT'), nullable=False, unique=True)
    tassa = db.Column(db.Integer, nullable=False, default=0)
    incassi = db.Column(db.Integer, nullable=False, default=0)
    __table_args__ = (db.CheckConstraint('tassa >= 0'),)


class DocumentoPaganteLab(PerSpazio, db.Model):
    """Fotografia individuale LAB, non inviata a sistemi fiscali."""
    __tablename__ = 'documenti_paganti_lab'
    id = db.Column(db.Integer, primary_key=True)
    conto_id = db.Column(db.Integer, db.ForeignKey('conti_paganti_lab.id', ondelete='RESTRICT'), nullable=False, unique=True)
    numero = db.Column(db.String(80), nullable=False)
    snapshot = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'numero'),)


class TentativoH3Lab(PerSpazio, db.Model):
    __tablename__ = 'tentativi_h3_lab'
    id = db.Column(db.Integer, primary_key=True)
    utente_id = db.Column(db.Integer, nullable=False, index=True)
    prenotazione_id = db.Column(db.Integer, nullable=False)
    azione = db.Column(db.String(20), nullable=False)
    riuscito = db.Column(db.Boolean, nullable=False)
    motivo = db.Column(db.String(240), nullable=False, default='')
    creato_il = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


# Laboratori H4-H9: registri separati dal PMS storico.
class GruppoLab(PerSpazio, db.Model):
    __tablename__ = 'gruppi_lab'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(120), nullable=False)
    referente = db.Column(db.String(120), nullable=False)
    arrivo = db.Column(db.Date, nullable=False)
    partenza = db.Column(db.Date, nullable=False)
    opzione_fino = db.Column(db.Date, nullable=False)
    stato = db.Column(db.String(20), nullable=False, default='opzione')
    __table_args__ = (db.CheckConstraint('partenza > arrivo'), db.CheckConstraint("stato IN ('opzione','confermato','annullato','chiuso')"))

class GruppoPrenotazioneLab(PerSpazio, db.Model):
    __tablename__ = 'gruppi_prenotazioni_lab'
    id = db.Column(db.Integer, primary_key=True)
    gruppo_id = db.Column(db.Integer, db.ForeignKey('gruppi_lab.id', ondelete='CASCADE'), nullable=False)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id', ondelete='RESTRICT'), nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','prenotazione_id'),)

class ContrattoAgenziaLab(PerSpazio, db.Model):
    __tablename__ = 'contratti_agenzia_lab'
    id = db.Column(db.Integer, primary_key=True)
    agenzia = db.Column(db.String(120), nullable=False)
    tipo_id = db.Column(db.Integer, db.ForeignKey('tipi_camera.id'), nullable=False)
    dal = db.Column(db.Date, nullable=False)
    al = db.Column(db.Date, nullable=False)
    quota = db.Column(db.Integer, nullable=False)
    release = db.Column(db.Integer, nullable=False)
    commissione_pct = db.Column(db.Numeric(5,2), nullable=False)
    __table_args__ = (db.CheckConstraint('al > dal'), db.CheckConstraint('quota >= 0 AND release >= 0'), db.CheckConstraint('commissione_pct BETWEEN 0 AND 100'))

class ManutenzioneLab(PerSpazio, db.Model):
    __tablename__ = 'manutenzioni_lab'
    id = db.Column(db.Integer, primary_key=True)
    camera_id = db.Column(db.Integer, db.ForeignKey('camere.id'), nullable=False)
    dal = db.Column(db.Date, nullable=False)
    al = db.Column(db.Date, nullable=False)
    descrizione = db.Column(db.String(500), nullable=False)
    assegnatario = db.Column(db.String(120), nullable=False)
    priorita = db.Column(db.String(20), nullable=False)
    costo = db.Column(db.Numeric(12,2), nullable=False, default=0)
    stato = db.Column(db.String(20), nullable=False, default='aperto')
    __table_args__ = (db.CheckConstraint('al > dal AND costo >= 0'), db.CheckConstraint("priorita IN ('bassa','media','alta')"))

class ComandaLab(PerSpazio, db.Model):
    __tablename__ = 'comande_lab'
    id = db.Column(db.Integer, primary_key=True)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id'), nullable=True)
    righe_json = db.Column(db.Text, nullable=False)
    totale = db.Column(db.Numeric(12,2), nullable=False)
    modalita = db.Column(db.String(20), nullable=False)
    stato = db.Column(db.String(20), nullable=False, default='aperta')
    motivo_storno = db.Column(db.String(500), nullable=True)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.CheckConstraint('totale >= 0'), db.CheckConstraint("modalita IN ('immediato','camera')"))

class ProfiloOspiteLab(PerSpazio, db.Model):
    __tablename__ = 'profili_ospite_lab'
    id = db.Column(db.Integer, primary_key=True)
    ospite_id = db.Column(db.Integer, db.ForeignKey('ospiti.id'), nullable=False)
    preferenze = db.Column(db.String(500), default='', nullable=False)
    consenso_marketing = db.Column(db.Boolean, default=False, nullable=False)
    consenso_il = db.Column(db.DateTime, nullable=True)
    __table_args__ = (db.UniqueConstraint('spazio_id','ospite_id'), db.CheckConstraint('NOT consenso_marketing OR consenso_il IS NOT NULL'))

class ExportIstatLab(PerSpazio, db.Model):
    __tablename__ = 'export_istat_lab'
    id = db.Column(db.Integer, primary_key=True)
    dal = db.Column(db.Date, nullable=False)
    al = db.Column(db.Date, nullable=False)
    contenuto_csv = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.CheckConstraint('al > dal'),)


class ConsuntivoManutenzioneLab(PerSpazio, db.Model):
    __tablename__ = 'consuntivi_manutenzione_lab'
    id = db.Column(db.Integer, primary_key=True)
    intervento_id = db.Column(db.Integer, db.ForeignKey('manutenzioni_lab.id', ondelete='RESTRICT'), nullable=False)
    costo = db.Column(db.Numeric(12,2), nullable=False)
    chiuso_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','intervento_id'), db.CheckConstraint('costo >= 0'))


class TentativoH6Lab(PerSpazio, db.Model):
    __tablename__ = 'tentativi_h6_lab'
    id = db.Column(db.Integer, primary_key=True)
    utente_id = db.Column(db.Integer, db.ForeignKey('utenti.id'), nullable=False)
    intervento_id = db.Column(db.Integer, db.ForeignKey('manutenzioni_lab.id'), nullable=False)
    punti = db.Column(db.Integer, nullable=False)
    esiti = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.CheckConstraint('punti BETWEEN 0 AND 100'),)


class MovimentoPosLab(PerSpazio, db.Model):
    __tablename__ = 'movimenti_pos_lab'
    id = db.Column(db.Integer, primary_key=True)
    comanda_id = db.Column(db.Integer, db.ForeignKey('comande_lab.id'), nullable=False)
    giorno = db.Column(db.Date, nullable=False)
    metodo = db.Column(db.String(20), nullable=False)
    tipo = db.Column(db.String(10), nullable=False)
    importo = db.Column(db.Numeric(12,2), nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','comanda_id','tipo'),
        db.CheckConstraint("(tipo = 'incasso' AND importo > 0) OR (tipo = 'storno' AND importo < 0)"))


class ProdottoPosLab(PerSpazio, db.Model):
    __tablename__ = 'prodotti_pos_lab'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(80), nullable=False)
    prezzo = db.Column(db.Numeric(12,2), nullable=False)
    iva = db.Column(db.Numeric(5,2), nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','nome'), db.CheckConstraint('prezzo > 0 AND iva BETWEEN 0 AND 100'))

class TentativoH7Lab(PerSpazio, db.Model):
    __tablename__ = 'tentativi_h7_lab'
    id = db.Column(db.Integer, primary_key=True)
    utente_id = db.Column(db.Integer, db.ForeignKey('utenti.id'), nullable=False)
    punti = db.Column(db.Integer, nullable=False)
    esiti = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.CheckConstraint('punti BETWEEN 0 AND 100'),)


class RoomingGruppoLab(PerSpazio, db.Model):
    __tablename__ = 'rooming_gruppi_lab'
    id = db.Column(db.Integer, primary_key=True)
    gruppo_id = db.Column(db.Integer, db.ForeignKey('gruppi_lab.id'), nullable=False)
    contenuto = db.Column(db.Text, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','gruppo_id'),)


class TentativoH4Lab(PerSpazio, db.Model):
    __tablename__ = 'tentativi_h4_lab'
    id = db.Column(db.Integer, primary_key=True)
    utente_id = db.Column(db.Integer, db.ForeignKey('utenti.id'), nullable=False)
    gruppo_id = db.Column(db.Integer, db.ForeignKey('gruppi_lab.id'), nullable=False)
    punti = db.Column(db.Integer, nullable=False)
    esiti = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.CheckConstraint('punti BETWEEN 0 AND 100'),)


class DocumentoGruppoLab(PerSpazio, db.Model):
    __tablename__ = 'documenti_gruppo_lab'
    id = db.Column(db.Integer, primary_key=True)
    gruppo_id = db.Column(db.Integer, db.ForeignKey('gruppi_lab.id'), nullable=False)
    numero = db.Column(db.String(80), nullable=False)
    snapshot = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','numero'),)


class PrenotazioneAgenziaLab(PerSpazio, db.Model):
    __tablename__ = 'prenotazioni_agenzia_lab'
    id = db.Column(db.Integer, primary_key=True)
    contratto_id = db.Column(db.Integer, db.ForeignKey('contratti_agenzia_lab.id'), nullable=False)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id'), nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','prenotazione_id'),)

class TentativoH5Lab(PerSpazio, db.Model):
    __tablename__ = 'tentativi_h5_lab'
    id = db.Column(db.Integer, primary_key=True)
    utente_id = db.Column(db.Integer, db.ForeignKey('utenti.id'), nullable=False)
    contratto_id = db.Column(db.Integer, db.ForeignKey('contratti_agenzia_lab.id'), nullable=False)
    punti = db.Column(db.Integer, nullable=False)
    esiti = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.CheckConstraint('punti BETWEEN 0 AND 100'),)


class TentativoH8Lab(PerSpazio, db.Model):
    __tablename__ = 'tentativi_h8_lab'
    id = db.Column(db.Integer, primary_key=True)
    utente_id = db.Column(db.Integer, db.ForeignKey('utenti.id'), nullable=False)
    ospite_id = db.Column(db.Integer, db.ForeignKey('ospiti.id'), nullable=False)
    punti = db.Column(db.Integer, nullable=False)
    esiti = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.CheckConstraint('punti BETWEEN 0 AND 100'),)

class EventoConsensoH8Lab(PerSpazio, db.Model):
    __tablename__ = 'eventi_consenso_h8_lab'
    id = db.Column(db.Integer, primary_key=True)
    ospite_id = db.Column(db.Integer, db.ForeignKey('ospiti.id'), nullable=False)
    utente_id = db.Column(db.Integer, db.ForeignKey('utenti.id'), nullable=False)
    consenso = db.Column(db.Boolean, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class TentativoH9Lab(PerSpazio, db.Model):
    __tablename__ = 'tentativi_h9_lab'
    id = db.Column(db.Integer, primary_key=True)
    utente_id = db.Column(db.Integer, db.ForeignKey('utenti.id'), nullable=False)
    export_id = db.Column(db.Integer, db.ForeignKey('export_istat_lab.id'), nullable=False)
    punti = db.Column(db.Integer, nullable=False)
    esiti = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.CheckConstraint('punti BETWEEN 0 AND 100'),)


class PartitaAgenziaLab(PerSpazio, db.Model):
    __tablename__ = 'partite_agenzia_lab'
    id = db.Column(db.Integer, primary_key=True)
    contratto_id = db.Column(db.Integer, db.ForeignKey('contratti_agenzia_lab.id'), nullable=False)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id'), nullable=False)
    base = db.Column(db.Numeric(12,2), nullable=False)
    commissione = db.Column(db.Numeric(12,2), nullable=False)
    iva = db.Column(db.Numeric(12,2), nullable=False)
    aliquota = db.Column(db.Numeric(5,2), nullable=False)
    fonte = db.Column(db.String(200), nullable=False)
    scadenza = db.Column(db.Date, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','prenotazione_id'),db.CheckConstraint('base >= commissione + iva AND commissione >= 0 AND iva >= 0'))

class IncassoAgenziaLab(PerSpazio, db.Model):
    __tablename__ = 'incassi_agenzia_lab'
    id = db.Column(db.Integer, primary_key=True)
    partita_id = db.Column(db.Integer, db.ForeignKey('partite_agenzia_lab.id'), nullable=False)
    data = db.Column(db.Date, nullable=False)
    importo = db.Column(db.Numeric(12,2), nullable=False)
    riferimento = db.Column(db.String(120), nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','riferimento'),db.CheckConstraint('importo > 0'))


class MovimentoBancaH5Lab(PerSpazio, db.Model):
    __tablename__ = 'movimenti_banca_h5_lab'
    id = db.Column(db.Integer, primary_key=True)
    data = db.Column(db.Date, nullable=False)
    riferimento = db.Column(db.String(120), nullable=False)
    importo = db.Column(db.Numeric(12,2), nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','riferimento'),db.CheckConstraint('importo > 0'))

class AbbinamentoBancaH5Lab(PerSpazio, db.Model):
    __tablename__ = 'abbinamenti_banca_h5_lab'
    id = db.Column(db.Integer, primary_key=True)
    movimento_id = db.Column(db.Integer, db.ForeignKey('movimenti_banca_h5_lab.id'), nullable=False)
    incasso_id = db.Column(db.Integer, db.ForeignKey('incassi_agenzia_lab.id'), nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','movimento_id'),db.UniqueConstraint('spazio_id','incasso_id'))


class StornoBancaH5Lab(PerSpazio, db.Model):
    __tablename__ = 'storni_banca_h5_lab'
    id = db.Column(db.Integer, primary_key=True)
    movimento_id = db.Column(db.Integer, nullable=False)
    incasso_id = db.Column(db.Integer, nullable=False)
    motivo = db.Column(db.String(500), nullable=False)
    utente_id = db.Column(db.Integer, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class StornoIncassoH5Lab(PerSpazio, db.Model):
    __tablename__ = 'storni_incasso_h5_lab'
    id = db.Column(db.Integer, primary_key=True)
    incasso_id = db.Column(db.Integer, db.ForeignKey('incassi_agenzia_lab.id'), nullable=False)
    motivo = db.Column(db.String(500), nullable=False)
    utente_id = db.Column(db.Integer, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','incasso_id'),)

class QuotaBonificoH5Lab(PerSpazio, db.Model):
    __tablename__ = 'quote_bonifico_h5_lab'
    id = db.Column(db.Integer, primary_key=True)
    movimento_id = db.Column(db.Integer, db.ForeignKey('movimenti_banca_h5_lab.id'), nullable=False)
    incasso_id = db.Column(db.Integer, db.ForeignKey('incassi_agenzia_lab.id'), nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','incasso_id'),)


# ---------------- Listino Academy (Parte B, solo tabelle additive) ----------------

class StagioneAcademy(PerSpazio, db.Model):
    __tablename__ = 'academy_stagioni_listino'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(80), nullable=False)
    dal = db.Column(db.Date, nullable=False)
    al = db.Column(db.Date, nullable=False)  # inclusa
    priorita = db.Column(db.Integer, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','nome'), db.CheckConstraint('al >= dal AND priorita BETWEEN 0 AND 999'),)


class TariffaAcademy(PerSpazio, db.Model):
    __tablename__ = 'academy_tariffe_listino'
    id = db.Column(db.Integer, primary_key=True)
    stagione_id = db.Column(db.Integer, db.ForeignKey('academy_stagioni_listino.id', ondelete='CASCADE'), nullable=False)
    tipo_id = db.Column(db.Integer, db.ForeignKey('tipi_camera.id', ondelete='CASCADE'), nullable=False)
    piano_id = db.Column(db.Integer, db.ForeignKey('piani_tariffari.id', ondelete='CASCADE'), nullable=False)
    prezzo = db.Column(db.Numeric(12,2), nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','stagione_id','tipo_id','piano_id'), db.CheckConstraint('prezzo > 0'),)


class ChiusuraPartenzaAcademy(PerSpazio, db.Model):
    __tablename__ = 'academy_chiusure_partenza'
    id = db.Column(db.Integer, primary_key=True)
    tipo_id = db.Column(db.Integer, db.ForeignKey('tipi_camera.id', ondelete='CASCADE'), nullable=False)
    data = db.Column(db.Date, nullable=False)
    chiusa = db.Column(db.Boolean, nullable=False, default=True)
    __table_args__ = (db.UniqueConstraint('spazio_id','tipo_id','data'),)


class StopSaleCanaleAcademy(PerSpazio, db.Model):
    __tablename__ = 'academy_stop_canale'
    id = db.Column(db.Integer, primary_key=True)
    tipo_id = db.Column(db.Integer, db.ForeignKey('tipi_camera.id', ondelete='CASCADE'), nullable=False)
    canale_id = db.Column(db.Integer, db.ForeignKey('canali.id', ondelete='CASCADE'), nullable=False)
    data = db.Column(db.Date, nullable=False)
    chiuso = db.Column(db.Boolean, nullable=False, default=True)
    __table_args__ = (db.UniqueConstraint('spazio_id','tipo_id','canale_id','data'),)


class CopiaTariffeAcademy(PerSpazio, db.Model):
    __tablename__ = 'academy_copie_listino'
    id = db.Column(db.Integer, primary_key=True)
    origine_id = db.Column(db.Integer, db.ForeignKey('academy_stagioni_listino.id', ondelete='CASCADE'), nullable=False)
    destinazione_id = db.Column(db.Integer, db.ForeignKey('academy_stagioni_listino.id', ondelete='CASCADE'), nullable=False)
    snapshot = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class CasoAcademyB(PerSpazio, db.Model):
    __tablename__ = 'academy_casi_b'
    id = db.Column(db.Integer, primary_key=True)
    dati = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id', name='uq_academy_caso_b'),)


class CasoSettimanaAcademy(PerSpazio, db.Model):
    """Settimana di lavoro: pratiche preparate una sola volta e data del primo turno."""
    __tablename__ = 'academy_casi_settimana'
    id = db.Column(db.Integer, primary_key=True)
    dati = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id', name='uq_academy_caso_settimana'),)


class AttivitaAcademy(PerSpazio, db.Model):
    """Presenza dell'allievo nel gestionale: ultima pagina aperta e tempo di lavoro stimato."""
    __tablename__ = 'academy_attivita'
    id = db.Column(db.Integer, primary_key=True)
    utente_id = db.Column(db.Integer, db.ForeignKey('utenti.id', ondelete='CASCADE'), nullable=False, unique=True)
    ultimo = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    secondi = db.Column(db.Integer, default=0, nullable=False)


class TentativoAcademy(PerSpazio, db.Model):
    """Ogni Verifica premuta: serve al docente per capire dove l'allievo si è fermato."""
    __tablename__ = 'academy_tentativi'
    id = db.Column(db.Integer, primary_key=True)
    utente_id = db.Column(db.Integer, db.ForeignKey('utenti.id', ondelete='CASCADE'), nullable=False, index=True)
    codice = db.Column(db.String(3), nullable=False)
    riuscito = db.Column(db.Boolean, nullable=False)
    messaggio = db.Column(db.String(600), default='', nullable=False)
    il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


# Parte C: registri didattici separati dal giornale fiscale e dai movimenti di cassa.
class DocumentoAcademyC(PerSpazio, db.Model):
    __tablename__ = 'academy_documenti_c'
    id = db.Column(db.Integer, primary_key=True)
    codice = db.Column(db.String(3), nullable=False)
    numero = db.Column(db.String(40), nullable=False)
    giorno = db.Column(db.Date, nullable=False)
    snapshot = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id','codice'), db.UniqueConstraint('spazio_id','numero'),
                      db.CheckConstraint("codice IN ('C01','C04','C05')"),)


class ValutazioneAcademyC(PerSpazio, db.Model):
    __tablename__ = 'academy_valutazioni_c'
    id = db.Column(db.Integer, primary_key=True)
    utente_id = db.Column(db.Integer, db.ForeignKey('utenti.id', ondelete='CASCADE'), nullable=False, index=True)
    tipo = db.Column(db.String(8), nullable=False)
    giorno = db.Column(db.Date, nullable=False)
    punteggio = db.Column(db.Integer, nullable=False)
    massimo = db.Column(db.Integer, nullable=False)
    superata = db.Column(db.Boolean, nullable=False)
    evidenza = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.CheckConstraint("tipo IN ('quiz','prova')"),
                      db.CheckConstraint('punteggio >= 0 AND punteggio <= massimo AND massimo > 0'),)


# ---------------- vendita diretta e ospite online (solo tabelle nuove) ----------------

class SitoPrenotazioni(PerSpazio, db.Model):
    """Pagina pubblica di prenotazione della struttura: spenta finché la direzione non la accende."""
    __tablename__ = 'sito_prenotazioni'
    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(40), nullable=False, unique=True)
    attivo = db.Column(db.Boolean, nullable=False, default=False)
    descrizione = db.Column(db.String(600), default='')
    indirizzo = db.Column(db.String(200), default='')
    telefono = db.Column(db.String(40), default='')
    email = db.Column(db.String(200), default='')
    url_privacy = db.Column(db.String(300), default='')
    istruzioni_caparra = db.Column(db.String(500), default='')
    invio_auto = db.Column(db.Boolean, nullable=False, default=False)   # conferma spedita da sola alla prenotazione dal sito
    __table_args__ = (db.UniqueConstraint('spazio_id', name='uq_sito_spazio'),)


class LinkOspite(PerSpazio, db.Model):
    """Link personale dell'ospite per accettare il preventivo o fare il check-in online."""
    __tablename__ = 'link_ospite'
    id = db.Column(db.Integer, primary_key=True)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id', ondelete='CASCADE'), nullable=False, index=True)
    tipo = db.Column(db.String(12), nullable=False)          # preventivo | checkin
    token = db.Column(db.String(40), nullable=False, unique=True)
    scade = db.Column(db.Date, nullable=False)               # compreso
    __table_args__ = (db.UniqueConstraint('prenotazione_id', 'tipo', name='uq_link_ospite'),)


class CheckinOnline(PerSpazio, db.Model):
    """Dati mandati dall'ospite, in attesa della reception. Dopo la registrazione (o se non servono più) si svuotano."""
    __tablename__ = 'checkin_online'
    id = db.Column(db.Integer, primary_key=True)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id', ondelete='CASCADE'), nullable=False, unique=True)
    stato = db.Column(db.String(12), nullable=False, default='ricevuto')   # ricevuto | registrato | eliminato
    dati = db.Column(db.Text, nullable=False, default='')
    ora_arrivo = db.Column(db.String(5), default='')
    note = db.Column(db.String(300), default='')
    ricevuto_il = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class ModelloMessaggio(PerSpazio, db.Model):
    """Testo personalizzato dalla struttura; senza riga vale quello predefinito."""
    __tablename__ = 'modelli_messaggio'
    id = db.Column(db.Integer, primary_key=True)
    evento = db.Column(db.String(16), nullable=False)
    lingua = db.Column(db.String(2), nullable=False)
    oggetto = db.Column(db.String(200), nullable=False)
    testo = db.Column(db.Text, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'evento', 'lingua', name='uq_modello_messaggio'),)


class MessaggioOspite(PerSpazio, db.Model):
    """Messaggio preparato per l'ospite: si rilegge e poi si invia. Uno solo per evento e prenotazione."""
    __tablename__ = 'messaggi_ospite'
    id = db.Column(db.Integer, primary_key=True)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id', ondelete='CASCADE'), nullable=False, index=True)
    evento = db.Column(db.String(16), nullable=False)
    destinatario = db.Column(db.String(200), default='')
    oggetto = db.Column(db.String(200), nullable=False)
    testo = db.Column(db.Text, nullable=False)
    stato = db.Column(db.String(12), nullable=False, default='pronto')     # pronto | inviato | simulato | a_mano | errore
    creato_il = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    inviato_il = db.Column(db.DateTime, nullable=True)
    prenotazione = db.relationship('Prenotazione')
    __table_args__ = (db.UniqueConstraint('prenotazione_id', 'evento', name='uq_messaggio_evento'),)


class Concorrente(PerSpazio, db.Model):
    __tablename__ = 'concorrenti'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(80), nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'nome', name='uq_concorrente_nome'),)


class PrezzoConcorrente(PerSpazio, db.Model):
    """Prezzo pubblico letto per una notte; prezzo vuoto = esaurito o non in vendita."""
    __tablename__ = 'prezzi_concorrenti'
    id = db.Column(db.Integer, primary_key=True)
    concorrente_id = db.Column(db.Integer, db.ForeignKey('concorrenti.id', ondelete='CASCADE'), nullable=False)
    data = db.Column(db.Date, nullable=False, index=True)
    prezzo = db.Column(db.Float, nullable=False)
    rilevato_il = db.Column(db.Date, nullable=False)
    __table_args__ = (db.UniqueConstraint('concorrente_id', 'data', name='uq_prezzo_concorrente'),)


class ServizioExtra(PerSpazio, db.Model):
    """Servizio proposto a chi prenota dal sito."""
    __tablename__ = 'servizi_extra'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(80), nullable=False)
    nome_en = db.Column(db.String(80), default='')
    prezzo = db.Column(db.Float, nullable=False)
    unita = db.Column(db.String(14), nullable=False, default='soggiorno')   # soggiorno | notte | persona | persona_notte
    reparto = db.Column(db.String(12), nullable=False, default='servizi')
    iva_pct = db.Column(db.Float, nullable=False, default=22)
    costo = db.Column(db.Float, nullable=False, default=0)
    attivo = db.Column(db.Boolean, nullable=False, default=True)


class ServizioRichiesto(PerSpazio, db.Model):
    """Scelto dall'ospite sul sito, al prezzo di quel momento. La reception lo mette in conto."""
    __tablename__ = 'servizi_richiesti'
    id = db.Column(db.Integer, primary_key=True)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id', ondelete='CASCADE'), nullable=False, index=True)
    nome = db.Column(db.String(80), nullable=False)
    quantita = db.Column(db.Integer, nullable=False)
    prezzo = db.Column(db.Float, nullable=False)
    reparto = db.Column(db.String(12), nullable=False)
    iva_pct = db.Column(db.Float, nullable=False)
    costo = db.Column(db.Float, nullable=False, default=0)
    in_conto = db.Column(db.Boolean, nullable=False, default=False)


class CalendarioPortale(PerSpazio, db.Model):
    """Scambio di calendari iCal con un portale, per una tipologia."""
    __tablename__ = 'calendari_portale'
    id = db.Column(db.Integer, primary_key=True)
    canale_id = db.Column(db.Integer, db.ForeignKey('canali.id', ondelete='CASCADE'), nullable=False)
    tipo_id = db.Column(db.Integer, db.ForeignKey('tipi_camera.id', ondelete='CASCADE'), nullable=False)
    token = db.Column(db.String(40), nullable=False, unique=True)
    url = db.Column(db.String(500), default='')
    chiuse_come_prenotazioni = db.Column(db.Boolean, nullable=False, default=True)
    letto_il = db.Column(db.DateTime, nullable=True)
    esito = db.Column(db.String(300), default='')
    canale = db.relationship('Canale')
    tipo = db.relationship('TipoCamera')
    __table_args__ = (db.UniqueConstraint('canale_id', 'tipo_id', name='uq_calendario_portale'),)


# ---------------- hotel veri: incassi online, fatture elettroniche, Alloggiati Web ----------------

class IncassoOnline(PerSpazio, db.Model):
    """Pagina di pagamento dell'hotel (banca, Stripe, PayPal, Satispay…): il programma la apre, non vede le carte."""
    __tablename__ = 'incasso_online'
    id = db.Column(db.Integer, primary_key=True)
    url = db.Column(db.String(500), nullable=False, default='')
    __table_args__ = (db.UniqueConstraint('spazio_id', name='uq_incasso_spazio'),)


class DatiFattura(PerSpazio, db.Model):
    """Dati fiscali dell'hotel che emette."""
    __tablename__ = 'dati_fattura'
    id = db.Column(db.Integer, primary_key=True)
    denominazione = db.Column(db.String(80), default='')
    partita_iva = db.Column(db.String(11), default='')
    codice_fiscale = db.Column(db.String(16), default='')
    indirizzo = db.Column(db.String(60), default='')
    cap = db.Column(db.String(5), default='')
    comune = db.Column(db.String(60), default='')
    provincia = db.Column(db.String(2), default='')
    sezionale = db.Column(db.String(6), nullable=False, default='H')
    primo_numero = db.Column(db.Integer, nullable=False, default=1)
    __table_args__ = (db.UniqueConstraint('spazio_id', name='uq_dati_fattura_spazio'),)


class FatturaHotel(PerSpazio, db.Model):
    """Fattura elettronica: il file è pronto per l'intermediario, il programma non lo trasmette."""
    __tablename__ = 'fatture_hotel'
    id = db.Column(db.Integer, primary_key=True)
    prenotazione_id = db.Column(db.Integer, db.ForeignKey('prenotazioni.id', ondelete='RESTRICT'), nullable=False, index=True)
    tipo = db.Column(db.String(4), nullable=False)            # TD01 | TD04
    anno = db.Column(db.Integer, nullable=False)
    numero = db.Column(db.Integer, nullable=False)
    sezionale = db.Column(db.String(6), nullable=False)
    data = db.Column(db.Date, nullable=False)
    cliente = db.Column(db.String(160), nullable=False)
    totale = db.Column(db.Float, nullable=False)
    dati = db.Column(db.Text, nullable=False)
    xml = db.Column(db.Text, nullable=False)
    progressivo = db.Column(db.Integer, nullable=False)       # progressivo del file: cambia a ogni nuovo invio
    stato = db.Column(db.String(12), nullable=False, default='emessa')     # emessa | inviata | accettata | scartata
    storna_id = db.Column(db.Integer, db.ForeignKey('fatture_hotel.id', ondelete='RESTRICT'), nullable=True, unique=True)
    creata_il = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'sezionale', 'anno', 'numero', name='uq_fattura_numero'),
                      db.UniqueConstraint('spazio_id', 'progressivo', name='uq_fattura_progressivo'))

    @property
    def sigla(self):
        return f'{self.numero}/{self.sezionale}' if self.sezionale else str(self.numero)


class TabellaAlloggiati(PerSpazio, db.Model):
    """Tabelle ufficiali dei codici, scaricate dal portale con le credenziali dell'hotel."""
    __tablename__ = 'tabelle_alloggiati'
    id = db.Column(db.Integer, primary_key=True)
    tipo = db.Column(db.String(20), nullable=False)
    csv = db.Column(db.Text, nullable=False)
    aggiornata_il = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    __table_args__ = (db.UniqueConstraint('spazio_id', 'tipo', name='uq_tabella_alloggiati'),)


class SchedinaInviata(PerSpazio, db.Model):
    """Schedina acquisita (o con esito incerto): impedisce il doppio invio."""
    __tablename__ = 'schedine_inviate'
    id = db.Column(db.Integer, primary_key=True)
    alloggiato_id = db.Column(db.Integer, db.ForeignKey('alloggiati.id', ondelete='CASCADE'), nullable=False, unique=True)
    giorno = db.Column(db.Date, nullable=False)
    stato = db.Column(db.String(10), nullable=False)          # acquisita | incerta
    il = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class CasoAcademyE(PerSpazio, db.Model):
    """Caso della Parte E (hotel online), preparato una sola volta."""
    __tablename__ = 'academy_casi_e'
    id = db.Column(db.Integer, primary_key=True)
    dati = db.Column(db.Text, nullable=False)
    creato_il = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    __table_args__ = (db.UniqueConstraint('spazio_id', name='uq_academy_caso_e'),)
