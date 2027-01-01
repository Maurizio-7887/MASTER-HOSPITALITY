"""Vista del docente sul percorso Academy: avanzamento per allievo e sblocco motivato di una lezione."""
import json

from models import AcademySpazio, ProgressoAcademy, Spazio, Utente, db
from spazi import nello_spazio


# Lezioni che l'allievo può sempre rifare: le parti successive ne riusano i dati, quindi non si saltano.
RIPETIBILI = {
    'A01': 'annulla la prenotazione sbagliata e registrane una nuova',
    'A09': 'storna la comanda sbagliata e registrane una nuova',
    'B09': 'annulla la prenotazione sbagliata e importala di nuovo',
    'B10': 'basta ripetere il calcolo',
}


def _percorso(uid):
    """(parte, lezione corrente, caso pronto) oppure None se il percorso è finito."""
    import academy_parte_a as a
    import academy_parte_b as b
    import academy_parte_c as c
    for parte, modulo, fatti, pronto in (('A', a, a.progressi, a.caso), ('B', b, b.fatti, b.caso), ('C', c, c.fatti, c.attivo)):
        fatti = fatti(uid)
        lezione = next((l for l in modulo.LEZIONI if l.codice not in fatti), None)
        if lezione:
            return parte, lezione, bool(pronto())
    return None


def _prove(parte, uid, codice):
    """Quanto risulta nel PMS al momento dello sblocco, anche se incompleto."""
    import hotel as h
    import academy_parte_a as a
    import academy_parte_b as b
    import academy_parte_c as c
    try:
        if parte == 'A':
            return a.valida(codice, a.caso(), a.progressi(uid))[2]
        if parte == 'B':
            return b.valida(codice, b.caso(), '', b.fatti(uid))[2]
        return c.valida(uid, codice)[2]
    except (h.Errore, ValueError, KeyError, AttributeError, TypeError):
        return {'codice': codice}


def riepilogo():
    """Una riga per allievo degli spazi Academy, letta dentro lo spazio corretto."""
    import academy_parte_a as a
    import academy_parte_b as b
    import academy_parte_c as c
    import academy_settimana as s
    righe = []
    for sp in Spazio.query.filter_by(tipo='formazione').order_by(Spazio.nome).all():
        with nello_spazio(sp.id):
            stato = AcademySpazio.query.first()
            if not stato:
                continue
            for u in Utente.query.filter_by(spazio_id=sp.id, gestore=False).filter(Utente.ruolo.in_(('admin', 'reception'))).order_by(Utente.nome):
                fa, fb, fc = a.progressi(u.id), b.fatti(u.id), c.fatti(u.id)
                corrente = _percorso(u.id)
                fs, d = s.fatti(u.id), s.caso()
                turno = s.turno_corrente(d)
                da_sbloccare = s.CODICI[turno - 1] if turno and s.CODICI[turno - 1] not in fs else ''
                righe.append(dict(
                    sid=sp.id, spazio=sp.nome, uid=u.id, nome=u.nome, data=stato.data_lavoro, parte_a=len(fa), parte_b=len(fb),
                    parte_c=len(fc), settimana=len(fs), turno=turno, turno_codice=da_sbloccare,
                    errori=sum(max(0, n - 1) for n in (d or {}).get('tentativi', {}).values()), quiz=c.valutazione(u.id, 'quiz'), prova=c.valutazione(u.id, 'prova'),
                    codice=corrente[1].codice if corrente else '', titolo=corrente[1].titolo if corrente else '',
                    pronto=bool(corrente and corrente[2]), ripetibile=RIPETIBILI.get(corrente[1].codice, '') if corrente else '',
                    sbloccate=[dict(codice=k, motivo=v['sblocco_docente']) for k, v in sorted({**fa, **fb, **fc, **fs}.items()) if v.get('sblocco_docente')]))
    return righe


def sblocca(sid, uid, codice, motivo, docente):
    """Segna superata solo la lezione corrente: non modifica prenotazioni, conti o data di lavoro."""
    import hotel as h
    from academy import academy_attiva, oggi_lavoro
    motivo = (motivo or '').strip()[:300]
    if len(motivo) < 5:
        raise ValueError('Scrivi il motivo dello sblocco.')
    with nello_spazio(sid):
        h.blocca_spazio()
        u = Utente.query.filter_by(id=uid, spazio_id=sid, gestore=False).first()
        import academy_settimana as s
        if u and academy_attiva() and codice in s.CODICI:
            turno = s.turno_corrente()
            if not turno or s.CODICI[turno - 1] != codice or codice in s.fatti(uid):
                raise ValueError('Il turno da sbloccare non è quello corrente dell’allievo: ricarica la pagina.')
            db.session.add(ProgressoAcademy(utente_id=uid, codice=codice, giorno=oggi_lavoro(),
                                            evidenza=json.dumps({'codice': codice, 'sblocco_docente': motivo, 'docente': docente}, ensure_ascii=False)))
            db.session.commit()
            return
        corrente = _percorso(uid) if u and academy_attiva() else None
        if not corrente or not corrente[2] or corrente[1].codice != codice:
            raise ValueError('La lezione da sbloccare non è quella corrente dell’allievo: ricarica la pagina.')
        if codice in RIPETIBILI:
            raise ValueError(f'La lezione {codice} si può sempre rifare: {RIPETIBILI[codice]}.')
        prove = _prove(corrente[0], uid, codice)
        db.session.add(ProgressoAcademy(utente_id=uid, codice=codice, giorno=oggi_lavoro(),
                                        evidenza=json.dumps({**prove, 'sblocco_docente': motivo, 'docente': docente}, ensure_ascii=False, default=str)))
        db.session.commit()
