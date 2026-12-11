# Progetti & Acquisti

Applicazione locale (Python + FastAPI + HTML/JS) che trasforma i tuoi progetti in **liste della spesa
ottimizzate su Amazon.it**: descrivi i componenti in linguaggio naturale, l'app cerca i prodotti,
li ordina per rapporto qualità/prezzo, rispetta il budget e prepara il carrello.
**L'acquisto finale è sempre manuale**: l'app si ferma al carrello di Amazon.

## Funzionalità

- **Progetti**: nome, descrizione, budget opzionale (€), note. Creazione, modifica, eliminazione.
- **Componenti** in linguaggio naturale, uno per riga (`saldatore a stagno`, `3 viti M4 da 20 mm`,
  `cavetti jumper x10`): la quantità viene riconosciuta automaticamente.
  Stati: *da cercare → trovato → nel carrello → acquistato*.
- **Ricerca su Amazon.it** tramite la Product Advertising API 5.0 ufficiale (nessuno scraping):
  titolo, prezzo, valutazione, n. recensioni, disponibilità/consegna, link, ASIN, Prime.
  5–10 candidati per componente, cache SQLite di 24 h, timeout e retry, limite di 1 richiesta/s.
- **Ranking qualità/prezzo** con correzione bayesiana e spiegazione leggibile
  (es. *"Ottimo rapporto: 4,7★ su 1.200 recensioni a 9,00 €, 30% sotto la mediana · Prime"*).
  Pesi configurabili da **Impostazioni**.
- **Due modalità**: *Migliore qualità/prezzo* (default) e *Budget* (ottimizzazione esatta).
  Totale stimato e differenza rispetto al budget sempre visibili.
- **Carrello**: riepilogo con prezzi, quantità e totale; esclusione di singoli articoli; sostituzione di
  un candidato con un altro; pulsante *Aggiungi al carrello Amazon* (un link per tutti gli articoli) e
  link per singolo prodotto.
- **Modalità DEMO**: senza credenziali l'app usa dati fittizi (segnalati come *DEMO*) per provarla subito.

## Installazione

Requisiti: Python 3.10 o superiore.

```powershell
git clone https://github.com/<tuo-utente>/progetti-acquisti.git
cd progetti-acquisti
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env           # macOS/Linux: cp .env.example .env
```

Poi apri `.env` e inserisci le credenziali (vedi sotto). Senza credenziali parte in modalità DEMO.

## Avvio

```powershell
python app.py
```

Il browser si apre su **http://localhost:8000**. Il database si trova in `data/progetti.db`.

## Test

```powershell
python -m pytest
```

I test coprono lo scoring (correzione bayesiana, prezzo, disponibilità, pesi, testo della motivazione),
l'ottimizzatore con budget (sufficiente, stretto con sostituzioni, insufficiente, zero, componente senza
risultati, candidato bloccato, confronto con forza bruta) e un flusso completo delle API in modalità demo.

## Credenziali Amazon (PA-API 5.0)

1. Iscriviti al [Programma di Affiliazione Amazon.it](https://programma-affiliazione.amazon.it/).
2. Da *Strumenti → Product Advertising API* genera **Access Key** e **Secret Key**.
3. Inserisci in `.env` le chiavi e il tuo **tracking ID** (`AMAZON_PARTNER_TAG`, es. `nome-21`).

Note importanti:

- Amazon concede l'accesso alla PA-API solo agli account Associates con vendite qualificate recenti;
  in caso contrario l'API risponde con errore di accesso (l'app lo mostra nel componente).
- Amazon ha annunciato la migrazione dalla PA-API 5.0 a una nuova API per i creator: se la PA-API non
  fosse più disponibile per il tuo account, basta scrivere un nuovo provider che implementi
  `SearchProvider.search()` (vedi `progetti_acquisti/search_provider/base.py`) e registrarlo in
  `build_provider()`. Il resto dell'app non cambia.
- Il campo *CustomerReviews* (valutazione e numero recensioni) non viene restituito per tutti gli account:
  se manca, lo score usa la media a priori e la motivazione riporta "nessuna recensione".
- La PA-API 5.0 non include più le operazioni `CartCreate`: il carrello usa il link documentato
  `https://www.amazon.it/gp/aws/cart/add.html?ASIN.1=…&Quantity.1=…&AssociateTag=…`, che apre una pagina
  di conferma su Amazon. Nessun acquisto viene mai completato in automatico.

## Struttura del progetto

```
progetti-acquisti/
├── app.py                       # avvio: python app.py → http://localhost:8000
├── requirements.txt
├── .env.example                 # modello per le credenziali (copiarlo in .env)
├── progetti_acquisti/
│   ├── config.py                # variabili d'ambiente e impostazioni di default
│   ├── db.py                    # SQLite: progetti, componenti, candidati, cache, impostazioni
│   ├── search_provider/
│   │   ├── base.py              # interfaccia astratta SearchProvider + SearchResult
│   │   ├── amazon_paapi.py      # implementazione PA-API 5.0 (firma AWS SigV4, timeout, retry)
│   │   ├── demo.py              # provider con dati fittizi deterministici
│   │   └── __init__.py          # cache 24 h + scelta del provider
│   ├── scoring.py               # score qualità/prezzo e motivazione
│   ├── optimizer.py             # modalità migliore e modalità budget
│   ├── cart.py                  # link "aggiungi al carrello"
│   ├── services.py              # logica applicativa
│   ├── web.py                   # API REST FastAPI
│   └── static/                  # interfaccia web (HTML/CSS/JS, in italiano)
└── tests/                       # pytest
```

## Come è calcolato lo score

Per ogni candidato di un componente si calcolano tre punteggi tra 0 e 1:

| Fattore | Formula | Idea |
|---|---|---|
| **Valutazione** | media bayesiana `B = (v·R + m·C) / (v + m)`, poi `(B − 1) / 4` | `v` recensioni, `R` media del prodotto, `C` media a priori (4,0), `m` = 50. Con poche recensioni il voto viene "tirato" verso 4,0: 5★ su 5 recensioni → 4,09, mentre 4,6★ su 5.000 → 4,59. |
| **Prezzo** | `0,5 − 0,5·log₂(prezzo / mediana)` limitato a 0…1 | Confronto con la mediana dei candidati dello stesso componente: alla mediana = 0,5, metà prezzo = 1, doppio = 0. |
| **Disponibilità** | ≤2 giorni = 1 · ≤5 = 0,8 · ≤10 = 0,5 · oltre = 0,2 · sconosciuta = 0,6 · non disponibile = 0 | Penalizza consegne lunghe. |

```
score = 100 · (w_val·S_val + w_prezzo·S_prezzo + w_disp·S_disp) / (w_val + w_prezzo + w_disp)
        + bonus Prime (3 punti)
        × 0,4 se il prodotto non è disponibile
```

Pesi di default: valutazione 0,5, prezzo 0,35, disponibilità 0,15. Tutti i parametri (pesi, bonus Prime,
media a priori, `m`, penalità, n. candidati) si cambiano da **Impostazioni**; gli score vengono ricalcolati.

## Come funziona la modalità Budget

È un **problema dello zaino a scelta multipla**: per ogni componente si sceglie *al più un* candidato,
con costo = prezzo × quantità e valore = score. L'obiettivo, in ordine di priorità, è:

1. includere **il maggior numero di componenti** possibile;
2. a parità, **massimizzare lo score totale**;
3. a parità, spendere meno.

L'ottimizzatore usa una programmazione dinamica esatta sulla *frontiera di Pareto* (costo, valore):
dopo ogni componente tiene solo le combinazioni non dominate, quindi resta veloce anche con budget alti.
Il risultato è verificato nei test contro una ricerca a forza bruta.

L'app poi spiega il risultato:

- **budget sufficiente** → stessa scelta della modalità migliore, con il margine residuo;
- **budget stretto** → alcuni componenti vengono **sostituiti con alternative più economiche** (elencate);
- **budget insufficiente** → indica il **costo minimo** per coprire tutti i componenti, **quanto manca**, e
  quali componenti sono stati **esclusi**;
- componenti **senza risultati** vengono segnalati a parte e non bloccano il calcolo.

Se scegli manualmente un candidato, l'ottimizzatore lo rispetta; i componenti esclusi o già acquistati
non entrano nel calcolo.
