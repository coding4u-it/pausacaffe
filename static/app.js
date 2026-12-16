const API_BASE = window.API_BASE || window.location.pathname.replace(/\/$/, '');

const elTotale    = document.getElementById('totale');
const elDettaglio = document.getElementById('dettaglio');
const elLista     = document.getElementById('lista-recenti');
const elData      = document.getElementById('data-oggi');
const elErrore    = document.getElementById('messaggio-errore');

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
  const res = await fetch(url, options);
  if (res.status === 401) {
    // Sessione scaduta o non autenticato: torna al login
    window.location.href = '/pausacaffe/login';
    throw new Error('Non autenticato');
  }
  return res;
}

async function aggiorna() {
  try {
    const res = await apiFetch(`${API_BASE}/api/summary`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const dati = await res.json();

    // Forza numeri: evita la concatenazione di stringhe ("6" + 3 = "63")
    const normale = Number(dati.normale) || 0;
    const decaf   = Number(dati.decaffeinato) || 0;
    const totale  = normale + decaf;

    elTotale.textContent = totale;
    elDettaglio.textContent =
      `${normale} ${normale === 1 ? 'normale' : 'normali'} · ` +
      `${decaf} ${decaf === 1 ? 'decaffeinato' : 'decaffeinati'}`;

    elLista.innerHTML = '';
    for (const r of (dati.recenti || [])) {
      const li = document.createElement('li');
      li.textContent = `${r.ora} · ${etichettaTipo(r.tipo)}`;
      elLista.appendChild(li);
    }

    elErrore.hidden = true;
  } catch (err) {
    console.error('Errore aggiornamento:', err);
    elErrore.hidden = false;
  }
}

async function segna(tipo) {
  try {
    const res = await apiFetch(`${API_BASE}/api/coffee`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tipo })
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    await aggiorna();
  } catch (err) {
    console.error('Errore salvataggio:', err);
    elErrore.hidden = false;
  }
}

document.getElementById('btn-normale')
  .addEventListener('click', () => segna('normale'));

document.getElementById('btn-decaffeinato')
  .addEventListener('click', () => segna('decaffeinato'));

// Inizializzazione
elData.textContent = formattaDataOggi();
aggiorna();
