/* Academy: illumina il prossimo campo da compilare. Non scrive valori e non verifica la lezione. */
(() => {
  const dati = document.getElementById('campi-academy');
  if (!dati) return;
  let gruppi = JSON.parse(dati.textContent);
  const memoria = {leggi() { try { return sessionStorage.getItem('mh_luci') !== '0'; } catch (e) { return true; } },
                   scrivi(v) { try { sessionStorage.setItem('mh_luci', v ? '1' : '0'); } catch (e) {} }};
  let accese = memoria.leggi(), corrente = null, nota = null;

  const pagina = url => new URL(url, location.href).pathname.replace(/\/$/, '');
  const qui = pagina(location.href);
  const pulito = v => String(v ?? '').trim().replace(/\s+/g, ' ').toLowerCase();
  const numero = v => /^-?\d+([.,]\d+)?$/.test(v) ? parseFloat(v.replace(',', '.')) : null;

  function trova(sel) {
    const tutti = [...document.querySelectorAll(sel)].filter(e => !e.disabled && e.type !== 'hidden');
    for (const e of tutti) {                     // un campo dentro un riquadro chiuso: si apre il riquadro
      for (let d = e.closest('details'); d; d = d.parentElement.closest('details')) d.open = true;
      if (e.getClientRects().length) return e;
    }
    return null;
  }
  function fatto(v, e) {
    if (v.a === undefined && !v.k) return false;                        // pulsante: resta acceso finché non si preme
    if (e.type === 'checkbox') return e.checked;
    const x = pulito(e.value);
    if (v.k === 'd') return x !== '' && x !== pulito(v.a);
    if (v.k === 'c') return x !== '' && (e.tagName !== 'SELECT' || e.dataset.visto === '1');
    const a = pulito(v.a);
    return x === a || (numero(x) !== null && numero(x) === numero(a));
  }
  function prossimo() {
    for (const g of gruppi) {
      if (pagina(g.p) !== qui) continue;
      for (const v of g.v) {
        const e = trova(v.s);
        if (e && !fatto(v, e)) return {e, t: v.t, campo: true};
      }
    }
    const prepara = trova('main form[action$="/prepara"] button');
    if (prepara) return {e: prepara, t: 'Si comincia da qui.'};
    const guida = document.querySelector('.academy-lesson');
    if (!guida) return null;
    for (const g of gruppi) {                    // il lavoro continua in un'altra pagina: si accende il collegamento giusto
      const visibile = a => a.getClientRects().length && pagina(a.href) === pagina(g.p);
      const link = [...guida.querySelectorAll('a[href]')].find(visibile) || [...document.querySelectorAll('main td .btn[href], main a[href]')].find(visibile);
      if (link && pagina(g.p) !== qui) return {e: link, t: 'Apri questa pagina: il prossimo passo è lì.'};
    }
    if (gruppi.length) {
      const link = [...guida.querySelectorAll('.academy-actions a, .consegne a, a.btn')].find(a => a.getClientRects().length && pagina(a.href) !== qui);
      if (link) return {e: link, t: 'Continua da qui.'};
      return null;
    }
    const risposta = guida.querySelector('.academy-check input[name="risposta"]');
    if (risposta && !risposta.value.trim()) return {e: risposta, t: 'Ora calcola e scrivi la risposta.'};
    const verifica = guida.querySelector('.academy-check button');
    return verifica ? {e: verifica, t: 'Hai finito: premi Verifica.'} : null;
  }
  function riquadro() {
    if (nota) return nota;
    const casa = document.querySelector('.academy-lesson') || document.querySelector('main form[action$="/prepara"]');
    if (!casa) return null;
    nota = document.createElement('div');
    nota.className = 'mh-gl-nota'; nota.setAttribute('role', 'status');
    nota.innerHTML = '<b>Virgilio: ora tocca a te</b><p></p><button type="button" class="sec mini" data-mostra>Mostra campo</button> <button type="button" class="sec mini" data-luci></button>';
    casa.tagName === 'FORM' ? casa.before(nota) : casa.prepend(nota);
    nota.querySelector('[data-mostra]').onclick = () => corrente?.scrollIntoView({block: 'center', behavior: 'smooth'});
    nota.querySelector('[data-luci]').onclick = () => { accese = !accese; memoria.scrivi(accese); accendi(true); };
    return nota;
  }
  // Ultimo punto visibile: sul telefono il riquadro di Virgilio copre la parte bassa dello schermo.
  function fondo() {
    const t = document.getElementById('tutor'), r = t && t.getBoundingClientRect();
    return r && r.height && r.width > innerWidth * .9 ? r.top : innerHeight;
  }
  function accendi(scorri) {
    corrente?.classList.remove('mh-gl-brilla'); corrente = null;
    const r = riquadro(), x = accese ? prossimo() : null;
    if (r) {
      r.querySelector('p').textContent = accese ? (x ? x.t : 'Segui i passi qui sotto.') : 'Luci spente: prova da solo.';
      r.querySelector('[data-mostra]').hidden = !x;
      r.querySelector('[data-luci]').textContent = accese ? 'Spegni le luci' : 'Accendi le luci';
    }
    if (!x) return;
    corrente = x.e; corrente.classList.add('mh-gl-brilla');
    const b = corrente.getBoundingClientRect();
    if (scorri && x.campo && (b.top < 60 || b.bottom > fondo() - 20)) corrente.scrollIntoView({block: 'center', behavior: 'smooth'});
  }
  document.addEventListener('change', e => { if (e.target.tagName === 'SELECT') e.target.dataset.visto = '1'; setTimeout(() => accendi(true), 0); });
  document.addEventListener('focusin', e => { if (e.target.tagName === 'SELECT') e.target.dataset.visto = '1'; });
  document.addEventListener('focusout', e => { if (e.target.tagName === 'SELECT') setTimeout(() => accendi(true), 0); });
  accendi(true);
  // Planner e Channel Manager salvano senza ricaricare la pagina: si rilegge che cosa manca.
  let attesa;
  const rileggi = () => { accendi(false); clearTimeout(attesa); attesa = setTimeout(async () => {
    try {
      const d = new DOMParser().parseFromString(await (await fetch(location.href)).text(), 'text/html').getElementById('campi-academy');
      if (d) { gruppi = JSON.parse(d.textContent); accendi(false); }
    } catch (e) { /* senza rete restano le indicazioni già presenti */ }
  }, 400); };
  for (const id of ['pl', 'msg']) {
    const e = document.getElementById(id);
    if (e) new MutationObserver(rileggi).observe(e, {childList: true, characterData: true, subtree: id === 'msg'});
  }
})();
