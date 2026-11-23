# Relazione – Gruppo A - Data Management GeoCache Project
Componenti: Vincenzo Antonio Nunziato IE22700268 - Claudia Montefusco IE22700188

## Dominio e applicazione (max 150 parole)

L'applicazione è un'app per geocacher sui dati pubblici di quattro nodi OpenCaching (Polonia, Germania, Stati Uniti, Romania): 199.096 cache, 6.403.814 log e 143.130 utenti pseudonimizzati. Una cache è un luogo, di solito un contenitore nascosto, di cui il sito pubblica le coordinate; un log è il resoconto che un utente lascia dopo averla cercata ("Found it", "Didn't find it", commenti…); un GeoKret è un oggetto con un codice tracciabile che i giocatori spostano da una cache all'altra. L'utente cerca le cache disponibili vicine, ne apre la scheda con i log più recenti e poi registra un log. Può consultare il profilo di un utente, cercare cache per paese e caratteristiche e aggiornare i GeoKrety presenti quando ne preleva o ne lascia uno. I log sono i dati più numerosi e gli unici in crescita continua (329.595 nel 2025); le cache sono poche, stabili e lette di continuo.
## 1. Operazioni e workload
| ID  | Operazione | Tipo (R/W) | Frequenza stimata (A/M/B) | Campi di filtro/ordinamento | Motivazione della stima (1-2 righe) |
|-----|------------|------------|-------------------|-----------------------------|----------------------------------|
| OP1 | Cache disponibili vicine a un punto | R | A | `location` (vicinanza), `status` = Available, `type` facoltativo; ordinamento per distanza | Con questa ricerca inizia ogni uscita e si ripete a ogni spostamento. Le cache disponibili sono 94.549 (47,5%): il filtro sullo stato dimezza i candidati. |
| OP2 | Scheda di una cache con gli ultimi 20 log; "mostra altri" per i più vecchi | R | A | `code`; log per `cache_code`, `date` decrescente, limit | Segue quasi ogni OP1. Metà delle cache ha al massimo 18 log, ma la più commentata ne ha 1.117. |
| OP3 | Registrare un log; più raramente correggerlo o cancellarlo | W | M | inserimento del log; cache per `code` (`founds`, `notfounds`, `last_found`); utente per `user_id` (upsert) | Nel 2025 sono stati scritti 329.595 log: 903 al giorno in media, al massimo 3.791, ad agosto 2,6 volte quelli di dicembre. Restano molti meno delle letture. |
| OP4 | Profilo di un utente: contatori e storico paginato | R | M | `user_id`, `type` facoltativo; `date` decrescente, limit | Lo apre chi gioca abitualmente, non a ogni ricerca. Metà degli utenti ha al massimo 3 log, ma 163 ne hanno più di 5.000: la paginazione è necessaria. |
| OP5 | Ricerca per paese e caratteristiche | R | M | `country`, `status`, `type` (uguaglianza); `recommendations`, poi `founds` (ordinamento); `difficulty`, `terrain` (intervallo) | Serve a pianificare un'uscita, quindi è meno frequente di OP1. Solo Polonia + Traditional + Available sono 47.306 cache: senza un indice adatto andrebbero ordinate in memoria. |
| OP6 | Spostare un GeoKret: prelevarlo da una cache o lasciarlo in un'altra | W | B | `code`; `geokrety.gk_code` (`$pull` / `$push`) | Riguarda 10.244 cache (5,1%). Ogni GeoKret risulta in una sola cache: spostarlo vuol dire toglierlo da una e aggiungerlo all'altra. |

## 2. Modellazione (max 120 parole per relazione)
 
Tre collezioni: `caches` (`_id` = codice della cache), `logs` (`_id` = `log_id`), `users` (`_id` = `user_id`). Le chiavi naturali, già univoche, fanno da `_id` e non richiedono un indice in più.
 
### Relazione 1: cache → log
 
- **Cardinalità:** 1:N. Per cache: mediana 18 log, massimo 1.117.
- **Scelta:** ibrido. I log stanno in `logs` (riferimento `cache_code`); la cache tiene una copia ridotta degli ultimi 20 (`recent_logs`).
- **Alternative scartate:**
  - *tutti i log nella cache*: starebbero nei 16 MB (massimo 276 KB), ma OP1 e OP5 leggerebbero documenti 10 volte più pesanti e OP4 dovrebbe cercare dentro ogni cache;
  - *solo riferimento*: OP2 farebbe sempre una seconda query.
- **Operazioni che motivano la scelta:** OP2 (A) legge cache e ultimi log insieme; OP3 inserisce in `logs` e aggiorna `recent_logs`.
- **Rischio al crescere dei dati:** `$slice` tiene l'array a 20 elementi. Misurato: `avgObjSize` da 824 a 2.884 byte, collezione da 164 a 574 MB. La copia va riallineata se un log cambia o sparisce.
- **Esempio:** `caches` (campo `recent_logs`) e `logs` [in fondo alla sezione](#documenti-di-esempio).
-------------------------------------------
 
### Relazione 2: utente → log
 
- **Cardinalità:** 1:N. Per utente: mediana 3 log, massimo 41.589. Con la relazione 1 forma la N:M utenti–cache, di cui il log è l'entità associativa.
- **Scelta:** riferimento (`logs.user_id`); nell'utente solo i contatori `logs_total`, `founds`, `first_log`, `last_log`.
- **Alternativa scartata:** *log dentro l'utente*. L'utente più attivo arriverebbe a circa 10 MB, oltre metà del limite, e crescerebbe ancora; OP2 dovrebbe cercare i log di una cache dentro 143.130 utenti.
- **Operazioni che motivano la scelta:** OP4 legge i contatori e lo storico paginato; OP3 aggiorna i contatori con un upsert.
- **Rischio al crescere dei dati:** nessun array. I contatori sono derivati: `$inc`, `$min` e `$max` li allineano, ma cancellando il primo o l'ultimo log le date vanno ricalcolate.
- **Esempio:** `users` e `logs` (campo `user_id`) [in fondo alla sezione](#documenti-di-esempio).
-------------------------------------------
 
### Relazione 3: proprietario → cache
 
- **Cardinalità:** 1:N. 24.573 proprietari: mediana 2 cache, massimo 5.757.
- **Scelta:** riferimento (`caches.owner_id` → `users._id`); nell'utente solo il contatore `caches_owned`.
- **Alternative scartate:**
  - *cache dentro il proprietario*: un solo documento arriverebbe a 4,9 MB, e OP1 e OP5, che cercano cache per posizione e caratteristiche, dovrebbero entrare negli utenti;
  - *array di codici nell'utente*: non servirebbe a nessuna operazione.
- **Operazioni che motivano la scelta:** OP1 e OP5 leggono le cache senza il proprietario; OP4 mostra solo il conteggio.
- **Rischio al crescere dei dati:** nessun array; `caches_owned` cambia solo quando nasce o viene cancellata una cache, operazioni fuori dal workload.
- **Esempio:** `caches` (campo `owner_id`) e `users` (campo `caches_owned`) [in fondo alla sezione](#documenti-di-esempio).
-------------------------------------------
 
### Relazione 4: cache → GeoKret
 
- **Cardinalità:** 1:N. 10.244 cache ne contengono: mediana 1, p99 14, massimo 377. Ogni GeoKret è in una sola cache.
- **Scelta:** embedding (`geokrety: [{gk_code, gk_id}]`).
- **Alternativa scartata:** *collezione `geokrety` con `cache_code`*. Lo spostamento sarebbe un solo update, ma OP2 (A) pagherebbe una query in più per favorire OP6 (B); OpenCaching, del GeoKret, dà solo il codice.
- **Operazioni che motivano la scelta:** OP2 li legge con la cache; OP6 li toglie con `$pull` e li aggiunge con `$push`.
- **Rischio al crescere dei dati:**
  - *dimensione*: nessun limite formale, ma al massimo 377 elementi (circa 15 KB);
  - *coerenza*: prelievo e deposito sono due update separati, come nella realtà: nel frattempo il GeoKret è nelle mani dell'utente, quindi non serve una transazione.
- **Esempio:** `caches` (campo `geokrety`) [in fondo alla sezione](#documenti-di-esempio).
-------------------------------------------
 
### Relazione 5: cache → punti aggiuntivi, aree protette, attributi
 
- **Cardinalità:** 1:N. Per cache al massimo 125 punti aggiuntivi, 6 aree protette, 46 attributi (codici di un catalogo fisso).
- **Scelta:** embedding.
- **Alternativa scartata:** *collezioni separate*. Questi elementi non hanno un'identità propria né operazioni che li leggano da soli.
- **Operazioni che motivano la scelta:** OP2 li mostra insieme alla cache.
- **Rischio al crescere dei dati:** array piccoli, che cambiano solo quando il proprietario modifica la cache.
- **Esempio:** `caches` (campi `alt_waypoints`, `protection_areas`, `attributes`) [in fondo alla sezione](#documenti-di-esempio).
-------------------------------------------
 

### Documenti di esempio

Estratti dal database con `import/estrai_esempi.py`. Le date sono in Extended JSON (`$date`, in UTC). In `caches` sono mostrati 2 dei 14 elementi di `recent_logs`; il documento completo è in `import/esempi.json`.

`caches`
```js
{
  "_id": "OC10412",
  "node": "DE",
  "name": "Die Ypsilon-Burg",
  "type": "Other",
  "status": "Available",
  "size": "none",
  "difficulty": 1.0,
  "terrain": 1.5,
  "rating_votes": 0,
  "recommendations": 1,
  "founds": 13,
  "notfounds": 0,
  "watchers": 13,
  "willattends": 0,
  "trip_time": 0.33,
  "trip_distance": 0.3,
  "req_passwd": true,
  "needs_maintenance": false,
  "location": {"type": "Point", "coordinates": [9.343633, 48.786083]},
  "country_raw": "Germany",
  "country": "DE",
  "state": "Baden-Württemberg",
  "date_hidden": {"$date": "2013-11-15T23:00:00Z"},
  "date_created": {"$date": "2013-11-16T19:41:11Z"},
  "last_modified": {"$date": "2020-04-26T15:41:25Z"},
  "last_found": {"$date": "2022-02-12T23:00:00Z"},
  "owner_id": "6cff3696432c29120e38b2da5cad3f8e",
  "attributes": ["A1", "A33", "A21", "A30", "A39", "A44", "A47", "A52", "A71"],
  "languages": ["de"],
  "description_length": 1762,
  "short_description": "Die Eibenburg der Stettener Herrschaft",
  "images_count": 6,
  "protection_areas": [
    {
      "type": "Landschaftsschutzgebiet",
      "name": "Kappelberg, Kernen, Haldenbach-, Strümpfelbach- und Beutelsbachtal mit"
    }
  ],
  "alt_waypoints": [
    {
      "type": "parking",
      "location": {"type": "Point", "coordinates": [9.34265, 48.784933]}
    },
    {"type": "stage", "location": {"type": "Point", "coordinates": [9.341317, 48.787583]}},
    {"type": "poi", "location": {"type": "Point", "coordinates": [9.344867, 48.790717]}},
    {"type": "stage", "location": {"type": "Point", "coordinates": [9.344083, 48.780283]}}
  ],
  "geokrety": [{"gk_code": "GK8F03", "gk_id": 36611}],
  "url": "https://www.opencaching.de/viewcache.php?wp=OC10412",
  "recent_logs": [
    {
      "log_id": "5764814d89e0dc0f14017ccf991b2578",
      "user_id": "b44eac2ea618f18fa7196e70bca55e87",
      "type": "Found it",
      "date": {"$date": "2022-02-12T23:00:00Z"},
      "recommended": false
    },
    {
      "log_id": "0ae82b2f594d54c5c692b791e284988d",
      "user_id": "6cff3696432c29120e38b2da5cad3f8e",
      "type": "Ready to search",
      "date": {"$date": "2017-11-11T23:00:00Z"},
      "recommended": false
    },
    // … altri 12 elementi, fino al log del 2013-12-26
  ]
}
```

`logs` (il log più recente della cache sopra)
```json
{
  "_id": "5764814d89e0dc0f14017ccf991b2578",
  "node": "DE",
  "cache_code": "OC10412",
  "user_id": "b44eac2ea618f18fa7196e70bca55e87",
  "type": "Found it",
  "date": {"$date": "2022-02-12T23:00:00Z"},
  "date_created": {"$date": "2022-02-13T00:00:00Z"},
  "recommended": false,
  "comment_length": 130,
  "images_count": 1
}
```

`users` (l'autore di quel log)
```json
{
  "_id": "b44eac2ea618f18fa7196e70bca55e87",
  "node": "DE",
  "caches_owned": 32,
  "logs_total": 249,
  "founds": 209,
  "first_log": {"$date": "2015-03-21T23:00:00Z"},
  "last_log": {"$date": "2026-10-20T10:42:34Z"}
}
```

## 3. Validazione (max 100 parole)
Validatori in `schema/*.validator.json`, applicati con `validationLevel: "strict"` dopo averli verificati sui dati importati: 0 violazioni su 6.746.040 documenti.
- Obbligatori i campi filtrati o ordinati dalle operazioni (`status`, `type`, `founds`, `date`…).
- `enum` per tipi, stati e nodi: varianti come "traditional" o "Found It" sparirebbero dai filtri di OP1, OP4 e OP5.
- Date di tipo data: come stringhe, OP4 le ordinerebbe male.
- Coordinate entro ±180/±90; `difficulty` e `terrain` tra 1 e 5.
- `recent_logs` di massimo 20 elementi: blocca un `$push` senza `$slice`.
- `users`: `$expr` impone `founds ≤ logs_total`.

Esempio di inserimento rifiutato (`schema/test_rifiuti_output.json`, MongoDB 9.0.4, codice 121):
- caso B: `db.logs.insertOne({... type: "Found It"})` → `enum` di `type` → `Document failed validation`: `propertyName: "type"`, `reason: "value was not found in enum"`, `consideredValue: "Found It"`
- caso D: cache con coordinate invertite `[32.819917, -97.1956]` → `minimum` di `location.coordinates[1]` → `Document failed validation`: `itemIndex: 1`, `reason: "comparison failed"`, `consideredValue: -97.1956`
- caso E: `$push` del 21esimo elemento senza `$slice` → `maxItems` di `recent_logs` → `Plan executor error during update :: caused by :: Document failed validation`: `reason: "array did not match specified length"`, `numberOfItems: 21`
Vincolo NON imposto e motivo: `watchers ≥ 0`. 4 cache hanno −1: con `strict`, OP3 non potrebbe più aggiornarle.


## 4. CRUD (max 80 parole)
| Operazione | File | OP di riferimento (sezione 1) |
|------------|------|-------------------|
| Create: `insertOne` del log; `$push` con `$each`/`$sort`/`$slice` in `recent_logs`; `$inc`, `$max`; upsert dell'utente | `crud/operazioni.js` → `op3RegistraLog` | OP3 |
| Update: `findOneAndUpdate` del tipo; elemento di `recent_logs` con `arrayFilters` | `crud/operazioni.js` → `op3CorreggiTipo` | OP3 |
| Delete: `findOneAndDelete` del log; `$pull` da `recent_logs` e riempimento | `crud/operazioni.js` → `op3CancellaLog` | OP3 |
| Update su array annidato: `$pull` e `$push` di un GeoKret | `crud/operazioni.js` → `op6Preleva`, `op6Lascia` | OP6 |
| Read: `$near`; scheda; pagine per chiave (`date`, `_id`); profilo; ricerca | `crud/operazioni.js` → `op1CacheVicine`, `op2Scheda`, `op2MostraAltri`, `op4Profilo`, `op5Ricerca` | OP1, OP2, OP4, OP5 |
| Tutte le operazioni sui dati reali, con verifica del ripristino | `crud/scenario.js` → `crud/scenario_output.json` | tutte |
| Confronto dei dati duplicati con i log | `crud/verifica_coerenza.js` → `crud/verifica_coerenza_output.json` | OP3 |

Coerenza dei dati duplicati: senza replica set non ci sono transazioni, quindi ogni scrittura modifica prima il log, fonte di verità, poi cache e utente. Le regole dei contatori vengono dai dati (`crud/verifica_coerenza_output.json`): `founds` = Found it + Attended (193.450 cache su 193.513), `notfounds` = Didn't find it (193.506), `recommendations` = log raccomandati (193.396); i contatori degli utenti coincidono tutti. `last_found` coincide solo nell'83%: si ricalcola dai log solo se il log tolto lo determinava. `crud/scenario.js` riporta cache e utente identici a prima.



## 5. Indici (max 100 parole per indice)
Misure di `explain/misura_explain.js` su MongoDB 9.0.4 (riepilogo in `explain/riepilogo.json`). I parametri vengono dai dati: il punto con più cache disponibili (Szczecin, 836 nella cella di 0,1°), la cache con più log (OP18C6, 1.117), l'utente con più log (41.589). I tempi sono la mediana di 3 esecuzioni.

| Indice | OP servite | Stage prima → dopo | docsExamined prima → dopo | keysExamined | nReturned | ms prima → dopo | File explain |
|--------|------------|--------------------|---------------------------|--------------|-----------|-----------------|--------------|
| `caches {status: 1, location: "2dsphere"}` | OP1 | COLLSCAN → IXSCAN + FETCH (`$geoWithin`, 5 km) | 199.096 → 947 | 0 → 966 | 877 | 568 → 7 | `OP1_within_prima/dopo.json` |
| idem, con `$near` (20 più vicine) | OP1 | errore 291 → GEO_NEAR_2DSPHERE | – → 221 | – → 276 | 20 | – → 3 | `OP1_near_prima/dopo.json` |
| `logs {cache_code: 1, date: -1, _id: -1}` | OP2 ("mostra altri"), OP3 | COLLSCAN + SORT → IXSCAN + FETCH | 6.403.814 → 40 | 0 → 40 | 20 | 8.861 → 1 | `OP2_mostra_altri_prima/dopo.json` |
| `logs {user_id: 1, date: -1, _id: -1}` | OP4, OP3 | COLLSCAN + SORT → IXSCAN + FETCH | 6.403.814 → 20 | 0 → 20 | 20 | 6.208 → 0 | `OP4_storico_prima/dopo.json` |
| idem, filtro `type: "Didn't find it"` | OP4 | COLLSCAN + SORT → IXSCAN + FETCH | 6.403.814 → 4.375 | 0 → 4.375 | 20 | 6.083 → 22 | `OP4_storico_per_tipo_prima/dopo.json` |
| `caches {country, status, type, recommendations: -1, founds: -1, difficulty, terrain}` | OP5 | COLLSCAN + SORT → IXSCAN + FETCH | 199.096 → 20 | 0 → 30 | 20 | 388 → 0 | `OP5_ricerca_prima/dopo.json` |

OP1: senza indice geografico `$near` non si può eseguire (codice 291, `unable to find index for $geoNear query`): l'indice è indispensabile, non solo più veloce. `status` precede il campo geografico perché è un filtro di uguaglianza. I 70 documenti letti e scartati (947 contro 877) sono nelle celle dell'indice ma fuori dal cerchio.

OP2: "mostra altri" riparte dalla coppia (`date`, `_id`) dell'ultimo log mostrato. Con la sola data i log con la stessa data verrebbero saltati: su OP18C6, 1 su 1.117 (`crud/scenario_output.json`). Per questo `_id` chiude l'indice, che porta però da 103 a 346 MB: gli `_id` sono 32 caratteri casuali, che non si comprimono. Lo usa anche OP3 per riempire `recent_logs` quando un log viene cancellato.

OP4: stessa struttura e stesso motivo per `_id` (334 MB). Per l'utente più attivo il primo blocco di storico scende da 6 secondi a meno di 1 ms. Con il filtro per tipo l'indice legge 4.375 log per trovarne 20 "Didn't find it", perché il tipo è filtrato dopo il FETCH: 22 ms.

Indici composti – ordine dei campi (se ESR): OP5 è Equality (`country`, `status`, `type`), Sort (`recommendations`, `founds`), Range (`difficulty`, `terrain`). Misurato anche l'ordine Equality-Range-Sort (`OP5_ricerca_ordine_ERS.json`): compare uno stage SORT in memoria, le chiavi esaminate salgono da 30 a 38.885 e il tempo da 0 a 141 ms. Con ESR l'indice legge già nell'ordine richiesto e filtra difficoltà e terreno sulle chiavi, senza leggere i documenti.
Indice scartato (e perchè): `logs {user_id: 1, type: 1, date: -1, _id: -1}` per OP4. Con il filtro per tipo esamina 20 chiavi invece di 4.375 (1 ms invece di 22: `OP4_storico_per_tipo_indice_scartato.json`), ma lo storico senza filtro, il caso più frequente, richiede un SORT su tutte le 41.589 chiavi dell'utente: 112 ms invece di 0 (`OP4_storico_indice_scartato.json`). Costerebbe altri 338 MB e un terzo indice su `logs` da aggiornare a ogni inserimento di OP3.


## 6. Query e aggregation
Query (`queries/query.js`; risultati ed explain in `queries/query_output.json`):

| Query | Operatori | Risultato | Piano (explain) |
|-------|-----------|-----------|-----------------|
| Q1: cache disponibili mai trovate, esclusi eventi, webcam e virtuali, dalle più recenti | `$eq`, `$nin`, proiezione, `sort`, `limit` | 3.491 cache | COLLSCAN + SORT, 199.096 documenti, 305 ms |
| Q2: sfide (difficoltà o terreno ≥ 4,5) già trovate in Polonia o Germania, per raccomandazioni | `$or`, `$gte`, `$gt`, `$in`, proiezione, `sort`, `limit` | 1.782 cache | due IXSCAN unite da OR, poi SORT: 31.922 chiavi, 282 ms |
| Q3: seconda pagina delle cache con almeno 3 GeoKrety e un parcheggio | `$exists` su `geokrety.2`, `$elemMatch`, `$slice` in proiezione, `sort`, `skip`, `limit` | 49 cache | IXSCAN su `_id` per l'ordinamento, 123.379 documenti letti, 437 ms |

Pipeline (`queries/aggregation.js`; risultati in `queries/aggregation_output.json`).

A1: log per anno nell'ora locale del nodo
| Stage | Ruolo (1 riga) |
|-------|----------------|
| `$match` | esclude i 7 log con la data segnalata, come nei conteggi sui file |
| `$project` | anno con `$year` nel fuso del nodo (Europe/Warsaw, Europe/Berlin, Europe/Bucharest, America/Chicago) |
| `$group` | conta i log per anno e nodo |
| `$sort` | ordina per anno e nodo |

L'ordine degli stage influisce sulle prestazioni? Poco: `$match` all'inizio toglie solo 7 documenti; i 23 s sono la lettura dei 6,4 milioni di log. Il risultato coincide anno per anno con i conteggi sui file; con l'anno in UTC 829 log cambierebbero anno.

A2: paesi con più ritrovamenti nel 2025 (`$lookup`, `$unwind`)
| Stage | Ruolo (1 riga) |
|-------|----------------|
| `$match` | i "Found it" del 2025: 299.360 log |
| `$group` | ritrovamenti per cache: 51.737 cache |
| `$lookup` | paese della cache, tramite l'indice `_id` di `caches` |
| `$unwind` | trasforma l'array di un elemento prodotto da `$lookup` in un documento |
| `$group` | somma per paese |
| `$sort` | per ritrovamenti decrescenti |
| `$limit` | i primi 10 (Polonia 277.543, Germania 16.689, Rep. Ceca 1.260…) |

L'ordine degli stage influisce sulle prestazioni? Sì: raggruppando per cache prima del `$lookup` i lookup scendono da 299.360 a 51.737, e il tempo da 40,2 a 10,2 s (mediane di 3 esecuzioni), con lo stesso risultato.

A3: cache disponibili con gli ultimi 3 log "Didn't find it" (`$unwind` su `recent_logs`)
| Stage | Ruolo (1 riga) |
|-------|----------------|
| `$match` | cache disponibili con un "Didn't find it" come log più recente: 6.365 |
| `$unwind` | un documento per elemento di `recent_logs`, con la sua posizione |
| `$match` | tiene i primi 3 elementi |
| `$group` | conta i "Didn't find it" fra i primi 3 |
| `$match` | tiene le cache con 3 su 3: 181 |
| `$sort` | dalla più recente |

L'ordine degli stage influisce sulle prestazioni? Sì, meno del previsto: con `$unwind` prima del primo `$match` l'ottimizzatore sposta comunque il filtro su `status` prima dell'`$unwind` (`explain_variante`), ma si srotolano 1.411.969 elementi invece di 105.564: 2,6 contro 1,3 s (mediane di 3). La pipeline non legge `logs`: le basta `recent_logs`.


## 7. Riflessione critica e uso dell'AI (max 250 parole)
Parti in cui è stata usata l'AI: abbiamo usato un assistente AI (Claude, di Anthropic) come supporto: per discutere workload, modellazione e indici a partire dalle nostre misure, per scrivere e correggere gli script (pulizia, import, validatori, explain, CRUD, query) e per una prima stesura di relazione e README. Abbiamo deciso noi l'ambito e progettazione; tramite AI abbiamo discusso e validato ogni scelta.

Un suggerimento rifiutato e perché: per OP2 e OP4 l'AI aveva proposto gli indici `{cache_code, date}` e `{user_id, date}`, con "mostra altri" filtrato su `date` minore dell'ultima mostrata. Scrivendo il CRUD ci siamo accorti che molte date hanno solo il giorno: i log con la stessa data dell'ultimo mostrato sarebbero stati saltati (su OP18C6, 1 su 1.117). Abbiamo aggiunto `_id` agli indici, paginato per (`date`, `_id`) e rifatto le misure (la prima è in `explain/riepilogo_v1.0.json`). Altri due casi: `difficulty` dichiarato `double` rifiutava le copie scritte da `mongosh`, che salva 4.0 come intero; e i tempi di una sola esecuzione delle pipeline cambiavano molto da una volta all'altra, quindi ora sono mediane di 3.

La decisione di cui siamo meno convinti: `_id` in coda agli indici di `logs`. Porta i due indici da 103 e 90 MB a 346 e 334 MB per non perdere pochi log. Con identificativi binari invece di stringhe di 32 caratteri lo spazio si ridurrebbe, anche per l'indice `_id` (581 MB), ma non l'abbiamo misurato.
