"""Vista del docente sul percorso Academy: avanzamento, presenza, tentativi e sblocco motivato di una lezione."""
import json
from datetime import datetime, timedelta

from academy_registro import ora_italiana
from models import AcademySpazio, AttivitaAcademy, ProgressoAcademy, Spazio, TentativoAcademy, Utente, ValutazioneAcademyC, db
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


def riepilogo(sid=None):
    """Una riga per allievo degli spazi Academy, letta dentro lo spazio corretto."""
    import academy_parte_a as a
    import academy_parte_b as b
    import academy_parte_c as c
    import academy_parte_e as e
    import academy_settimana as s
    righe = []
    spazi = Spazio.query.filter_by(tipo='formazione', **({'id': sid} if sid else {}))
    for sp in spazi.order_by(Spazio.nome).all():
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
                att = AttivitaAcademy.query.filter_by(utente_id=u.id).first()
                fe = e.fatti(u.id)
                corr_e = next((l for l in e.LEZIONI if l.codice not in fe), None) if e.caso() else None
                codice = da_sbloccare or (corrente[1].codice if corrente else '')
                errori = TentativoAcademy.query.filter_by(utente_id=u.id, codice=codice, riuscito=False).count() if codice else 0
                righe.append(dict(
                    classe=sp.nome.split(' · ')[0], attivo=u.attivo, scaduto=sp.scaduto(), ultimo=ora_italiana(att.ultimo) if att else None,
                    online=bool(att and datetime.utcnow() - att.ultimo < timedelta(minutes=5)), minuti=(att.secondi // 60) if att else 0,
                    in_difficolta=errori >= 3, errori_ora=errori,
                    sid=sp.id, spazio=sp.nome, uid=u.id, nome=u.nome, data=stato.data_lavoro, parte_a=len(fa), parte_b=len(fb),
                    parte_c=len(fc), parte_e=len(fe), e_codice=corr_e.codice if corr_e else '', e_titolo=corr_e.titolo if corr_e else '', settimana=len(fs), turno=turno, turno_codice=da_sbloccare,
                    errori=sum(max(0, n - 1) for n in (d or {}).get('tentativi', {}).values()), quiz=c.valutazione(u.id, 'quiz'), prova=c.valutazione(u.id, 'prova'),
                    codice=corrente[1].codice if corrente else '', titolo=corrente[1].titolo if corrente else '',
                    pronto=bool(corrente and corrente[2]), ripetibile=RIPETIBILI.get(corrente[1].codice, '') if corrente else '',
                    sbloccate=[dict(codice=k, motivo=v['sblocco_docente']) for k, v in sorted({**fa, **fb, **fc, **fe, **fs}.items()) if v.get('sblocco_docente')]))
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
        import academy_parte_e as e
        if u and academy_attiva() and codice in e.INDICE:
            xs = e.fatti(uid)
            if not e.caso() or next((l.codice for l in e.LEZIONI if l.codice not in xs), None) != codice:
                raise ValueError('La lezione da sbloccare non è quella corrente dell’allievo: ricarica la pagina.')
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


def sintesi(righe):
    oggi = ora_italiana(datetime.utcnow()).date()
    return dict(allievi=len(righe), online=sum(x['online'] for x in righe), oggi=sum(bool(x['ultimo'] and x['ultimo'].date() == oggi) for x in righe),
                mai=sum(not x['ultimo'] for x in righe), difficolta=sum(x['in_difficolta'] for x in righe),
                finiti=sum(bool(x['prova'] and x['prova'].superata) for x in righe))


def _lezioni():
    import academy_parte_a as a
    import academy_parte_b as b
    import academy_parte_c as c
    import academy_parte_e as e
    import academy_settimana as s
    return [('Parte A', l) for l in a.LEZIONI] + [('Settimana', l) for l in s.GIORNI] + [('Parte B', l) for l in b.LEZIONI] + [('Parte C', l) for l in c.LEZIONI] + [('Parte E', l) for l in e.LEZIONI]


def dettaglio(uid):
    """Tutto quello che serve al docente su un allievo Academy; None se non è un allievo."""
    u = db.session.get(Utente, uid)
    if not u or u.gestore:
        return None
    sp = db.session.get(Spazio, u.spazio_id)
    riga = next((x for x in riepilogo(u.spazio_id) if x['uid'] == uid), None)
    if not riga:
        return None
    with nello_spazio(sp.id):
        fatti = {r.codice: r for r in ProgressoAcademy.query.filter_by(utente_id=uid).all()}
        tentativi = TentativoAcademy.query.filter_by(utente_id=uid).order_by(TentativoAcademy.il.desc(), TentativoAcademy.id.desc()).all()
        lezioni = []
        for parte, l in _lezioni():
            r, miei = fatti.get(l.codice), [t for t in tentativi if t.codice == l.codice and not t.riuscito]
            prove = json.loads(r.evidenza) if r else {}
            lezioni.append(dict(parte=parte, codice=l.codice, titolo=l.titolo, quando=ora_italiana(r.completato_il) if r else None, errori=len(miei),
                                ultimo_errore=miei[0].messaggio if miei and not r else '', sblocco=prove.get('sblocco_docente'),
                                corrente=not r and l.codice in (riga['codice'], riga['turno_codice'], riga['e_codice'])))
        manca = []
        import academy_settimana as s
        caso = s.caso()
        if caso and riga['turno']:
            manca = [v['testo'] for v in s.consegne(riga['turno'], caso) if not v['fatto']]
        esami = [dict(tipo='Quiz' if v.tipo == 'quiz' else 'Prova pratica', quando=ora_italiana(v.creato_il), punti=v.punteggio, massimo=v.massimo, superata=v.superata,
                      errori=[dict(domanda=x['domanda'], risposta=x.get('scelta') or x.get('risposta'), giusta=x.get('corretta') or x.get('atteso'))
                              for x in json.loads(v.evidenza) if not x['ok']])
                 for v in ValutazioneAcademyC.query.filter_by(utente_id=uid).order_by(ValutazioneAcademyC.id.desc()).all()]
    return dict(riga, username=u.username, spazio_nome=sp.nome, scadenza=sp.scadenza, lezioni=lezioni, manca=manca, esami=esami,
                fatte=len([x for x in lezioni if x['quando']]), totale=len(lezioni),
                recenti=[dict(codice=t.codice, riuscito=t.riuscito, messaggio=t.messaggio, il=ora_italiana(t.il)) for t in tentativi[:20]])


def registro_csv(classe=''):
    righe = [['Classe', 'Allievo', 'Nome utente', 'Ultimo accesso', 'Minuti di lavoro stimati', 'Parte', 'Codice', 'Lezione', 'Completata il', 'Tentativi sbagliati', 'Sblocco docente']]
    for x in riepilogo():
        if classe and x['classe'] != classe:
            continue
        d = dettaglio(x['uid'])
        testa = [x['classe'], x['nome'], d['username'], x['ultimo'].strftime('%d/%m/%Y %H:%M') if x['ultimo'] else '', x['minuti']]
        for l in d['lezioni']:
            righe.append(testa + [l['parte'], l['codice'], l['titolo'], l['quando'].strftime('%d/%m/%Y %H:%M') if l['quando'] else '', l['errori'], l['sblocco'] or ''])
        for tipo, v in (('Quiz finale', x['quiz']), ('Prova pratica', x['prova'])):
            if v:
                righe.append(testa + ['Esame', '', f'{tipo}: {v.punteggio}/{v.massimo}', ora_italiana(v.creato_il).strftime('%d/%m/%Y %H:%M') if v.superata else '', '', ''])
    return righe
