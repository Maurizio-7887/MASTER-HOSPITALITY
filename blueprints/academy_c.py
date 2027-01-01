"""Accesso locale e protetto al laboratorio fiscale, alle verifiche e alla Parte D."""
import csv,io,json
from flask import Blueprint,abort,flash,g,redirect,render_template,request,url_for,Response
from sqlalchemy.exc import IntegrityError
from accesso import _csrf_ok
from academy import academy_attiva
from academy_registro import tentativo
import academy_parte_c as c
import academy_relazione as rel
import academy_fiscale as f
from models import db,DettaglioCreditoLab

bp=Blueprint('academy_c',__name__,url_prefix='/academy')

def _accesso(scrittura=False):
    if not academy_attiva() or not g.get('utente') or not g.get('spazio') or g.spazio.tipo!='formazione' or g.utente.ruolo!='admin':
        abort(403)
    if scrittura and (g.utente.gestore or g.utente.spazio_id!=g.spazio_id or not _csrf_ok()):abort(403)

def _pronto():
    _accesso(request.method=='POST')
    if not c.attivo() or not c.disponibile(g.utente.id):abort(403)

def _pagina(errore=None,status=200):
    uid=g.utente.id
    return render_template('academy/parte_c.html',percorso=c.guida(uid),errore=errore,
                           quiz=c.valutazione(uid,'quiz'),prova=c.valutazione(uid,'prova')),status

@bp.get('/parte-c')
def pagina():
    _accesso()
    return _pagina()

@bp.post('/parte-c/prepara')
def prepara_caso():
    _accesso(True)
    try:
        c.prepara(g.utente.id);rel.fotografa();db.session.commit()
    except (ValueError,TypeError,IntegrityError) as exc:
        db.session.rollback();return _pagina(str(exc) if isinstance(exc,ValueError) else 'Preparazione non valida.',409)
    flash('Parte C pronta: inizia la simulazione fiscale.','ok')
    return redirect(url_for('academy_c.pagina'))

@bp.post('/parte-c/verifica')
def verifica_lezione():
    _accesso(True)
    try:
        consegna=rel.consegna(g.utente.id,request.form.get('codice',''))
        status,msg=c.verifica(g.utente.id,request.form.get('codice',''),request.form.get('risposta',''))
        if status==200:
            rel.registra(g.utente.id,request.form.get('codice',''),consegna,request.form.get('risposta',''))
            db.session.commit();flash(msg,'ok');tentativo(g.utente.id,request.form.get('codice',''),True);return redirect(url_for('academy_c.pagina'))
        db.session.rollback()
        if status==422: tentativo(g.utente.id,request.form.get('codice',''),False,msg)
        return _pagina(msg,status)
    except (ValueError,IntegrityError) as exc:
        db.session.rollback();return _pagina(str(exc) if isinstance(exc,ValueError) else 'Verifica concorrente: ricarica.',422)

def _fiscale(errore=None,status=200):
    uid=g.utente.id
    a,p,mov,b10,ota=c._stato(uid)
    d,s,notes,ok=c._documento_neri(p)
    tassa,totale,pagato=c._saldo_neri(p)
    reg={k:c.registro(k) for k in ('C01','C04','C05')}
    return render_template('academy/fiscale.html',percorso=c.guida(uid),registro=reg,errore=errore,
                           p=p,mov=mov,ota=ota,b10=b10,d=d,s=s,notes=notes,nota_ok=ok,
                           tassa=tassa,totale=totale,pagato=pagato),status

@bp.route('/parte-c/fiscale',methods=['GET','POST'])
def fiscale():
    _pronto()
    if request.method=='GET':
        try:return _fiscale()
        except ValueError as exc:return _pagina(str(exc),409)
    try:
        c.crea_registro(g.utente.id,request.form.get('codice',''),request.form);db.session.commit()
        flash('Copia LAB registrata. Nessun movimento reale o invio.','ok')
        return redirect(url_for('academy_c.fiscale'))
    except (ValueError,TypeError,IntegrityError) as exc:
        db.session.rollback()
        msg=str(exc) if isinstance(exc,ValueError) else 'Dati non validi o modifica concorrente.'
        try:return _fiscale(msg,422)
        except ValueError:return _pagina(msg,422)

@bp.get('/parte-c/istat')
def istat():
    _pronto()
    try:rows,missing=c.campione(g.utente.id)
    except ValueError as exc:return _pagina(str(exc),409)
    if request.args.get('formato')=='csv':
        if missing:abort(409,'Completa prima le residenze.')
        out=io.StringIO();w=csv.writer(out,delimiter=';')
        w.writerow(['avviso','paese_residenza','regione','arrivi','presenze'])
        for r in rows:w.writerow([f.AVVISO,*[("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for v in r]])
        return Response('\ufeff'+out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=ISTAT_C02_LAB.csv'})
    return render_template('academy/istat.html',rows=rows,missing=missing)

@bp.get('/parte-c/xml/<codice>')
def xml(codice):
    _pronto()
    try:
        if codice in ('C04','C05'):
            r,s=c.registro(codice)
            if not r:abort(404)
            numero,giorno=r.numero,r.giorno
        elif codice in ('C03','C03-NC'):
            a,p,*_=c._stato(g.utente.id)
            d,snap,notes,ok=c._documento_neri(p)
            if not d or snap.get('tipo_documento')!='elettronica':abort(404)
            if snap.get('cliente_fiscale')!=dict(nome=c.CLIENTE,indirizzo=c.INDIRIZZO,paese='IT',identificativo=c.IDENT,categoria='privato'):
                abort(409,'L’estratto C03 richiede i dati sintetici della lezione.')
            if codice=='C03':
                # Estratto servizi, non una fattura completa né un file valido per SDI.
                s=f.fattura(snap['cliente_fiscale'],d.numero,snap);numero,giorno=d.numero,d.data
            else:
                if not ok:abort(409,'Completa la nota di credito C03.')
                n=notes[0];det=DettaglioCreditoLab.query.filter_by(nota_id=n.id).one()
                s=f.nota_credito(snap['cliente_fiscale'],d.numero,det,n);numero,giorno=n.numero,n.data
        else:abort(404)
        return Response(f.xml_lab(s,numero,giorno),mimetype='application/xml',
                        headers={'Content-Disposition':f'attachment; filename=ACADEMY_{codice}_NON_FISCALE.xml'})
    except ValueError as exc:return _pagina(str(exc),409)

@bp.get('/glossario')
def glossario():
    _accesso()
    return render_template('academy/glossario.html',voci=c.GLOSSARIO)

@bp.route('/parte-c/quiz',methods=['GET','POST'])
def quiz():
    _pronto()
    uid=g.utente.id
    if not c.completa(uid):abort(403)
    errore=None;status=200
    if request.method=='POST':
        try:c.quiz(uid,request.form);db.session.commit();return redirect(url_for('academy_c.quiz'))
        except (ValueError,IntegrityError) as exc:db.session.rollback();errore=str(exc) if isinstance(exc,ValueError) else 'Riprova.';status=422
    domande=[(ident,dom,opz) for ident,dom,opz,sol,spiega in c.QUIZ]
    r=c.valutazione(uid,'quiz')
    return render_template('academy/esame.html',tipo='quiz',domande=domande,esito=r,evidenza=json.loads(r.evidenza) if r else [],errore=errore),status

@bp.route('/parte-c/prova',methods=['GET','POST'])
def prova():
    _pronto()
    uid=g.utente.id;q=c.valutazione(uid,'quiz')
    if not c.completa(uid) or not q or not q.superata:abort(403)
    errore=None;status=200
    if request.method=='POST':
        try:c.prova(uid,request.form);db.session.commit();return redirect(url_for('academy_c.prova'))
        except (ValueError,IntegrityError) as exc:db.session.rollback();errore=str(exc) if isinstance(exc,ValueError) else 'Riprova.';status=422
    r=c.valutazione(uid,'prova')
    try:domande=[(k,d,[]) for k,d,_ in c.prova_dati(uid)]
    except ValueError as exc:domande=[];errore=str(exc);status=409
    return render_template('academy/esame.html',tipo='prova',domande=domande,esito=r,evidenza=json.loads(r.evidenza) if r else [],errore=errore),status

@bp.get('/parte-d')
def direzione():
    _accesso()
    from corso import LEZIONI
    gruppi=[m for m in LEZIONI if m['titolo'].startswith(('5 ·','6 ·','8 ·','9 ·'))]
    return render_template('academy/parte_d.html',gruppi=gruppi)
