"""Confronto con i prezzi dei concorrenti. I prezzi si rilevano a mano o si incollano da un foglio: il programma non li
legge dai portali, che lo vietano senza contratto. Il confronto informa, non cambia da solo le tariffe."""
import csv
import io
import random
from datetime import date, timedelta
from statistics import median

import hotel as h
from academy import oggi_lavoro
from models import Concorrente, PrezzoConcorrente, TipoCamera, db

MASSIMO = 10
VECCHIO = 7      # giorni: oltre, la rilevazione va rifatta


def tabella(da, giorni=14, tipo_id=None):
    tipo = TipoCamera.query.filter_by(id=tipo_id).first() if tipo_id else None
    tipo = tipo or TipoCamera.query.order_by(TipoCamera.ordine, TipoCamera.id).first()
    elenco = Concorrente.query.order_by(Concorrente.id).all()
    a = da + timedelta(days=giorni)
    prezzi = {(x.concorrente_id, x.data): x for x in PrezzoConcorrente.query.filter(PrezzoConcorrente.data >= da, PrezzoConcorrente.data < a).all()}
    oggi, righe = oggi_lavoro(), []
    for d in h.giorni(da, a) if tipo else []:
        celle = [prezzi.get((c.id, d)) for c in elenco]
        valori = [x.prezzo for x in celle if x]
        nostro = h.prezzo_camera(tipo, d)
        med = median(valori) if valori else None
        righe.append({'data': d, 'nostro': nostro, 'celle': celle, 'mediana': med, 'minimo': min(valori, default=None),
                      'indice': round(nostro / med * 100) if med else None,
                      'posizione': 1 + sum(v < nostro for v in valori) if valori else None, 'su': len(valori) + 1,
                      'vecchia': any((oggi - x.rilevato_il).days > VECCHIO for x in celle if x)})
    return {'tipo': tipo, 'concorrenti': elenco, 'righe': righe}


def mediane(da, a):
    per = {}
    for d, p in db.session.query(PrezzoConcorrente.data, PrezzoConcorrente.prezzo).filter(
            PrezzoConcorrente.data >= da, PrezzoConcorrente.data < a, PrezzoConcorrente.spazio_id == _sid()).all():
        per.setdefault(d.isoformat(), []).append(p)
    return {d: median(v) for d, v in per.items()}


def _sid():
    from spazi import spazio_corrente
    return spazio_corrente()


def aggiungi(nome):
    nome = ' '.join((nome or '').split())[:80]
    if not nome:
        raise h.Errore('Scrivi il nome del concorrente')
    if Concorrente.query.filter(db.func.lower(Concorrente.nome) == nome.lower()).first():
        raise h.Errore('Concorrente già presente')
    if Concorrente.query.count() >= MASSIMO:
        raise h.Errore(f'Massimo {MASSIMO} concorrenti: bastano i più simili al tuo hotel')
    c = Concorrente(nome=nome)
    db.session.add(c)
    db.session.flush()
    return c


def scrivi(c, d, testo):
    """Testo vuoto: toglie il prezzo. Se il prezzo non cambia resta la data di rilevazione precedente solo se è di oggi."""
    x = PrezzoConcorrente.query.filter_by(concorrente_id=c.id, data=d).first()
    testo = str(testo or '').replace('€', '').strip()
    if not testo:
        if x:
            db.session.delete(x)
        return 0
    if ',' in testo:
        testo = testo.replace('.', '').replace(',', '.')
    v = round(h.numero(testo, f'Prezzo di {c.nome}', 1, 100000), 2)
    x = x or PrezzoConcorrente(concorrente_id=c.id, data=d)
    x.prezzo, x.rilevato_il = v, oggi_lavoro()
    db.session.add(x)
    return 1


def _giorno(s):
    s = s.strip()
    if '/' in s:
        g, m, a = s.split('/')
        return date(int(a), int(m), int(g))
    return date.fromisoformat(s)


def importa(testo):
    """Righe «data;concorrente;prezzo», separate da punto e virgola o tabulazione (copiate da Excel). Tutto o niente."""
    testo = (testo or '').strip('\ufeff \n\r')
    righe = [r for r in csv.reader(io.StringIO(testo), delimiter='\t' if '\t' in testo else ';') if any(x.strip() for x in r)]
    if righe and righe[0][0].strip().lower() == 'data':
        righe = righe[1:]
    if not righe:
        raise h.Errore('Incolla almeno una riga: data;concorrente;prezzo')
    if len(righe) > 1000:
        raise h.Errore('Massimo 1000 righe per volta')
    nomi, n = {c.nome.lower(): c for c in Concorrente.query.all()}, 0
    for i, r in enumerate(righe, 1):
        if len(r) != 3:
            raise h.Errore(f'Riga {i}: servono tre colonne, data;concorrente;prezzo')
        try:
            d = _giorno(r[0])
        except (ValueError, TypeError):
            raise h.Errore(f'Riga {i}: data non valida ({r[0]})') from None
        nome = ' '.join(r[1].split())
        if nome.lower() not in nomi:
            nomi[nome.lower()] = aggiungi(nome)
        try:
            n += scrivi(nomi[nome.lower()], d, r[2])
        except h.Errore as e:
            raise h.Errore(f'Riga {i}: {e}') from None
    return n


def esempio():
    """Solo per il corso: tre hotel inventati con prezzi plausibili, uguali per tutti gli allievi a parità di data."""
    tipo = TipoCamera.query.order_by(TipoCamera.ordine, TipoCamera.id).first()
    if not tipo or Concorrente.query.first():
        raise h.Errore('I concorrenti ci sono già')
    oggi = oggi_lavoro()
    for nome, k in (('Hotel Aurora (inventato)', 0.92), ('Albergo del Ponte (inventato)', 1.03), ('Residenza Mirto (inventata)', 1.15)):
        c, rnd = aggiungi(nome), random.Random(nome)
        for i in range(28):
            d = oggi + timedelta(days=i)
            fine = 1.12 if d.weekday() in (4, 5) else 1
            db.session.add(PrezzoConcorrente(concorrente_id=c.id, data=d, rilevato_il=oggi,
                                             prezzo=round(h.prezzo_camera(tipo, d) * k * fine * rnd.uniform(.94, 1.06))))
