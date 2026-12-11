# Data Management Systems — Homework 1

**Gruppo B**  
Caldarelli Giovanni — E22700224  
Falcone Michele — E22700148

## Progetto

Il progetto riguarda la gestione documentale degli oggetti tracciabili GeoKrety, dei relativi movimenti e delle informazioni geografiche associate a OpenStreetMap. Il modello è stato realizzato in MongoDB e comprende quattro collezioni:

| Collezione | Contenuto | Documenti nel dataset completo |
| :---- | :---- | ----: |
| geokrety | Anagrafica e stato degli oggetti tracciabili | 111.106 |
| gk\_moves | Azioni e punti degli storici di spostamento | 3.190.978 |
| gk\_users | Utenti pseudonimizzati e contatori di attività | 28.385 |
| osm\_links | Associazioni fra waypoint ed elementi OpenStreetMap | 44.059 |

Le operazioni previste comprendono consultazione delle cronologie, ricerche geospaziali, registrazione e correzione dei movimenti, consultazione dell'attività degli utenti e analisi ambientali. Le scelte di modellazione, i benchmark e le query sono descritti in RELAZIONE.md.

## Organizzazione dei file

```
homework1/Gruppo B/
├── README.md
├── RELAZIONE.md
├── sample/
│   ├── geokrety.jsonl
│   ├── gk_moves.jsonl
│   ├── gk_users.jsonl
│   └── osm_links.jsonl
├── schema/
│   ├── validators.js
│   ├── test_invalid_inserts.js
│   └── test_invalid_inserts_output.txt
├── crud/
│   ├── 01_setup_test.js
│   ├── 02_seed_test.js
│   ├── 03_create_move.js
│   ├── 04_read_moves.js
│   ├── 05_update_counters.js
│   ├── 06_upsert_user.js
│   ├── 07_update_flags.js
│   └── 08_delete_move.js
├── indexes/
│   ├── 01_explain_before.js
│   ├── 02_create_indexes.js
│   └── 03_explain_unique.js
├── explain/
│   ├── stats.json
│   ├── test_params.json
│   └── ... (piani explain prima e dopo gli indici)
├── queries/
│   ├── 01_queries.js
│   ├── 02_aggregations.js
│   ├── output_queries.json
│   ├── output_aggregations.json
│   └── screenshots/
├── extra/
│   └── schema.png
└── import/
    ├── Raccolta-Preparazione/
    │   ├── 00_scarica_dump_geokrety.py
    │   ├── 01_filtro_geokrety_condivisi.py
    │   ├── 02_profilazione_xml.py
    │   ├── 03_estrazione_api_storico.py
    │   ├── 04_analizza_dataset.py
    │   ├── 05_estrai_osm_waypoint.py
    │   └── 06_pseudonimizza.py
    └── Profilazione-Pulizia-Integrazione/
        ├── 00_DataProfiling(AllDataset).ipynb
        ├── 01_DataCleaningAndTransformation.ipynb
        ├── 02_DataOrganization.ipynb
        ├── 03_Privacy_e_Data_Integration.ipynb
        ├── 04_MongoDB_ready.py
        └── osm_tags.json
```

La cartella sample/ contiene un campione casuale di **1.000 documenti per collezione**, esportati in JSON Lines (Extended JSON). Gli output e gli explain salvati nel repository si riferiscono invece alle esecuzioni sul **dataset completo**. I dataset integrali e i dump grezzi, molto voluminosi, non vengono inclusi nel repository.

## Requisiti

- MongoDB Server in esecuzione, con connessione locale mongodb://127.0.0.1:27017 negli esempi.  
- mongosh per eseguire gli script JavaScript.  
- mongoimport (MongoDB Database Tools) per importare i file .jsonl.  
- Python e le librerie richieste dai singoli script soltanto per le eventuali fasi di raccolta e preprocessing.

I comandi seguenti vanno eseguiti da terminale **nella cartella `homework1/Gruppo B/`** (il nome contiene uno spazio, quindi va tra virgolette: `cd "homework1/Gruppo B"`), salvo dove indicato diversamente. Se MongoDB è in esecuzione su un altro host o una porta diversa, modificare l'URI di connessione.

## Riprodurre il database di esempio

Per non modificare il database originale geocaching\_test, gli esempi importano il campione in un database distinto, chiamato **geocaching\_sample**.

### 1\. Importare i quattro campioni

```
mongoimport --uri "mongodb://127.0.0.1:27017" --db geocaching_sample --collection geokrety --file sample/geokrety.jsonl
mongoimport --uri "mongodb://127.0.0.1:27017" --db geocaching_sample --collection gk_moves --file sample/gk_moves.jsonl
mongoimport --uri "mongodb://127.0.0.1:27017" --db geocaching_sample --collection gk_users --file sample/gk_users.jsonl
mongoimport --uri "mongodb://127.0.0.1:27017" --db geocaching_sample --collection osm_links --file sample/osm_links.jsonl
```

Questi comandi sono destinati a un database di esempio **inizialmente vuoto**. Non utilizzare \--drop su un database che contiene dati da conservare e non ripetere l'import sugli stessi documenti, per evitare duplicati o errori relativi a \_id già presenti.

### 2\. Verificare l'importazione

```
mongosh "mongodb://127.0.0.1:27017/geocaching_sample" --eval '
for (const nome of ["geokrety", "gk_moves", "gk_users", "osm_links"]) {
  print(nome + ": " + db.getCollection(nome).countDocuments({}));
}'
```

Il risultato atteso, su un database vuoto prima dell'importazione, è **1.000 documenti in ciascuna collezione**.

### 3\. Applicare e verificare i validatori

```
mongosh "mongodb://127.0.0.1:27017/geocaching_sample" --file schema/validators.js
mongosh "mongodb://127.0.0.1:27017/geocaching_sample" --file schema/test_invalid_inserts.js
```

Il primo script applica i validatori \$jsonSchema alle collezioni già importate; il secondo tenta un inserimento volutamente non valido (gk\_id di tipo stringa) e deve riportare **TEST SUPERATO: inserimento rifiutato**. I dettagli di un'esecuzione precedente sono in schema/test\_invalid\_inserts\_output.txt.

### 4\. Creare gli indici definitivi sul campione (facoltativo)

Per il solo database di esempio è possibile creare i sei indici del progetto senza rilanciare i benchmark né sovrascrivere gli explain conservati nel repository:

```
mongosh "mongodb://127.0.0.1:27017/geocaching_sample" --eval '
db.gk_moves.createIndex({ gk_id: 1, date: 1 }, { name: "idx_gk_moves_gk_id_date" });
db.gk_moves.createIndex({ user_id: 1, date: -1 }, { name: "idx_gk_moves_user_id_date", sparse: true });
db.gk_moves.createIndex({ location: "2dsphere" }, { name: "idx_gk_moves_location_2dsphere" });
db.osm_links.createIndex({ country: 1, category: 1, distance_m: 1 }, { name: "idx_osm_links_country_cat_dist" });
db.geokrety.createIndex({ gk_code: 1 }, { name: "idx_geokrety_gk_code_unique", unique: true });
db.gk_users.createIndex({ user_id: 1 }, { name: "idx_gk_users_user_id_unique", unique: true });
'
```

### 5\. Eseguire query e aggregation senza sovrascrivere gli output originali

Gli script queries/01\_queries.js e queries/02\_aggregations.js salvano i risultati in percorsi relativi alla **directory corrente**. Per preservare i file originali, eseguirli da una sottocartella dedicata:

```
mkdir -p prova_sample
cd prova_sample

mongosh "mongodb://127.0.0.1:27017/geocaching_sample" --file ../queries/01_queries.js
mongosh "mongodb://127.0.0.1:27017/geocaching_sample" --file ../queries/02_aggregations.js

cd ..
```

Gli output di prova saranno scritti in prova\_sample/queries/. Poiché le quattro collezioni sono state campionate **indipendentemente**, non è garantito che i riferimenti tra documenti si trovino tutti nel campione. Inoltre alcune query usano identificativi specifici presenti nel dataset completo: **sul campione possono quindi restituire zero risultati**. Questo non invalida gli output originali riportati nella relazione.

## Esecuzione delle operazioni CRUD

Gli script crud/ lavorano su un database separato, **geocaching\_crud\_test**, per non modificare i dati del progetto. crud/01\_setup\_test.js copia i validatori dal database sorgente geocaching\_test e crea le collezioni di prova.

Se si utilizza soltanto il campione geocaching\_sample, prima di avviare il test occorre modificare **una sola riga** in crud/01\_setup\_test.js:

```
const principale = db.getSiblingDB("geocaching_sample");
```

Dopo aver applicato i validatori al campione, si possono eseguire gli script nell'ordine seguente:

```
mongosh "mongodb://127.0.0.1:27017/geocaching_sample" --file crud/01_setup_test.js
mongosh "mongodb://127.0.0.1:27017/geocaching_sample" --file crud/02_seed_test.js
mongosh "mongodb://127.0.0.1:27017/geocaching_sample" --file crud/03_create_move.js
mongosh "mongodb://127.0.0.1:27017/geocaching_sample" --file crud/04_read_moves.js
mongosh "mongodb://127.0.0.1:27017/geocaching_sample" --file crud/05_update_counters.js
mongosh "mongodb://127.0.0.1:27017/geocaching_sample" --file crud/06_upsert_user.js
mongosh "mongodb://127.0.0.1:27017/geocaching_sample" --file crud/07_update_flags.js
mongosh "mongodb://127.0.0.1:27017/geocaching_sample" --file crud/08_delete_move.js
```

I test dimostrano inserimento, lettura, aggiornamento di contatori, *upsert*, modifica di un array e di coordinate annidate, e cancellazione con riallineamento dei contatori. La sequenza va eseguita su un database di prova non già utilizzato per precedenti esecuzioni CRUD.

## Indici e prove sperimentali sul dataset completo

Gli script indexes/ sono stati utilizzati per confrontare i piani di esecuzione prima e dopo la creazione degli indici:

- 01\_explain\_before.js: selezione dei parametri di prova e acquisizione dei piani precedenti agli indici.  
- 02\_create\_indexes.js: test e rimozione dell'indice scartato, creazione dei sei indici definitivi e raccolta dei nuovi explain e delle statistiche.  
- 03\_explain\_unique.js: confronto prima/dopo sugli indici unici di geokrety e gk\_users.

**Non eseguire questi tre script indiscriminatamente sul database completo o sui campioni.** Creano o rimuovono indici e salvano file dentro explain/, sovrascrivendo potenzialmente le evidenze della consegna. Inoltre 03\_explain\_unique.js usa identificativi specifici del dataset completo, che potrebbero essere assenti nel campione.

I file explain/\*.json, explain/stats.json e le immagini di supporto contengono le misurazioni già raccolte sul dataset integrale. I tempi e i piani possono variare in funzione di dati, indici, hardware e condizioni di esecuzione.

## Provenienza e preparazione dei dati

I dati di partenza provengono dai dump XML pubblici di GeoKrety e dagli estratti geografici OpenStreetMap relativi a Polonia, Germania e Francia. La preparazione comprende raccolta e profilazione, recupero degli storici tramite API, integrazione geografica e pseudonimizzazione degli utenti.

Gli script della cartella import/Raccolta-Preparazione/ documentano il download degli XML, la selezione dei GeoKrety condivisi con il Gruppo A, l'analisi dei dati, il recupero dei percorsi, l'arricchimento OpenStreetMap e la pseudonimizzazione.

La cartella import/Profilazione-Pulizia-Integrazione/ contiene quattro notebook per profilazione, pulizia e integrazione e lo script finale 04\_MongoDB\_ready.py, che corrisponde al consolidamento indicato nella documentazione originaria come pulisci\_geokrety.py. Partendo dai file intermedi pseudonimizzati e dai dati geocache del Gruppo A, lo script produce geokrety.jsonl, gk\_moves.jsonl, gk\_users.jsonl e osm\_links.jsonl, oltre a un report di qualità.

Le trasformazioni comprendono la normalizzazione di campi e date, l'unificazione degli eventi e dei punti di traiettoria, la distinzione dell'origine delle coordinate (location\_origin), l'abbinamento alle geocache tramite codice o prossimità e le segnalazioni di anomalie tramite quality\_flags. Per gli elementi OSM viene utilizzato il file osm\_tags.json, che elenca 35 tag ammessi. I dataset grezzi e completi non sono inclusi nel repository, né devono essere pubblicate chiavi HMAC o altre credenziali.

## Nota sulla riproducibilità

Gli esempi con geocaching\_sample servono per verificare struttura, validazione e funzionamento generale delle interrogazioni. I benchmark della relazione, i risultati con identificativi specifici e le statistiche globali sono riferiti al database completo: non sono confrontabili direttamente con quelli ottenuti su 1.000 documenti per collezione.