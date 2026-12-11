# Homework 2 – Indiana Json (Gruppi A e B)

Come rifare da zero, in ordine, tutto il lavoro dell'homework 2: database MongoDB comune, grafo Neo4j, vincoli e indici, misure con `explain()` e `PROFILE`.

## Requisiti

| Strumento | Uso |
|---|---|
| MongoDB 9.0.4, mongosh, MongoDB Database Tools | database comune, `mongoimport`, query MongoDB |
| Neo4j Desktop 2.3.2 con un'istanza Neo4j 2026.10.2 Enterprise | grafo, `neo4j-admin`, `PROFILE` |
| Python 3.10 o successivo con `pymongo`, `numpy`, `neo4j` | conversione, import, misure |

Tutte le misure sono state fatte sullo stesso computer (Windows, 8 GB di RAM), mai con MongoDB e Neo4j al lavoro nello stesso momento. Memoria dell'istanza Neo4j (impostazioni dell'istanza in Neo4j Desktop): `server.memory.heap.initial_size=2g`, `server.memory.heap.max_size=2g`, `server.memory.pagecache.size=2g`.

## Dati di partenza

I dati sono quelli dei due homework 1: cache, log e utenti di OpenCaching raccolti dal Gruppo A con l'API OKAPI, GeoKrety, movimenti, utenti e collegamenti OpenStreetMap raccolti dal Gruppo B (la raccolta è descritta in `homework1/Gruppo A` e `homework1/Gruppo B`). Gli utenti compaiono solo come pseudonimi. Ogni gruppo li ha esportati dal proprio database dell'homework 1 con `mongoexport` (array JSON, Extended JSON *relaxed*): gli export portano le date già convertite in ISODate e non portano gli indici.

Nel repository non ci sono: i file sono in tutto 4,3 GB, e i dati del nodo tedesco di OpenCaching (licenza CC BY-NC-ND) servono solo alla valutazione e non vanno pubblicati.

```
FULL DATA/
├── group_A/  opencaching.caches.json, opencaching.logs.json, opencaching.users.json
└── group_B/  geokrety.json, gk_moves.json, gk_users.json, osm_links.json
```

Da qui in avanti `DATI` è il percorso di `FULL DATA` e `CSV` è una cartella per i file CSV del grafo (circa 1,5 GB).

## 1. Verifica degli export

```
cd homework2/neo4j/import
python verifica_export.py --dati "DATI" --uscita verifica_export.json
```

Conta i documenti e li confronta con l'homework 1, controlla il tipo di ogni campo (date comprese), l'unicità delle chiavi e le chiavi di unione che non trovano il documento collegato, e misura i gradi dei futuri nodi. Risultato: `neo4j/import/verifica_export.json`.

## 2. Database MongoDB comune

```
cd homework2/mongodb
python crea_db_comune.py --dati "DATI"
```

Importa i 7 export nel database `geocaching_hw2`, controlla conteggi e tipi delle date e ricrea gli indici dell'homework 1 dei due gruppi (`indici_homework1.json`), segnalando un indice già presente con opzioni diverse. Risultato: `mongodb/report_db_comune.json`; se un controllo non torna lo script esce con un errore.

L'import legge gli export a blocchi in Python e converte l'Extended JSON con `bson.json_util`: sui file di prova i documenti risultano identici, byte per byte in BSON, a quelli di `mongoimport --jsonArray`, che resta disponibile con `--con-mongoimport` (la documentazione di `mongoimport` limita `--jsonArray` a 16 MB). Lo script non sovrascrive collezioni esistenti: per importare di nuovo serve `--sostituisci`, che le elimina, da usare solo su un database dedicato. Se il database esiste già, `--senza-import` fa solo i controlli e crea gli indici.

## 3. Grafo Neo4j

Conversione degli export in CSV per `neo4j-admin database import`:

```
cd homework2/neo4j/import
python converti_csv.py --dati "DATI" --uscita "CSV"
```

Scrive un CSV per ogni label e tipo di relazione, `report_conversione.json` (righe scritte e scartate, controlli sulla catena dei movimenti) e `comando_import.txt`. Se la catena dei movimenti non torna (`seq` non da 1 a n, date che tornano indietro lungo `NEXT`, numero di `NEXT` diverso dall'atteso) il comando di import non viene scritto e lo script esce con codice 2. Gli export si leggono con `leggi_export.py`, che non dipende dall'impaginazione dei file: sugli export completi dà gli stessi 10.120.568 documenti, identici, della versione precedente che richiedeva `--pretty`.

Import, con l'istanza ferma: in Neo4j Desktop si apre il terminale dell'istanza e si esegue la riga di `comando_import.txt`. Su un computer con 8 GB di RAM l'heap predefinito di `neo4j-admin` (1 GB) non basta per la fase delle relazioni (`OutOfMemoryError: Java heap space`): prima si ferma MongoDB, poi si assegna più heap e si aggiunge `--threads=4` in fondo al comando:

```
$env:HEAP_SIZE = "3g"          # PowerShell; su macOS e Linux: export HEAP_SIZE=3g
```

```
bin\neo4j-admin database import full neo4j --overwrite-destination=true "--nodes=Cache=CSV/caches.csv" ... "--relationships=GK_HOP=CSV/gk_hop.csv"
```

Si aspetta che `neo4j-admin` scriva `IMPORT DONE` con i conteggi (3.693.562 nodi e 16.211.335 relazioni) e solo dopo si riavvia l'istanza: se l'istanza parte mentre l'import è in corso, o se si chiude il terminale, il database resta senza relazioni e senza log delle transazioni e non si avvia. `--overwrite-destination=true` sostituisce il database `neo4j` dell'istanza: per questo si usa un'istanza dedicata al progetto. L'import non crea né vincoli né indici: restano solo i due indici LOOKUP di Neo4j.

Su macOS o Linux il comando inizia con `bin/neo4j-admin`. Per riscriverlo con il percorso dei CSV su un altro computer, senza rifare la conversione:

```
python converti_csv.py --dati "DATI" --uscita "CSV" --solo-comando --cartella-comando "/percorso/dei/CSV"
```

## 4. Parametri delle query

```
cd homework2/neo4j/queries
python scegli_parametri.py --csv "CSV"
```

Scrive `parametri.json`. Le operazioni degli homework 1 riusano i parametri di allora; per G1–G4 si sceglie un caso tipico e uno pesante.

## 5. PROFILE prima e dopo vincoli e indici

```
cd homework2/neo4j/profile
python misura_profile.py --fase prima --password <password>
python misura_profile.py --fase dopo --password <password>
```

Prima della fase `prima` il database deve avere solo i due indici LOOKUP: dopo un import nuovo è già così, altrimenti si aggiunge `--pulisci`, che elimina vincoli e indici di prove precedenti. La fase `dopo` esegue `neo4j/schema/schema.cypher`. Per ogni query vengono salvati `<ID>_before.txt` e `<ID>_after.txt`, tutte le righe restituite in `profile/risultati/<ID>_<fase>.json`, i riepiloghi `riepilogo_prima.json` e `riepilogo_dopo.json` e il confronto `confronto.json`. Le query `chiave_*.cypher` (ricerca per `gk_code`, `log_id`, `move_id`, `osm_ref`) misurano gli indici creati dai vincoli di unicità.

Le regole di `$jsonSchema` che Neo4j non sa imporre si controllano con `neo4j/schema/verifica_vincoli.cypher`; lo stesso script prova le query di scrittura `A-OP3.cypher` e `B-OP4.cypher` in una transazione annullata:

```
cd homework2/neo4j/schema
python esegui_verifiche.py --password <password>
```

Lo script calcola anche l'impronta della relazione `GK_HOP` (numero di archi, somme dei contatori, SHA-256 delle righe ordinate), che si confronta con quella della collezione `gk_hops` di MongoDB. Risultato: `neo4j/schema/verifica_vincoli_output.json`. Il diagramma del modello è `neo4j/schema/modello_grafo.svg`, generato da `modello_grafo.dot` con `dot -Tsvg modello_grafo.dot -o modello_grafo.svg`.

## 6. Query MongoDB

```
cd homework2/mongodb
mongosh "mongodb://localhost:27017/geocaching_hw2" misura_query.js
```

Esegue le versioni MongoDB delle stesse operazioni con gli stessi parametri: per ognuna salva l'`explain("executionStats")` di ogni query che la compone in `mongodb/explain/` e misura il tempo (mediana di 3 esecuzioni). Costruisce prima la collezione `gk_hops`, che serve a G3, e ne calcola l'impronta. Tutte le righe restituite vanno in `mongodb/risultati/<ID>.json`. Alla fine misura di nuovo B-OP3 (AGG2) e G4 con due indici temporanei su `geokrety.gk_id` e `geokrety.owner_id`, che il modello dell'homework 1 non ha, e li elimina (sezione `indici_extra` dell'output). Risultato: `mongodb/misura_query_output.json`. Con la variabile d'ambiente `SOLO` (per esempio `SOLO=G3_cammino`) rimisura solo le operazioni indicate. Ogni esecuzione è copiata anche in `mongodb/storico/`; le mediane delle esecuzioni precedenti, i cui file erano stati sovrascritti, sono in `mongodb/esecuzioni_precedenti.json`.

`python riassumi_explain.py` riassume tutti gli explain salvati in `mongodb/explain/riepilogo_explain.json`: stage, indici usati, chiavi e documenti esaminati, compresi quelli dei `$lookup`.

## 7. Confronto dei risultati

```
cd homework2/neo4j/profile
python confronta_risultati.py
```

Porta le righe salvate da Neo4j (fase `dopo`) e da MongoDB alla stessa forma (stessi nomi di campo, date in millisecondi UTC, punti come coppie di coordinate) e le confronta operazione per operazione: risultati identici, stesse righe in ordine diverso, oppure dove sta la prima differenza. Per G3 confronta la lunghezza del cammino minimo, perché con più cammini minimi le due basi di dati possono restituirne due diversi. Confronta anche le impronte di `GK_HOP` e `gk_hops`. Risultato: `neo4j/profile/confronto_risultati.json`.

## Struttura

```
homework2/
├── RELAZIONE_HW2.md
├── README.md, .gitignore
├── slides.pptx
├── mongodb/      crea_db_comune.py, indici_homework1.json, G1–G4.js, misura_query.js, riassumi_explain.py, explain/, risultati/ e output
└── neo4j/
    ├── import/   leggi_export.py, verifica_export.py, converti_csv.py e report
    ├── schema/   schema.cypher, verifica_vincoli.cypher, esegui_verifiche.py, modello_grafo.dot/.svg
    ├── queries/  una query Cypher per operazione, parametri.json, scegli_parametri.py
    └── profile/  misura_profile.py, output di PROFILE prima e dopo, risultati/, confronta_risultati.py e confronto_risultati.json
```
