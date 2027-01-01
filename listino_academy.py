"""Listino PMS Academy. Nessun servizio esterno e nessuna mutazione di notti già vendute."""
from datetime import date
from decimal import Decimal, InvalidOperation
import json
from flask import current_app
from itsdangerous import URLSafeTimedSerializer, BadData
from academy import academy_attiva
from spazi import spazio_corrente
from models import (db, Impostazione, StagioneAcademy, TariffaAcademy, ChiusuraPartenzaAcademy,
                    StopSaleCanaleAcademy, CopiaTariffeAcademy, TipoCamera, PianoTariffario, Canale, Restrizione)

FLAG='academy_listino_attivo'


def attivo():
    # Cerca prima il flag: nei vecchi spazi non si aggiungono query al calendario Academy.
    return Impostazione.leggi(FLAG)=='1' and academy_attiva()


def attiva():
    from hotel import blocca_spazio
    blocca_spazio()
    if not academy_attiva():
        raise ValueError('Listino disponibile solo in Academy.')
    Impostazione.scrivi(FLAG,'1')


def _scrivi():
    from hotel import blocca_spazio
    blocca_spazio()
    if not attivo():
        raise ValueError('Listino Academy non attivo.')


def _trova(model, ident):
    x=model.query.filter_by(id=ident).first()
    if not x:
        raise ValueError('Identificativo non disponibile nello spazio corrente.')
    return x


def _data(v):
    if type(v) is date:
        return v
    try:
        return date.fromisoformat(str(v))
    except (ValueError,TypeError):
        raise ValueError('Data non valida.')


def _importo(v):
    try:
        n=Decimal(str(v).replace(',','.'))
        if not n.is_finite() or not Decimal('0.01') <= n <= Decimal('100000'):
            raise ValueError('Prezzo non valido.')
        if n!=n.quantize(Decimal('0.01')):
            raise ValueError('Indica un prezzo con massimo due decimali.')
        return n.quantize(Decimal('0.01'))
    except (InvalidOperation,TypeError):
        raise ValueError('Prezzo non valido.')


def salva_stagione(nome,dal,al,priorita):
    _scrivi()
    nome=(nome or '').strip()
    dal,al=_data(dal),_data(al)
    priorita=int(priorita)
    if not nome or len(nome)>80 or not 0<=priorita<=999 or not 0<=(al-dal).days<=365:
        raise ValueError('Nome, date (massimo 366 giorni) o priorità non validi.')
    s=StagioneAcademy.query.filter_by(nome=nome).first()
    if StagioneAcademy.query.filter(StagioneAcademy.priorita==priorita,StagioneAcademy.dal<=al,
                                   StagioneAcademy.al>=dal,StagioneAcademy.nome!=nome).first():
        raise ValueError('Stagioni sovrapposte con priorità uguale: scegli priorità diverse.')
    if not s:
        s=StagioneAcademy(nome=nome)
        db.session.add(s)
    s.dal,s.al,s.priorita=dal,al,priorita
    db.session.flush()
    return s


def tariffa(stagione_id,tipo_id,piano_id):
    return TariffaAcademy.query.filter_by(stagione_id=stagione_id,tipo_id=tipo_id,piano_id=piano_id).first()


def salva_tariffa(stagione_id,tipo_id,piano_id,prezzo):
    _scrivi()
    s=_trova(StagioneAcademy,stagione_id)
    t=_trova(TipoCamera,tipo_id)
    p=_trova(PianoTariffario,piano_id)
    if not p.attivo:
        raise ValueError('Piano tariffario non attivo.')
    valore=_importo(prezzo)
    r=tariffa(s.id,t.id,p.id)
    if not r:
        r=TariffaAcademy(stagione_id=s.id,tipo_id=t.id,piano_id=p.id)
        db.session.add(r)
    r.prezzo=valore
    db.session.flush()
    return r


def prezzo_listino(tipo_id,piano_id,giorno):
    """Priorità più alta fra le stagioni che hanno la specifica tariffa."""
    if not attivo():
        return None
    r=(TariffaAcademy.query.join(StagioneAcademy,StagioneAcademy.id==TariffaAcademy.stagione_id)
       .filter(TariffaAcademy.tipo_id==tipo_id,TariffaAcademy.piano_id==piano_id,
               StagioneAcademy.dal<=giorno,StagioneAcademy.al>=giorno)
       .order_by(StagioneAcademy.priorita.desc(),StagioneAcademy.id).first())
    return float(r.prezzo) if r else None


def salva_partenza(tipo_id,giorno,chiusa):
    _scrivi()
    t=_trova(TipoCamera,tipo_id)
    giorno=_data(giorno)
    r=ChiusuraPartenzaAcademy.query.filter_by(tipo_id=t.id,data=giorno).first()
    if not r:
        r=ChiusuraPartenzaAcademy(tipo_id=t.id,data=giorno)
        db.session.add(r)
    r.chiusa=bool(chiusa)
    db.session.flush()
    return r


def salva_stop(tipo_id,canale_id,giorno,chiuso):
    _scrivi()
    t=_trova(TipoCamera,tipo_id); c=_trova(Canale,canale_id)
    giorno=_data(giorno)
    r=StopSaleCanaleAcademy.query.filter_by(tipo_id=t.id,canale_id=c.id,data=giorno).first()
    if not r:
        r=StopSaleCanaleAcademy(tipo_id=t.id,canale_id=c.id,data=giorno)
        db.session.add(r)
    r.chiuso=bool(chiuso)
    db.session.flush()
    return r


def salva_regola_base(tipo_id,giorno,min_notti,chiuso_arrivo,chiuso):
    """Riusa Restrizione storica, senza aggiungere colonne. Una sola regola specifica per data/tipo."""
    _scrivi()
    t=_trova(TipoCamera,tipo_id); giorno=_data(giorno); n=int(min_notti)
    if not 1<=n<=60:
        raise ValueError('Soggiorno minimo: da 1 a 60 notti.')
    xs=Restrizione.query.filter_by(tipo_id=t.id,data=giorno).all()
    if len(xs)>1:
        raise ValueError('Più regole esistenti: risolvile in Struttura senza sovrascriverle.')
    r=xs[0] if xs else Restrizione(tipo_id=t.id,data=giorno)
    if not xs: db.session.add(r)
    r.min_notti,r.chiuso_arrivo,r.chiuso=n,bool(chiuso_arrivo),bool(chiuso)
    db.session.flush()
    return r


def restrizioni(tipo_id,arrivo,partenza,solo_stop_sale=False,canale_id=None):
    if not attivo():
        return []
    msg=[]
    if not solo_stop_sale and ChiusuraPartenzaAcademy.query.filter_by(tipo_id=tipo_id,data=partenza,chiusa=True).first():
        msg.append(f'{partenza:%d/%m}: partenze chiuse')
    if canale_id is not None:
        for r in StopSaleCanaleAcademy.query.filter(StopSaleCanaleAcademy.tipo_id==tipo_id,
                 StopSaleCanaleAcademy.canale_id==canale_id,StopSaleCanaleAcademy.chiuso.is_(True),
                 StopSaleCanaleAcademy.data>=arrivo,StopSaleCanaleAcademy.data<partenza).order_by(StopSaleCanaleAcademy.data):
            msg.append(f'{r.data:%d/%m}: stop sale sul canale selezionato')
    return msg


def _stato_copia(origine,destinazione):
    if origine==destinazione:
        raise ValueError('Origine e destinazione devono essere diverse.')
    a=_trova(StagioneAcademy,origine); b=_trova(StagioneAcademy,destinazione)
    def scheda(s):
        return dict(id=s.id,nome=s.nome,dal=str(s.dal),al=str(s.al),priorita=s.priorita)
    def prezzi(s):
        return {(r.tipo_id,r.piano_id):str(r.prezzo) for r in TariffaAcademy.query.filter_by(stagione_id=s.id).all()}
    fonte,arrivo=prezzi(a),prezzi(b)
    if not fonte:
        raise ValueError('La stagione origine non contiene tariffe.')
    righe=[dict(tipo_id=t,piano_id=p,prima=arrivo.get((t,p)),dopo=v)
           for (t,p),v in sorted(fonte.items())]
    # Impronta di tutte le tariffe della destinazione, inclusi valori che non saranno toccati.
    return dict(spazio=spazio_corrente(),origine=scheda(a),destinazione=scheda(b),righe=righe,
                dest=[dict(tipo_id=t,piano_id=p,prezzo=v) for (t,p),v in sorted(arrivo.items())])


def _firma():
    return URLSafeTimedSerializer(current_app.secret_key,salt='academy-copia-listino-v1')


def anteprima_copia(origine,destinazione):
    if not attivo():
        raise ValueError('Listino Academy non attivo.')
    stato=_stato_copia(origine,destinazione)
    return {**stato,'token':_firma().dumps(stato)}


def applica_copia(token):
    _scrivi()
    try:
        stato=_firma().loads(token,max_age=900)
        if stato['spazio']!=spazio_corrente():
            raise ValueError('Anteprima di un altro spazio.')
        nuovo=_stato_copia(stato['origine']['id'],stato['destinazione']['id'])
    except (BadData,KeyError,TypeError):
        raise ValueError('Anteprima scaduta o non valida.')
    if stato!=nuovo:
        raise ValueError('Il listino è cambiato: genera una nuova anteprima.')
    if not any(r['prima']!=r['dopo'] for r in nuovo['righe']):
        raise ValueError('Nessuna variazione da applicare.')
    for r in nuovo['righe']:
        salva_tariffa(stato['destinazione']['id'],r['tipo_id'],r['piano_id'],r['dopo'])
    log=CopiaTariffeAcademy(origine_id=stato['origine']['id'],destinazione_id=stato['destinazione']['id'],
                           snapshot=json.dumps(nuovo,ensure_ascii=False))
    db.session.add(log); db.session.flush()
    return log
