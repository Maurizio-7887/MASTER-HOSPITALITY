"""Fotografia didattica per data: dati correnti al momento della chiusura, non un ricalcolo successivo."""
from datetime import datetime, timedelta
from controllo import analisi
from fiscale_avanzato import centesimi
from hotel import conto, occupazione_notte
from models import Prenotazione
from vita_hotel import in_sospeso


def fotografia(giorno, metodi):
    da = datetime.combine(giorno, datetime.min.time())
    a = da + timedelta(days=1)
    arrivi = Prenotazione.query.filter(Prenotazione.checkin_il >= da, Prenotazione.checkin_il < a).count()
    partenze = Prenotazione.query.filter(Prenotazione.checkout_il >= da, Prenotazione.checkout_il < a).count()
    mancati = Prenotazione.query.filter_by(stato='no_show', arrivo=giorno).count()
    occupate = Prenotazione.query.filter(Prenotazione.camera_id.isnot(None), Prenotazione.checkin_il < a,
                                          Prenotazione.partenza > giorno,
                                          (Prenotazione.checkout_il.is_(None) | (Prenotazione.checkout_il >= a))).all()
    venduto, capacita = occupazione_notte(giorno)
    arrivi_sospesi, partenze_sospese = in_sospeso(giorno, True)
    debiti = [centesimi(conto(p)['saldo']) for p in Prenotazione.query.filter(
        Prenotazione.stato.in_(('in_casa','partita')), Prenotazione.arrivo <= giorno,
        Prenotazione.partenza >= giorno).all()]
    return dict(arrivi=arrivi, partenze=partenze, mancati_arrivi=mancati,
                camere_occupate=len({p.camera_id for p in occupate}), camere_vendute=venduto, capacita=capacita,
                produzione_netto_iva=str(centesimi(analisi(giorno, giorno + timedelta(days=1))['kpi']['ricavi'])),
                incassi=float(sum(metodi.values())), incassi_per_metodo={k:str(v) for k,v in metodi.items()},
                sospesi=dict(arrivi=len(arrivi_sospesi), partenze=len(partenze_sospese),
                             conti_con_saldo=sum(1 for x in debiti if x != 0),
                             crediti_ospiti=str(sum((x for x in debiti if x>0), centesimi(0)))))
