const API_BASE = window.API_BASE || window.location.pathname.replace(/\/$/, '');
const IS_ADMIN = !!window.IS_ADMIN;

const elTokens    = document.getElementById('tokens');
const elTotale    = document.getElementById('totale');
const elDettaglio = document.getElementById('dettaglio');
const elLista     = document.getElementById('lista-recenti');
const elData      = document.getElementById('data-oggi');
const elErrore    = document.getElementById('messaggio-errore');
const btnNormale  = document.getElementById('btn-normale');
const btnDecaf    = document.getElementById('btn-decaffeinato');
let periodData = null;
let selectedPeriod = 'day';

function formatEuro(value) {
  return `${Number(value || 0).toLocaleString('it-IT', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  })} €`;
}

function formatPeriodDate(startIso, endIso) {
  if (!startIso || !endIso) return '–';
  const start = new Date(`${startIso}T12:00:00`);
  const end = new Date(`${endIso}T12:00:00`);
  const format = date => date.toLocaleDateString('it-IT', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric'
  });
  return startIso === endIso ? format(start) : `${format(start)} – ${format(end)}`;
}

function aggiornaRiepilogoPersonale() {
  const data = periodData && periodData[selectedPeriod];
  if (!data) return;

  const elNormal = document.getElementById('periodo-normal');
  const elDecaf = document.getElementById('periodo-decaf');
  const elTotal = document.getElementById('periodo-total');
  const elCost = document.getElementById('periodo-cost');
  const elGranted = document.getElementById('periodo-granted');
  const elRechargeCost = document.getElementById('periodo-recharge-cost');
  const elDate = document.getElementById('periodo-date');

  if (elNormal) elNormal.textContent = Number(data.normal) || 0;
  if (elDecaf) elDecaf.textContent = Number(data.decaf) || 0;
  if (elTotal) elTotal.textContent = Number(data.total) || 0;
  if (elCost) elCost.textContent = formatEuro(data.cost);
  if (elGranted) elGranted.textContent = Number(data.granted) || 0;
  if (elRechargeCost) elRechargeCost.textContent = formatEuro(data.recharge_cost);
  if (elDate) elDate.textContent = formatPeriodDate(data.start_date, data.end_date);
}

function formattaDataOggi() {
  const oggi = new Date();
  return oggi.toLocaleDateString('it-IT', {
    weekday: 'long',
    day: 'numeric',
    month: 'long'
  });
}

function etichettaTipo(tipo) {
  return tipo === 'normale' ? 'Normale' : 'Decaffeinato';
}

async function apiFetch(url, options = {}) {
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;
  const headers = new Headers(options.headers || {});
  if (options.method && options.method !== 'GET' && csrfToken) {
    headers.set('X-CSRFToken', csrfToken);
  }
  const res = await fetch(url, { ...options, headers });
  if (res.status === 401) {
    window.location.href = `${API_BASE}/login`;
    throw new Error('Non autenticato');
  }
  return res;
}

async function aggiorna() {
  if (IS_ADMIN) return;

  try {
    const res = await apiFetch(`${API_BASE}/api/summary`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const dati = await res.json();

    const normale = Number(dati.normale) || 0;
    const decaf   = Number(dati.decaffeinato) || 0;
    const totale  = normale + decaf;
    const tokens  = Number(dati.tokens) || 0;
    periodData = dati.periodi || null;
    aggiornaRiepilogoPersonale();

    if (elTokens) elTokens.textContent = tokens;
    if (elTotale) elTotale.textContent = totale;

        if (elDettaglio) {
      elDettaglio.innerHTML =
        `<span class="det-normale">${normale} ${normale === 1 ? 'normale' : 'normali'}</span>` +
        ` · ` +
        `<span class="det-dek">${decaf} ${decaf === 1 ? 'decaffeinato' : 'decaffeinati'}</span>`;
    }

    if (btnNormale && btnDecaf) {
      btnNormale.disabled = tokens <= 0;
      btnDecaf.disabled = tokens <= 0;
    }

    if (elLista) {
      elLista.innerHTML = '';
      for (const r of (dati.recenti || [])) {
        const li = document.createElement('li');
        const utente = r.username && r.username !== '–' ? `${r.username} · ` : '';
        li.textContent = `${r.ora} · ${utente}${etichettaTipo(r.tipo)}`;
        elLista.appendChild(li);
      }
    }

    if (elErrore) elErrore.hidden = true;
  } catch (err) {
    console.error('Errore aggiornamento:', err);
    if (elErrore) {
      elErrore.textContent = 'Errore nel caricamento. Riprova.';
      elErrore.hidden = false;
    }
  }
}

async function segna(tipo) {
  if (IS_ADMIN) return;

  if (btnNormale) btnNormale.disabled = true;
  if (btnDecaf) btnDecaf.disabled = true;

  try {
    const res = await apiFetch(`${API_BASE}/api/coffee`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tipo })
    });

    if (!res.ok) {
      let msg = 'Non sono riuscito a salvare. Riprova.';
      try {
        const j = await res.json();
        if (j && j.errore) msg = j.errore;
      } catch (_) {}
      if (elErrore) {
        elErrore.textContent = msg;
        elErrore.hidden = false;
      }
      if (btnNormale) btnNormale.disabled = false;
      if (btnDecaf) btnDecaf.disabled = false;
      return;
    }

    await aggiorna();
  } catch (err) {
    console.error('Errore salvataggio:', err);
    if (elErrore) {
      elErrore.textContent = 'Non sono riuscito a salvare. Riprova.';
      elErrore.hidden = false;
    }
    if (btnNormale) btnNormale.disabled = false;
    if (btnDecaf) btnDecaf.disabled = false;
  }
}

if (elData) {
  elData.textContent = formattaDataOggi();
}

if (!IS_ADMIN) {
  if (btnNormale) {
    btnNormale.addEventListener('click', () => segna('normale'));
  }
  if (btnDecaf) {
    btnDecaf.addEventListener('click', () => segna('decaffeinato'));
  }
  document.querySelectorAll('.periodo-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      selectedPeriod = tab.dataset.period || 'day';
      document.querySelectorAll('.periodo-tab').forEach(item => {
        const active = item === tab;
        item.classList.toggle('attivo', active);
        item.setAttribute('aria-selected', active ? 'true' : 'false');
      });
      aggiornaRiepilogoPersonale();
    });
  });
  aggiorna();
}