"""Channel Manager didattico bidirezionale: snapshot ARI e inbox OTA simulata.
Nessuna chiamata a Booking/Expedia: per connettori reali servono accordi/API autorizzate.
"""
from academy import oggi_lavoro, academy_attiva
from datetime import date, timedelta
from flask import Blueprint, jsonify, request, render_template_string, g
from models import Canale, PianoTariffario, Prenotazione, TipoCamera, Restrizione, Impostazione, db
from hotel import disponibili_per_notte, prezzo_camera, crea_prenotazione, ospite_da_dati, cancella, Errore, blocca_spazio

bp = Blueprint('channel', __name__)

def _admin():
    return g.utente.ruolo in ('admin', 'revenue')

def snapshot(da, giorni=14, canale_id=None, piano_id=None):
    giorni = max(1, min(60, int(giorni)))
    tipi = TipoCamera.query.order_by(TipoCamera.ordine).all()
    regole = Restrizione.query.filter(Restrizione.data >= da, Restrizione.data < da + timedelta(days=giorni)).all()
    from listino_academy import attivo, restrizioni as regole_academy
    from models import ChiusuraPartenzaAcademy
    from hotel import prezzo_notte
    from servizi_h4_h9 import disponibilita_diretta
    nuovo=attivo()
    canale=Canale.query.filter_by(id=canale_id,attivo=True).first() if nuovo and canale_id is not None else None
    piano=PianoTariffario.query.filter_by(id=piano_id,attivo=True).first() if nuovo and piano_id is not None else None
    if nuovo:
        if canale_id is not None and not canale or piano_id is not None and not piano:
            raise ValueError('Canale o piano non disponibile nello spazio.')
        piano=piano or PianoTariffario.query.filter_by(codice='RO',attivo=True).first()
    out=[]
    for i in range(giorni):
        d = da + timedelta(days=i)
        for t in tipi:
            disp = disponibili_per_notte(t.id, d, d+timedelta(days=1))[d]
            applicabili = [r for r in regole if r.data == d and (not r.tipo_id or r.tipo_id == t.id)]
            riga={'data':d.isoformat(), 'tipo_id':t.id, 'tipo':t.nome,
                        'disponibili':max(0,disp), 'prezzo':prezzo_camera(t,d),
                        'stop_sell':disp<=0 or any(r.chiuso for r in applicabili),
                        'chiuso_arrivo':any(r.chiuso_arrivo for r in applicabili),
                        'min_notti':max([1] + [r.min_notti or 1 for r in applicabili])}
            if nuovo:
                if piano:
                    riga['prezzo']=prezzo_notte(t,piano,d,t.posti_base,0)[0]
                    riga['piano_id']=piano.id
                if canale:
                    riga['canale_id']=canale.id
                    if canale.tipo!='agenzia':
                        riga['disponibili']=disponibilita_diretta(t.id,d,d+timedelta(days=1),oggi_lavoro())[d]['vendibili']
                    riga['stop_sell']=riga['stop_sell'] or riga['disponibili']<=0 or bool(regole_academy(t.id,d,d+timedelta(days=1),True,canale.id))
                riga['chiuso_partenza']=bool(ChiusuraPartenzaAcademy.query.filter_by(tipo_id=t.id,data=d,chiusa=True).first())
            out.append(riga)
    return out

@bp.route('/api/channel-manager/inventario')
def inventario():
    if not _admin():
        return jsonify({'ok':False,'error':'Ruolo non autorizzato'}),403
    try:
        da = date.fromisoformat(request.args.get('da') or oggi_lavoro().isoformat())
        gg = int(request.args.get('giorni', 14))
        if gg < 1 or gg > 60:
            raise ValueError()
    except ValueError:
        return jsonify({'ok':False,'error':'Date o giorni non validi'}),400
    try:
        righe=snapshot(da,gg,request.args.get('canale_id',type=int),request.args.get('piano_id',type=int))
    except ValueError as exc:
        return jsonify({'ok':False,'error':str(exc)}),400
    return jsonify({'ok':True,'modalita':'simulazione', 'righe':righe})

@bp.route('/api/channel-manager/prenotazione', methods=['POST'])
def prenotazione():
    if not _admin():
        return jsonify({'ok':False,'error':'Ruolo non autorizzato'}),403
    body=request.get_json(silent=True) or {}
    try:
        blocca_spazio()
        canale= db.session.get(Canale,int(body['canale_id']))
        tipo= db.session.get(TipoCamera,int(body['tipo_id']))
        piano= db.session.get(PianoTariffario,int(body['piano_id']))
        ref=str(body['riferimento']).strip()
        if not canale or not canale.attivo or canale.tipo!='ota' or not tipo or not piano or not piano.attivo:
            raise Errore('Seleziona canale OTA, tipologia e piano validi')
        if not isinstance(body['riferimento'], str) or not 3 <= len(ref) <= 40:
            raise Errore('Riferimento OTA obbligatorio (3-40 caratteri)')
        esistente=Prenotazione.query.filter_by(canale_id=canale.id,rif_canale=ref).first()
        if esistente and academy_attiva() and esistente.stato == 'cancellata':
            # In Academy l'allievo deve poter ripetere l'importazione annullata per errore.
            esistente = Prenotazione.query.filter(Prenotazione.canale_id==canale.id, Prenotazione.rif_canale==ref,
                                                  Prenotazione.stato!='cancellata').first()
        if esistente:
            return jsonify({'ok':True,'duplicato':True,'codice':esistente.codice,'id':esistente.id})
        arrivo=date.fromisoformat(body['arrivo'])
        partenza=date.fromisoformat(body['partenza'])
        if arrivo < oggi_lavoro() or partenza<=arrivo:
            raise Errore('Date di soggiorno non valide')
        adulti=int(body.get('adulti',2))
        bambini=int(body.get('bambini',0))
        cognome=str(body.get('cognome') or '').strip()
        if adulti < 1 or bambini < 0:
            raise Errore('Indica almeno un adulto e un numero di bambini non negativo')
        if not cognome:
            raise Errore('Cognome ospite obbligatorio')
        ospite=ospite_da_dati({'cognome':cognome,'nome':str(body.get('nome') or ''),
                              'email':str(body.get('email') or '')})
        p=crea_prenotazione(ospite,tipo.id,piano.id,canale.id,arrivo,partenza,adulti,bambini,
                           stato='confermata',rif_canale=ref,note='Importata dal Channel Manager simulato')
        if not academy_attiva():
            Impostazione.scrivi('corso_ota_importazioni', str(int(Impostazione.leggi('corso_ota_importazioni') or '0') + 1))
        db.session.commit()
        from corso import controlla_dopo_operazione
        controlla_dopo_operazione()
        return jsonify({'ok':True,'duplicato':False,'id':p.id,'codice':p.codice}),201
    except (KeyError,ValueError,TypeError,Errore) as e:
        db.session.rollback()
        return jsonify({'ok':False,'error':str(e) if isinstance(e,Errore) else 'Dati della prenotazione non validi'}),400

@bp.route('/api/channel-manager/cancella',methods=['POST'])
def cancellazione():
    if not _admin():
        return jsonify({'ok':False,'error':'Ruolo non autorizzato'}),403
    b=request.get_json(silent=True) or {}
    try:
        blocca_spazio()
        canale_id=int(b['canale_id'])
        ref=str(b['riferimento']).strip()
        p=Prenotazione.query.filter_by(canale_id=canale_id,rif_canale=ref).first()
        if not p or p.canale.tipo!='ota':
            return jsonify({'ok':False,'error':'Prenotazione OTA non trovata'}),404
        if p.stato=='cancellata':
            return jsonify({'ok':True,'duplicato':True,'codice':p.codice})
        cancella(p)
        if not academy_attiva():
            Impostazione.scrivi('corso_ota_cancellazioni', str(int(Impostazione.leggi('corso_ota_cancellazioni') or '0') + 1))
        db.session.commit()
        from corso import controlla_dopo_operazione
        controlla_dopo_operazione()
        return jsonify({'ok':True,'duplicato':False,'codice':p.codice})
    except (KeyError,ValueError,TypeError,Errore) as e:
        db.session.rollback()
        return jsonify({'ok':False,'error':str(e) if isinstance(e,Errore) else 'Richiesta non valida'}),400

@bp.route('/channel-manager')
def pagina():
    if not _admin():
        return 'Ruolo non autorizzato',403
    canali=Canale.query.filter_by(tipo='ota',attivo=True).all()
    tipi=TipoCamera.query.all()
    piani=PianoTariffario.query.filter_by(attivo=True).all()
    from listino_academy import attivo
    return render_template_string(PAGINA, canali=canali,tipi=tipi,piani=piani,oggi=oggi_lavoro().isoformat(),
        listino_b=attivo(), canali_ari=Canale.query.filter_by(attivo=True).all() if attivo() else [],
        dati=request.args, scelti={k: request.args.get(k, type=int) for k in ('canale_id', 'tipo_id', 'piano_id')})

PAGINA="""{% extends 'base.html' %}
{% block titolo %}Channel Manager · MASTER HOSPITALITY{% endblock %}
{% block corpo %}
<h1>Channel Manager · Laboratorio OTA</h1><p><b>SIMULAZIONE DIDATTICA</b> — nessun collegamento reale a Booking.com o Expedia. I cambiamenti alle prenotazioni aggiornano il PMS e la disponibilità.</p>
<p><a href="/oggi">← Torna al gestionale</a> · <a href="/ota-lab">OTA Lab (invio e timeout)</a> · <a href="/revenue">DynaPrice</a> · <a href="/revenue/ml">Machine Learning</a></p>
<section class="card"><h2>1. Disponibilità e tariffe ARI</h2><label>Dal <input type="date" id="da" value="{{dati.get('da',oggi)}}"></label>{% if listino_b %}<label>Canale ARI <select id="ari-canale">{% for c in canali_ari %}<option value="{{c.id}}" {{'selected' if scelti.canale_id==c.id}}>{{c.nome}}</option>{% endfor %}</select></label><label>Piano ARI <select id="ari-piano">{% for p in piani %}<option value="{{p.id}}" {{'selected' if scelti.piano_id==p.id}}>{{p.nome}}</option>{% endfor %}</select></label>{% endif %}<button onclick="aggiorna()">Sincronizza simulazione</button><div class="scroll"><table><thead><tr><th>Data</th><th>Camera</th><th>Disponibili</th><th>Tariffa €</th><th>Vendita</th><th>Arrivi</th>{% if listino_b %}<th>Partenze</th>{% endif %}<th>Min. notti</th></tr></thead><tbody id="righe"></tbody></table></div></section>
<section class="card"><h2>2. Ricevi una prenotazione OTA simulata</h2>
<p>Le commissioni sono definite in Struttura → Canali. Ripetere lo stesso riferimento non crea duplicati.</p>
<label>Canale <select id="canale">{% for c in canali %}<option value="{{c.id}}" {{'selected' if scelti.canale_id==c.id}}>{{c.nome}}</option>{% endfor %}</select></label>
<label>Camera <select id="tipo">{% for t in tipi %}<option value="{{t.id}}" {{'selected' if scelti.tipo_id==t.id}}>{{t.nome}}</option>{% endfor %}</select></label>
<label>Piano <select id="piano">{% for p in piani %}<option value="{{p.id}}" {{'selected' if scelti.piano_id==p.id}}>{{p.nome}}</option>{% endfor %}</select></label>
<label>Arrivo <input type="date" id="arrivo" value="{{dati.get('arrivo',oggi)}}"></label>
<label>Partenza <input type="date" id="partenza" value="{{dati.get('partenza','')}}"></label>
<label>Rif. OTA <input id="ref" placeholder="OTA-10001" value="{{dati.get('riferimento','')}}"></label>
<label>Cognome <input id="cognome" placeholder="Rossi" value="{{dati.get('cognome','')}}"></label>
<label>Nome <input id="nome" placeholder="Mario" value="{{dati.get('nome','')}}"></label>
<button onclick="invia(false)">Importa prenotazione</button><button onclick="invia(true)">Ricevi cancellazione OTA</button><p id="msg" role="status"></p></section>
<script>
async function aggiorna(){let q=new URLSearchParams({da:document.querySelector('#da').value});if(document.querySelector('#ari-canale')){q.set('canale_id',document.querySelector('#ari-canale').value);q.set('piano_id',document.querySelector('#ari-piano').value);}let r=await fetch('/api/channel-manager/inventario?'+q);let j=await r.json();let tbody=document.querySelector('#righe');tbody.replaceChildren();for(let x of (j.righe||[])){let tr=document.createElement('tr');for(let v of [x.data,x.tipo,x.disponibili,x.prezzo,x.stop_sell?'STOP SELL':'Aperta',x.chiuso_arrivo?'Chiusi':'Aperti',...(document.querySelector('#ari-canale')?[x.chiuso_partenza?'Chiuse':'Aperte']:[]),x.min_notti]){let td=document.createElement('td');td.textContent=String(v);tr.appendChild(td);}tbody.appendChild(tr);}}
async function invia(canc){let v=id=>document.getElementById(id).value;let b={canale_id:v('canale'),tipo_id:v('tipo'),piano_id:v('piano'),arrivo:v('arrivo'),partenza:v('partenza'),riferimento:v('ref'),cognome:v('cognome'),nome:v('nome')};let url=canc?'/api/channel-manager/cancella':'/api/channel-manager/prenotazione';let r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});let j=await r.json();document.querySelector('#msg').textContent=j.ok?(j.duplicato?'Evento già elaborato: ':'Registrato: ')+j.codice:(j.error||'Errore');aggiorna();if(j.ok) window.tutorDopoModifica();}
aggiorna();</script>{% endblock %}"""
