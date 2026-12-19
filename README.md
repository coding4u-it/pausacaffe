# ☕ PausaCaffè

Applicazione web Flask per la gestione della pausa caffè in ufficio: autenticazione utenti, sistema a gettoni, tracciamento delle erogazioni (normale / decaffeinato), gestione del magazzino e report giornalieri.

---

## ✨ Funzionalità

### Utente
- Login e logout con sessione protetta (Flask-Login).
- Visualizzazione dei **gettoni disponibili**.
- Erogazione di un caffè **Normale** o **Dek** (1 gettone = 1 caffè).
- Blocco automatico dell'erogazione quando i gettoni sono esauriti.
- Riepilogo dei caffè erogati nella giornata e lista delle ultime erogazioni.

### Amministratore
- **Registrazione utenti controllata**: apertura/chiusura della registrazione pubblica da dashboard.
- **Gestione utenti**: assegnazione gettoni (impostazione saldo o aggiunta), visualizzazione totale caffè erogati per utente e riga totali.
- **Annullamento erogazioni**: rimborso atomico di 1 gettone e registrazione del motivo.
- **Storico gettoni**: movimenti assegnati, impostati e rimborsati con data e nota.
- **Carico magazzino**: inserimento di data, tipo caffè (Normale/Dek), quantità e importo totale; calcolo automatico del **costo per caffè**.
- **Riepilogo magazzino di oggi**: tabella con caricati, costo/caffè, erogati e costo di vendita (0,50 €/caffè).
- **Giacenza magazzino**: residuo attuale per tipo, caricati, erogati, costo d'acquisto e costo di vendita degli erogati.
- **Report giornaliero**: selezione data e riepilogo di gettoni acquistati, spesi, caffè normali/dek e totali erogati.
- **Analisi periodica**: grafici per consumi normali/Dek, distribuzione dei consumi e gettoni assegnati.
- **Esportazione CSV**: download dei dati giornalieri e dei totali del periodo selezionato.

---

## 🛠 Tecnologie

- **Backend**: Python 3, Flask, Flask-Login, PyMySQL, python-dotenv, Werkzeug.
- **Database**: MariaDB / MySQL.
- **Frontend**: HTML5, Jinja2, CSS3 custom (responsive), JavaScript vanilla (Fetch API).
- **Deploy**: Apache + mod_wsgi (produzione) / Docker Compose (sviluppo locale).

---

## 📁 Struttura del progetto

```text
pausacaffe/
├── app.py                 # Applicazione Flask principale
├── .env                   # Variabili d'ambiente (non versionare!)
├── static/
│   ├── style.css          # Fogli di stile
│   └── app.js             # Logica frontend (fetch API, aggiornamento UI)
├── templates/
│   ├── login.html         # Pagina di login
│   ├── register.html      # Pagina di registrazione
│   ├── index.html         # Dashboard utente / admin
│   ├── admin_users.html   # Gestione utenti e gettoni
│   └── admin_report.html  # Report giornaliero
└── README.md

## Configurazione

1. Copiare `.env.example` in `.env`.
2. Impostare una chiave segreta lunga e casuale:

   ```sh
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

3. Configurare MariaDB/MySQL e l'account iniziale amministratore.
4. In produzione impostare `PAUSACAFFE_HTTPS=1` e `PAUSACAFFE_URL_SCHEME=https`.

Il primo accesso dell'amministratore creato automaticamente richiede il cambio password.