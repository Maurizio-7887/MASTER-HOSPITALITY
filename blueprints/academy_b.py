"""Listino e Parte B: azioni POST protette, anteprima firmata, verifica progressi."""
from flask import Blueprint,abort,flash,g,redirect,render_template,request,url_for
from sqlalchemy.exc import IntegrityError
from accesso import _csrf_ok
from academy import academy_attiva
from academy_registro import tentativo
import academy_parte_b as b
import academy_relazione as rel
import listino_academy as la
from models import (db,StagioneAcademy,TariffaAcademy,ChiusuraPartenzaAcademy,StopSaleCanaleAcademy,
                    CopiaTariffeAcademy,TipoCamera,PianoTariffario,Canale,Restrizione)

bp=Blueprint('academy_b',__name__,url_prefix='/academy')


def _accesso(scrittura=False):
    if not academy_attiva() or not g.get('utente') or not g.get('spazio') or g.spazio.tipo!='formazione' or g.utente.ruolo!='admin':
        abort(403)
    if scrittura and (g.utente.gestore or g.utente.spazio_id!=g.spazio_id or not _csrf_ok()):abort(403)


@bp.get('/parte-b')
def pagina():
    _accesso()
    return render_template('academy/parte_b.html',percorso=b.guida(g.utente.id))


@bp.post('/parte-b/prepara')
def prepara_caso():
    _accesso(True)
    try:
        b.prepara(g.utente.id);rel.fotografa();db.session.commit()
    except (ValueError,TypeError,IntegrityError) as exc:
        db.session.rollback()
        return render_template('academy/parte_b.html',percorso=b.guida(g.utente.id),errore=str(exc) if isinstance(exc,ValueError) else 'Dati non validi o preparazione in corso.'),409
    flash('Caso Parte B pronto. Segui Virgilio da B01.','ok')
    return redirect(url_for('academy_b.pagina'))


@bp.post('/parte-b/verifica')
def verifica_lezione():
    _accesso(True)
    try:
        consegna=rel.consegna(g.utente.id,request.form.get('codice',''))
        status,msg=b.verifica(g.utente.id,request.form.get('codice',''),request.form.get('risposta',''))
        if status==200:
            rel.registra(g.utente.id,request.form.get('codice',''),consegna,request.form.get('risposta',''))
            db.session.commit();flash(msg,'ok')
            tentativo(g.utente.id,request.form.get('codice',''),True)
            return redirect(url_for('academy_b.pagina'))
        db.session.rollback()
        if status==422: tentativo(g.utente.id,request.form.get('codice',''),False,msg)
        return render_template('academy/parte_b.html',percorso=b.guida(g.utente.id),errore=msg),status
    except (ValueError,IntegrityError) as exc:
        db.session.rollback()
        return render_template('academy/parte_b.html',percorso=b.guida(g.utente.id),errore=str(exc) if isinstance(exc,ValueError) else 'Verifica già in corso; ricarica.'),409


def _contesto(anteprima=None,errore=None):
    tipi=TipoCamera.query.order_by(TipoCamera.nome).all()
    piani=PianoTariffario.query.order_by(PianoTariffario.nome).all()
    canali=Canale.query.order_by(Canale.nome).all()
    stagioni=StagioneAcademy.query.order_by(StagioneAcademy.dal,StagioneAcademy.priorita.desc()).all()
    return dict(stagioni=stagioni,tipi=tipi,piani=piani,canali=canali,
                nomi_tipo={t.id:t.nome for t in tipi},nomi_piano={p.id:p.nome for p in piani},
                nomi_canale={c.id:c.nome for c in canali},nomi_stagione={s.id:s.nome for s in stagioni},
                tariffe=TariffaAcademy.query.order_by(TariffaAcademy.stagione_id,TariffaAcademy.tipo_id,TariffaAcademy.piano_id).all(),
                partenze=ChiusuraPartenzaAcademy.query.order_by(ChiusuraPartenzaAcademy.data).all(),
                stop=StopSaleCanaleAcademy.query.order_by(StopSaleCanaleAcademy.data).all(),
                regole=Restrizione.query.order_by(Restrizione.data.desc()).limit(100).all(),
                copie=CopiaTariffeAcademy.query.order_by(CopiaTariffeAcademy.id.desc()).limit(20).all(),
                anteprima=anteprima,errore=errore)


@bp.route('/listino',methods=['GET','POST'])
def listino():
    _accesso(request.method=='POST')
    if not la.attivo() or not b.caso() or (not g.utente.gestore and not b.disponibile(g.utente.id)):
        abort(403)
    if request.method=='GET':
        return render_template('academy/listino.html',**_contesto())
    f=request.form; az=f.get('azione')
    try:
        if az=='stagione':
            la.salva_stagione(f.get('nome'),f.get('dal'),f.get('al'),f.get('priorita'))
        elif az=='tariffa':
            la.salva_tariffa(f.get('stagione_id',type=int),f.get('tipo_id',type=int),f.get('piano_id',type=int),f.get('prezzo'))
        elif az=='partenza':
            la.salva_partenza(f.get('tipo_id',type=int),f.get('data'),f.get('chiusa')=='1')
        elif az=='stop':
            la.salva_stop(f.get('tipo_id',type=int),f.get('canale_id',type=int),f.get('data'),f.get('chiuso')=='1')
        elif az=='regola':
            la.salva_regola_base(f.get('tipo_id',type=int),f.get('data'),f.get('min_notti'),f.get('chiuso_arrivo')=='1',f.get('chiuso')=='1')
        elif az=='anteprima':
            a=la.anteprima_copia(f.get('origine',type=int),f.get('destinazione',type=int))
            return render_template('academy/listino.html',**_contesto(anteprima=a))
        elif az=='copia':
            la.applica_copia(f.get('token',''))
        else:
            raise ValueError('Azione non disponibile.')
        db.session.commit();flash('Operazione salvata nel listino Academy.','ok')
        return redirect(url_for('academy_b.listino'))
    except (ValueError,TypeError,IntegrityError) as exc:
        db.session.rollback()
        msg=str(exc) if isinstance(exc,ValueError) else 'Dati non validi o modifica concorrente.'
        return render_template('academy/listino.html',**_contesto(errore=msg)),422
