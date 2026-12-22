// Tutor laterale del corso: un passo alla volta, con verifica automatica sui dati dell'hotel dell'allievo.
let T = null, inVerifica = false;
const visteVirgilio = new Set();
function presentaVirgilio(forza = false) {
  if (!T || T.finito) return;
  const n = T.passo.lezione, l = T.lezioni[n], d = l.introduzione, slide = document.getElementById('virgilio-slide');
  const key = 'mh-virgilio-' + document.body.dataset.tutorSpazio + '-' + n;
  if (!d || !slide || typeof slide.showModal !== 'function') return;
  if (!forza) { try { if (sessionStorage.getItem(key) === '1') return; } catch (e) {} if (visteVirgilio.has(key)) return; }
  slide.querySelector('.vi-cap').textContent = l.titolo;
  slide.querySelector('h2').textContent = d.titolo;
  slide.querySelector('.vi-testo').textContent = d.testo;
  const ul = slide.querySelector('.vi-obiettivi'); ul.replaceChildren();
  d.obiettivi.forEach(t => { const li = document.createElement('li'); li.textContent = t; ul.appendChild(li); });
  slide.querySelector('.vi-risultato').textContent = d.risultato;
  if (!slide.open) slide.showModal();
  visteVirgilio.add(key); try { sessionStorage.setItem(key, '1'); } catch (e) {}
}
const tutorMobile = () => matchMedia('(max-width:1000px)').matches;
function compattaTutor(){
  const c = document.body.classList.toggle('tutor-compatto'), b = document.querySelector('.tu-mobile-toggle');
  if (b) b.textContent = c ? 'Istruzioni ▲' : 'Riduci ▼';
}
const leggiT = k => { try { return localStorage.getItem(k); } catch (e) { return null; } };
const scriviT = (k, v) => { try { localStorage.setItem(k, v); } catch (e) {} };

async function apriTutor(forza) {
  if (document.body.classList.contains('con-tutor') && !forza) { document.body.classList.remove('con-tutor'); window.guidaOperativa?.spegni(); scriviT('mh_tutor', '0'); return; }
  const r = await api('GET', '/api/tutor');
  if (!r.ok) { toast(r.errore); return; }
  T = r.dati; document.body.classList.add('con-tutor'); if(tutorMobile()) document.body.classList.toggle('tutor-compatto', !!forza); scriviT('mh_tutor', '1');
  disegnaTutor();
}

function nellaPagina(p) {
  if (!p || !p.dove) return false;
  const u = new URL(p.dove, location.origin);
  const path = location.pathname;
  if (u.pathname === path) {
    // Solo Struttura deve rispettare la scheda; gli altri filtri non cambiano l'area.
    return u.pathname !== '/struttura' || u.searchParams.get('sez') === new URLSearchParams(location.search).get('sez');
  }
  const scheda = /^\/prenotazioni\/\d+$/.test(path);
  if (u.pathname === '/adempimenti' && /^\/adempimenti\/\d+\/(documento|residenze|schedine)$/.test(path)) return true;
  return scheda && (u.pathname === '/prenotazioni' || u.pathname === '/oggi' || u.pathname === '/planner');
}

function disegnaTutor(esito) {
  const el = document.getElementById('tutor');
  if (!T) return;
  const pct = Math.round(100 * T.massimo / T.totale);
  let h = `<div class="tu-testa"><b><img class="virgilio-avatar" src="/static/virgilio.webp" alt="" width="40" height="40"> Virgilio · il tuo tutor</b><button class="tu-mobile-toggle sec mini" onclick="compattaTutor()" aria-label="Espandi o riduci Virgilio">${document.body.classList.contains('tutor-compatto') ? 'Istruzioni ▲' : 'Riduci ▼'}</button><button class="tu-x" onclick="apriTutor()" title="Chiudi">✕</button></div>
    <div class="tu-mobile-passo">${T.finito ? "Corso completato" : esc(T.passo.titolo)}</div><div class="tu-barra"><i style="width:${pct}%"></i></div><div class="tu-mute" style="padding:0 12px">${T.massimo} di ${T.totale} passi · ${pct}%</div>`;
  if (T.finito) {
    h += `<div class="tu-corpo tu-fine"><div style="font-size:46px">🏆</div><h3>Corso completato!</h3>
      <p>Hai configurato la struttura, gestito prenotazioni e ospiti, lavorato con DynaPrice, OTA e Machine Learning e completato il confronto budget/forecast.</p>
      <p>Completa anche il laboratorio istituzionale: <a class="btn sec" href="/adempimenti">Adempimenti e documenti</a>.</p><p class="tu-mute">Comunica al docente che hai finito per ricevere l'attestato.</p></div>`;
  } else {
    const p = T.passo, lez = T.lezioni[p.lezione];
    const qui = nellaPagina(p);
    h += `<div class="tu-corpo"><div class="tu-lez">Lezione ${esc(lez.titolo)}</div><button type="button" class="sec mini vi-rivedi" onclick="presentaVirgilio(true)">Rivedi introduzione della lezione</button><h3>${esc(p.titolo)}</h3>
      ${p.perche ? `<div class="tu-perche"><b>Perché lo facciamo</b><p>${esc(p.perche)}</p></div>` : ''}
      <div class="tu-istruzione"><b>Cosa fare adesso</b><div class="tu-testo">${p.testo}</div></div>
      <div id="mh-gl-nota" class="mh-gl-nota" hidden><b>Virgilio: ora tocca a te</b><p><span></span></p><button class="sec mini" type="button" onclick="guidaOperativa.prossimo()">Campo successivo</button> <button class="sec mini" type="button" onclick="guidaOperativa.mostra()">Mostra campo</button></div>
      <p class="tu-mute"><b>Verifica:</b> ${p.info ? 'Quando hai letto e osservato la pagina, conferma.' : p.domanda ? 'Inserisci la tua risposta: Virgilio la confronterà con la verifica prevista.' : 'Esegui l’operazione: Virgilio controllerà i dati del tuo hotel.'}</p>
      ${p.domanda ? `<input id="tu-risposta" style="width:100%;margin-top:8px" placeholder="La tua risposta" onkeydown="if(event.key==='Enter')verificaTutor(true)">` : ''}
      ${esito && !esito.riuscito && esito.messaggio ? `<div class="tu-msg no">${esc(esito.messaggio)}</div>` : ''}
      ${esito && esito.riuscito ? '<div class="tu-msg si">✓ Ottimo, passo completato!</div>' : ''}
      <div class="tu-az">${p.dove && !qui ? `<a class="btn sec" href="${p.dove}">👉 Vai alla pagina</a>` : ''}
      <button onclick="verificaTutor(true)">${p.info ? 'Fatto, avanti' : p.domanda ? 'Rispondi' : 'Verifica'}</button></div></div>`;
  }
  let base = 0;
  h += `<details class="tu-indice"><summary>Indice delle lezioni</summary>${T.lezioni.map(l => {
    const r = `<div class="tu-l">${esc(l.titolo)}</div>` + l.passi.map((t, j) => { const n = base + j, fatto = n < T.massimo, cor = n === T.indice;
      return `<div class="tu-p${fatto ? ' fatto' : ''}${cor ? ' cor' : ''}${n <= T.massimo ? ' vai' : ''}" ${n <= T.massimo ? `onclick="vaiPasso(${n})"` : ''}>${fatto ? '✓' : cor ? '▸' : '○'} ${esc(t)}</div>`; }).join('');
    base += l.passi.length; return r; }).join('')}
    <button class="sec mini" style="margin-top:8px" onclick="ricominciaTutor()">↺ Ricomincia da capo (hotel come all'inizio)</button></details>`;
  el.innerHTML = h;
  presentaVirgilio();
  window.guidaOperativa?.aggiorna(T, nellaPagina(T.passo));
}

async function verificaTutor(manuale) {
  if (!T || T.finito || inVerifica) return;
  inVerifica = true;
  const inp = document.getElementById('tu-risposta');
  const r = await api('POST', '/api/tutor/verifica', inp ? {risposta: inp.value} : {});
  inVerifica = false;
  if (!r.ok) { if (manuale) toast(r.errore); return; }
  const prima = T.indice;
  T = r.dati;
  if (T.indice > prima) { disegnaTutor({riuscito: true}); setTimeout(() => disegnaTutor(), 1500); }
  else if (manuale) disegnaTutor(T.esito);
}
// dopo un'azione fatta con le API (planner, housekeeping, DynaPrice) il tutor ricontrolla
window.tutorDopoModifica = async () => {
  if (!document.body.classList.contains('con-tutor')) return;
  const r = await api('GET', '/api/tutor');
  if (r.ok) { const prima = T ? T.indice : 0; T = r.dati; disegnaTutor(T.indice > prima ? {riuscito: true} : undefined); }
};
async function vaiPasso(n) { const r = await api('POST', '/api/tutor/vai', {indice: n}); if (r.ok) { T = r.dati; disegnaTutor(); } }
async function ricominciaTutor() {
  const conferma = prompt('ATTENZIONE: tutti i dati di esercizio verranno cancellati. Scrivi RIPRISTINA solo se vuoi ricominciare.');
  if (conferma !== 'RIPRISTINA') return;
  const r = await api('POST', '/api/tutor/ricomincia', {conferma});
  if (!r.ok) return toast(r.errore);
  try { for (let n = 0; n < T.lezioni.length; n++) sessionStorage.removeItem('mh-virgilio-' + document.body.dataset.tutorSpazio + '-' + n); } catch (e) {}
  location.href = '/oggi';
}

if (tutorMobile() ? leggiT('mh_tutor') === '1' : leggiT('mh_tutor') !== '0') setTimeout(() => apriTutor(true), 150);
