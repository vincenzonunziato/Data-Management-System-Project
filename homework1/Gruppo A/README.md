# Gruppo A - Data Management GeoCache Project – Homework 1
Database MongoDB per un'app di geocaching costruita sui dati pubblici OpenCaching. La relazione è in [`RELAZIONE.md`](RELAZIONE.md). Questo file spiega da dove vengono i dati, come abbiamo lavorato e come rifare tutto da zero, in ordine.

## Requisiti

- MongoDB Community Server (usato: 9.0.4 su Windows), avviato in locale su `localhost:27017`
- `mongosh`, MongoDB Database Tools e, per mostrare i dati, MongoDB Compass
- Python 3.8 o successivo con `pymongo`: `pip install pymongo`

## Fonte dei dati

I dati vengono dai dump completi (*fulldump*) di OKAPI, l'interfaccia pubblica dei siti OpenCaching, per quattro nodi:

| Nodo | Sito | Dump generato il | Cache | Log | Utenti |
|---|---|---|---:|---:|---:|
| PL | opencaching.pl | 28 ottobre 2026 | 107.813 | 5.053.023 | 54.672 |
| DE | opencaching.de | 29 ottobre 2026 | 87.430 | 1.338.685 | 87.068 |
| US | opencaching.us | 2 novembre 2026 | 3.131 | 9.962 | 1.328 |
| RO | opencaching.ro | 2 novembre 2026 | 722 | 2.144 | 62 |
| **Totale** | | | **199.096** | **6.403.814** | **143.130** |

Indirizzi, date di acquisizione, impronte e licenze di ogni dump sono in `import/preprocessing/fonti.csv`. I dati del nodo DE sono sotto licenza CC BY-NC-ND: per questo il repository è privato e non contiene i dati completi, ma solo i campioni in `sample/`.

## Come abbiamo lavorato

Abbiamo seguito un ordine preciso: prima conoscere i dati, poi decidere, poi misurare l'effetto di ogni decisione. Ogni numero citato nella relazione viene da un file di output del repository.

1. **Raccolta e pulizia.** Prima di modificare i dump ne abbiamo descritto struttura, conteggi e anomalie (`import/preprocessing/profilo_okapi.json`). È servito subito: la documentazione di OKAPI chiama i log `log_entry`, mentre nei dump il tipo è `log`, e lo script di pulizia accetta entrambi. Poi abbiamo pulito e pseudonimizzato i dati (`quality_report.json`), segnalando le anomalie invece di correggerle o scartarle.
2. **Misure prima dello schema.** Prima di scegliere il modello abbiamo misurato i file puliti (`import/misure_modellazione.json`): log per cache e per utente, dimensione dei documenti rispetto al limite di 16 MB, log scritti al giorno. Le sezioni 1 e 2 della relazione si basano su queste misure: per esempio, tutti i log dentro la cache starebbero nei 16 MB (massimo 276 KB), mentre tutti i log dentro l'utente più attivo no (circa 10 MB e in crescita).
3. **Workload e modellazione.** Sei operazioni, tre collezioni, e nella cache una copia ridotta degli ultimi 20 log: metà delle cache ne ha al massimo 18. Il costo di questa scelta lo abbiamo misurato dopo l'import: la dimensione media di una cache passa da 824 a 2.884 byte.
4. **Import e controlli.** L'import confronta `recent_logs` con i log (2.763.242 elementi attesi e presenti, tutti in ordine). I documenti di esempio della relazione sono estratti dal database e non scritti a mano.
5. **Validazione.** Prima di applicare i validatori abbiamo verificato che i dati importati li rispettassero (0 violazioni). I test hanno trovato un nostro errore: avevamo dichiarato `difficulty` e `terrain` come `double`, ma `mongosh` scrive 4.0 come intero e una copia di una cache reale veniva rifiutata. Ora accettano qualsiasi tipo numerico.
6. **Indici.** Ogni indice è misurato con `explain("executionStats")` prima e dopo, sulla mediana di 3 esecuzioni. La prima versione degli indici di OP2 e OP4 non aveva `_id` in coda (`explain/riepilogo_v1.0.json`). Scrivendo il CRUD ci siamo accorti che, con molte date al giorno, la paginazione per sola data saltava dei log (1 su 1.117 nella cache più commentata). Abbiamo corretto gli indici e rifatto le misure (`explain/riepilogo.json`), documentando il costo: circa 487 MB in più.
7. **CRUD e coerenza.** Prima di scrivere gli aggiornamenti dei contatori abbiamo verificato sui dati come sono calcolati (`crud/verifica_coerenza_output.json`). `founds` conta "Found it" e "Attended", `recommendations` i log raccomandati; `last_found` coincide con i log solo nell'83% delle cache, quindi lo ricalcoliamo solo quando serve. Lo scenario esegue le operazioni su dati reali e controlla che tutto torni identico.
8. **Query e aggregation.** La pipeline A1 conferma i fusi orari dei nodi: i conteggi per anno coincidono con quelli fatti sui file. I tempi di una sola esecuzione cambiavano molto da una volta all'altra, quindi i confronti tra ordini di stage usano la mediana di 3 esecuzioni.

Abbiamo usato un assistente AI come supporto alla progettazione, alla scrittura degli script e alla stesura dei testi. Abbiamo discusso e confermato la fattibilità di quanto pensato; le esecuzioni e i controlli dei risultati sono nostri. Il dettaglio, con i suggerimenti che abbiamo scartato, è nella sezione 7 della relazione.

## Preprocessing (già eseguito)

Gli script sono in `import/preprocessing/`, e i dati puliti che producono sono il punto di partenza dell'import.

1. `raccolta_okapi.py` scarica i dump e registra le fonti in `fonti.csv`.
2. `profila_dump_okapi.py` descrive struttura, conteggi e anomalie dei dump (risultato: `profilo_okapi.json`, con i dati personali mascherati).
3. `pulisci_okapi.py` scrive per ogni nodo `geocaches.jsonl`, `logs.jsonl` e `users.jsonl` (risultato: `quality_report.json`):
   - **dati personali:** toglie username, identificativi originali, indirizzi dei profili e testi dei commenti (resta la lunghezza, `comment_length`). Al posto degli identificativi di utenti e log mette codici pseudonimi: HMAC-SHA256 troncato a 32 caratteri esadecimali, calcolato da `pseudonimizza.py`. La chiave HMAC è segreta e non è nel repository; chi rifà la pulizia con un'altra chiave ottiene gli stessi dati con codici diversi;
   - **descrizioni lunghe:** non vengono copiate; restano la lunghezza (`description_length`) e le lingue (`languages`);
   - **posizioni:** diventano GeoJSON `Point` con coordinate `[lon, lat]`;
   - **paesi:** i nomi diventano codici ISO tramite `country_map.json`;
   - **anomalie:** sono segnalate in `quality_flags` invece di essere corrette o scartate.

`config.example.json` mostra il formato del file di configurazione; quello vero, con le chiavi, non è nel repository.

`import/misure_modellazione.py` misura i file puliti (log per cache e per utente, pesi, campi, ritmo dei log); il risultato è `import/misure_modellazione.json`.

## Esecuzione da zero

I comandi si lanciano dalla cartella `homework1/Gruppo A` del repository; il nome contiene uno spazio, quindi va tra virgolette: `cd "homework1\Gruppo A"`. `"…\dati puliti"` è la cartella dei dati puliti, con dentro `PL`, `DE`, `US` e `RO`.

### 1. Import

```
python import\importa.py "…\dati puliti" --ricrea
```

Crea il database `opencaching` con tre collezioni: `caches` (`_id` = codice della cache), `logs` (`_id` = `log_id`) e `users` (`_id` = `user_id`). Rispetto ai file puliti cambia solo questo:

- il campo chiave diventa `_id`;
- le date diventano date vere in UTC. Lo scostamento orario originale non si conserva; `logs.date_created`, che ha solo il giorno, diventa la mezzanotte UTC;
- ogni cache riceve `recent_logs`, la copia ridotta dei suoi ultimi 20 log, costruita con una pipeline (`$group` con `$topN`, poi `$merge`).

Lo script non crea né validatori né indici, a parte quello su `_id`: così gli `explain()` "prima" partono da collezioni senza indici. Alla fine scrive `import/report_import.json`, che contiene:
- i conteggi per nodo e collezione;
- i controlli su `recent_logs`;
- `stats()` di ogni collezione prima e dopo `recent_logs`.

`--ricrea` cancella e ricarica le collezioni se esistono già.

### 2. Documenti di esempio

```
python import\estrai_esempi.py
```

Scrive `import/esempi.json`: una cache reale, il suo log più recente e l'autore di quel log. Sono gli esempi della sezione 2 della relazione.

### 3. Validazione

```
mongosh "mongodb://localhost:27017/opencaching" schema\applica_validatori.js
mongosh "mongodb://localhost:27017/opencaching" schema\test_rifiuti.js
```

- `applica_validatori.js` applica i validatori `schema/*.validator.json` con `collMod` (`validationLevel: "strict"`, `validationAction: "error"`). Prima conta i documenti importati che li violerebbero e, se ce ne sono, indica i campi responsabili. Misura anche i casi citati nella relazione per i vincoli non imposti. Risultato: `schema/applica_validatori_output.json`.
- `test_rifiuti.js` prova inserimenti e aggiornamenti sbagliati, più due operazioni corrette di controllo, su documenti di prova copiati da documenti reali, che alla fine cancella. Risultato, con codice e messaggio d'errore di ogni caso: `schema/test_rifiuti_output.json`.

I validatori si vedono anche in Compass, nella scheda *Validation* di ogni collezione.

### 4. Indici ed explain

```
mongosh "mongodb://localhost:27017/opencaching" explain\misura_explain.js
```

Gli indici sono definiti in `indexes/indici.json`. Lo script:
1. controlla che ci siano solo gli indici su `_id`;
2. ricava dai dati i parametri delle query: il punto con più cache disponibili, la cache con più log, l'utente con più log;
3. esegue le query delle operazioni con `explain("executionStats")`, crea gli indici e ripete le stesse query;
4. misura, e poi cancella, l'indice scartato per OP4 e l'ordine alternativo dell'indice di OP5.

Ogni explain è eseguito 3 volte: si salva per intero l'ultimo e si riporta la mediana dei tempi. Risultati:
- `explain/<misura>_prima.json`, `explain/<misura>_dopo.json` e quelli delle due alternative: explain completi;
- `explain/riepilogo.json`: parametri, stage, chiavi e documenti esaminati, tempi, dimensioni degli indici;
- `indexes/stats_<collezione>.json`: `stats()` completo di ogni collezione.

`explain/riepilogo_v1.0.json` è la prima misura, fatta con gli indici di OP2 e OP4 senza `_id`: la conserviamo perché è il confronto citato nella relazione.

Per ricreare solo gli indici, senza misure: `mongosh "mongodb://localhost:27017/opencaching" indexes\crea_indici.js`.

### 5. CRUD

```
mongosh "mongodb://localhost:27017/opencaching" crud\verifica_coerenza.js
mongosh "mongodb://localhost:27017/opencaching" crud\scenario.js
```

- `crud/operazioni.js` contiene le funzioni delle operazioni (letture OP1, OP2, OP4, OP5; scritture OP3 e OP6) e si carica in `mongosh` con `load("crud/operazioni.js")`.
- `verifica_coerenza.js` ricalcola dai log i dati duplicati (contatori e date delle cache e degli utenti) e conta quanti coincidono con quelli salvati. Non modifica nulla. Risultato: `crud/verifica_coerenza_output.json`.
- `scenario.js` esegue le operazioni su una cache e un utente reali, con log e un utente di prova: registra, corregge e cancella un log, crea un utente con l'upsert, sposta un GeoKret e lo riporta. Poi controlla che i documenti toccati siano tornati identici a com'erano. In ogni caso, alla fine, cancella i documenti di prova e, se serve, rimette le copie iniziali. Risultato: `crud/scenario_output.json`.

Senza replica set non ci sono transazioni: ogni scrittura parte dal log e poi aggiorna i dati derivati.

### 6. Query e aggregation

```
mongosh "mongodb://localhost:27017/opencaching" queries\query.js
mongosh "mongodb://localhost:27017/opencaching" queries\aggregation.js
```

- `query.js` esegue tre query con operatori diversi (confronto, logici, su array, proiezione, ordinamento, paginazione) e ne salva risultati ed explain in `queries/query_output.json`.
- `aggregation.js` esegue tre pipeline e salva i risultati in `queries/aggregation_output.json`:
  - log per anno nell'ora locale di ogni nodo, confrontati con l'anno in UTC e con i conteggi fatti sui file puliti;
  - paesi con più ritrovamenti nel 2025, con `$lookup` e `$unwind`;
  - cache disponibili i cui ultimi tre log sono "Didn't find it", con `$unwind` su `recent_logs`.

  Per le ultime due esegue anche una variante con gli stage in un altro ordine, 3 volte ciascuna alternandole, riporta le mediane dei tempi e controlla che il risultato sia lo stesso.

### 7. Campione

```
mongosh "mongodb://localhost:27017/opencaching" sample\estrai_campione.js
```

Scrive `sample/caches.json`, `sample/logs.json` e `sample/users.json`: 1000 documenti per collezione scelti con `$sample`, in Extended JSON. Un campione si ricarica in un database di prova con, per esempio, `mongoimport --db prova --collection caches --jsonArray --file sample\caches.json`.

## Tempi misurati

Sul computer usato per il progetto (Windows, 8 GB di RAM, MongoDB 9.0.4), dai file di output:

| Passo | Tempo |
|---|---|
| Import (`importa.py`), compresa la costruzione di `recent_logs` (10,6 minuti) | 17 minuti |
| Controllo e applicazione dei validatori (`applica_validatori.js`) | 1 minuto e 40 secondi |
| Creazione dei quattro indici (in `misura_explain.js`) | 72 secondi, di cui 34 per ciascuno dei due indici su `logs` |
| Verifica di coerenza (`verifica_coerenza.js`) | 87 secondi |
| Pipeline A1 (`aggregation.js`) | 23 secondi |
| Pipeline A2 e la sua variante (mediane di 3 esecuzioni) | 10 e 40 secondi |

## Struttura

```
RELAZIONE.md   relazione sul template del corso
README.md      questo file
import/        import, documenti di esempio, misure sui dati puliti;
               preprocessing/ con gli script di raccolta e pulizia e i loro rapporti
schema/        validatori $jsonSchema, applicazione, test degli inserimenti rifiutati e loro output
crud/          operazioni CRUD, scenario sui dati reali, verifica di coerenza e loro output
indexes/       definizione e creazione degli indici, stats() delle collezioni
explain/       misura degli indici, explain() prima e dopo, riepiloghi
queries/       query e pipeline di aggregation, con i loro output
sample/        campione casuale di 1000 documenti per collezione
```
