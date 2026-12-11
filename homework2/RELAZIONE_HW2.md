# Relazione HW2 – Indiana Json

Componenti: Giovanni Caldarelli IE22700224, Michele Falcone IE22700148, Vincenzo Antonio Nunziato IE22700268, Claudia Montefusco IE22700188

## 1. Workload esteso


| ID    | Operazione                                                                                                                            | Tipo (R/W) | Frequenza stimata | Campi di filtro/ordinamento                                      | Motivazione della stima (1 riga)                                             |
| ----- | ------------------------------------------------------------------------------------------------------------------------------------- | ---------- | ----------------- | ---------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| A-OP1 | Cache disponibili entro un raggio da un punto, le 20 più vicine                                                                       | R          | Alta              | `status`, `location`; distanza                                   | Con questa ricerca inizia ogni uscita e si ripete a ogni spostamento.        |
| A-OP2 | Scheda di una cache con gli ultimi 20 log                                                                                             | R          | Alta              | `code`; log per `date` e `log_id` decrescenti                    | Segue quasi ogni A-OP1.                                                      |
| A-OP4 | Profilo di un utente e storico paginato                                                                                               | R          | Media             | `user_id`; log per `date` decrescente                            | Lo apre chi gioca abitualmente, non a ogni ricerca.                          |
| B-OP1 | Timeline di un GeoKret in un intervallo di date, paginata                                                                             | R          | Alta              | `gk_id`, `date`, `type`; `date` crescente                        | È la funzione centrale per chi segue i propri oggetti.                       |
| B-OP2 | Passaggi di GeoKrety entro un raggio da un punto, i 5 più recenti                                                                     | R          | Media             | `location`, `elevation_m`, `location_origin`; `date` decrescente | Esplorare un'area è meno frequente che consultare uno storico.               |
| B-OP3 | Ultimi movimenti di un utente con i dati dei GeoKrety (pipeline AGG2)                                                                 | R          | Media             | `user_id`; `date` decrescente                                    | Gli utenti controllano la propria attività periodicamente.                   |
| G1    | Chi ha trovato questa cache ha trovato anche: 10 cache disponibili trovate dagli stessi utenti (solo Found it)                        | R          | Media             | `code`; `LOGGED.type`; `Cache.status`; conteggio decrescente     | Suggerimento accanto alla scheda (A-OP2): si può ricalcolare periodicamente. |
| G2    | Viaggio di un GeoKret: le cache toccate, in ordine                                                                                    | R          | Media             | `gk_id`; catena `NEXT` per `seq`                                 | È la mappa nella pagina del GeoKret, aperta meno di B-OP1.                   |
| G3    | Cache raggiungibili in al massimo 3 passaggi di GeoKrety e cammino più breve tra due cache                                            | R          | Bassa             | `code`; `GK_HOP`                                                 | Domanda esplorativa di chi vuole far arrivare un GeoKret in una zona.        |
| G4    | Possibili testimoni: utenti OpenCaching che hanno trovato una cache durante la permanenza stimata di un GeoKret di un utente GeoKrety | R          | Bassa             | `GkUser.user_id`; drop, fine permanenza, `LOGGED.date`           | Curiosità del proprietario sui propri GeoKrety: rara.                        |


Dall'homework 1 teniamo tre operazioni per gruppo, le letture principali. Le scritture A-OP3 e B-OP4 sono tradotte in Cypher e provate (sezione 4), ma non misurate. B-OP2 prende i 5 passaggi più recenti, non 5 qualsiasi come la Q2 originale: solo così il risultato è unico e si può confrontare tra i due sistemi. Di B-OP3 si confronta solo la pipeline AGG2, senza la lista dei GeoKrety detenuti. G4 è una stima: il 64,3% dei 48.419 drop in cache è collegato alla cache per vicinanza, non per codice, e la permanenza finisce al primo grab, archive o movimento fuori dalla cache (nel 43,2% dei casi resta aperta). I testimoni sono possibili, non certi.

## 2. Modellazione a grafo (max 120 parole per elemento)

Diagramma: `neo4j/schema/modello_grafo.svg` (sorgente `modello_grafo.dot`)

Elemento del dominio 1 (Utente OpenCaching – Cache: il log):

Scelta (nodo / relazione / proprietà / label): relazione `(:OcUser)-[:LOGGED]->(:Cache)` con `log_id`, `type`, `date`, `recommended`; va da chi scrive alla cache.

Alternativa scartata: nodo `:Log` tra utente e cache. Il log lega solo due entità: un nodo aggiungerebbe 6,4 milioni di nodi e un salto a ogni attraversamento.

Operazioni che motivano la scelta: A-OP2, A-OP4, A2, G1, G4.

Rischio al crescere dei dati (supernodi): l'utente più attivo ha 41.589 log e la cache più trovata 1.108 Found it. A-OP4 scorre tutte le 41.589 relazioni per restituirne 20; G1 sulla cache più trovata attraversa 2,16 milioni di relazioni dei suoi utenti.

---

Elemento del dominio 2 (Utente OpenCaching – Cache: il proprietario):

Scelta (nodo / relazione / proprietà / label): relazione `(:OcUser)-[:OWNS]->(:Cache)`, senza proprietà (`OWNS` è condivisa con `(:GkUser)-[:OWNS]->(:GeoKret)`: lo schema automatico di Neo4j mostra il prodotto cartesiano, `modello_grafo.svg` solo i due archi reali).

Alternativa scartata: proprietà `owner_id` sulla cache, come in MongoDB: richiederebbe un confronto tra valori e un indice in più.

Operazioni che motivano la scelta: nessuna lettura misurata la attraversa. Serve al controllo "un solo proprietario per cache" (sezione 4) e alle query dal proprietario, come `OWNS` sui GeoKrety in G4.

Rischio al crescere dei dati (supernodi): un utente possiede 5.757 cache. Pesa solo partendo dall'utente; le query partono dalla cache, che ha un solo proprietario.

---

Elemento del dominio 3 (GeoKret – Movimento):

Scelta (nodo / relazione / proprietà / label): nodo `:Move` con `(:Move)-[:OF]->(:GeoKret)`, `(:GkUser)-[:MADE]->(:Move)` e la catena `(:Move)-[:NEXT]->(:Move)` in ordine di `seq`.

Alternativa scartata: una relazione GeoKret–cache per movimento. Un movimento lega fino a quattro entità (GeoKret, utente, cache, movimento precedente), e 2.554.542 dei 3.190.978 movimenti sono punti del percorso senza utente né tipo.

Operazioni che motivano la scelta: B-OP1, B-OP3, G2, G4.

Rischio al crescere dei dati (supernodi): un GeoKret ha 3.754 movimenti e un utente 18.744. La catena `NEXT` resta lineare: G2 sul GeoKret più lungo costa 34.667 db hits.

---

Elemento del dominio 4 (Movimento – Cache e rete tra cache):

Scelta (nodo / relazione / proprietà / label): `(:Move)-[:AT {link, distance_m}]->(:Cache)`; `link` dice se il legame è per codice o per vicinanza. La relazione ricavata `(:Cache)-[:GK_HOP {geokrety, passaggi, primo, ultimo}]->(:Cache)` unisce tappe consecutive in cache diverse dello stesso GeoKret: 260.071 coppie da 2.236.164 passaggi.

Alternativa scartata: G3 sulla catena `AT`–`NEXT*`–`AT`, con un numero variabile di punti senza cache in mezzo.

Operazioni che motivano la scelta: G2, G3, G4.

Rischio al crescere dei dati (supernodi): una cache riceve 1.756 movimenti per prossimità e una ha 393 `GK_HOP` uscenti: da lì un cammino variabile esplode. `GK_HOP` è ricavata: B-OP4 non la aggiorna, va ricalcolata come `gk_hops`.

---

Elemento del dominio 5 (GeoKret – Utente GeoKrety e cache attuale):

Scelta (nodo / relazione / proprietà / label): `(:GkUser)-[:OWNS]->(:GeoKret)`, `(:GkUser)-[:HOLDS]->(:GeoKret)` e `(:GeoKret)-[:IN_CACHE]->(:Cache)`, dall'array `geokrety` delle cache.

Alternativa scartata: proprietà `owner_id` e `holder_id` e lista dei GeoKrety nella cache, come in MongoDB.

Operazioni che motivano la scelta: G4 (parte dal proprietario) e B-OP3, che nell'homework 1 legge anche i GeoKrety detenuti. `IN_CACHE` conserva l'array `geokrety` delle cache; nessuna operazione del workload la usa.

Rischio al crescere dei dati (supernodi): un proprietario ha 12.051 GeoKrety e una cache ne contiene 377. G4 sul proprietario con più drop in cache (2.724) costa 1,5 milioni di db hits.

---

Elemento del dominio 6 (Cache – Paese, stato, tipo, attributi):

Scelta (nodo / relazione / proprietà / label): proprietà della cache (`country`, `status`, `type`, `attributes` come lista).

Alternativa scartata: nodi `:Country` e `:Attribute`.

Operazioni che motivano la scelta: A-OP1 (stato), A2 (paese).

Rischio al crescere dei dati (supernodi): con i nodi, la Polonia avrebbe 104.748 cache e l'attributo A70 80.686. A2 raggruppa per paese leggendo una proprietà della cache; nessuna operazione parte da un paese per arrivare ad altro.

---

Elemento del dominio 7 (Cache – Elemento OpenStreetMap):

Scelta (nodo / relazione / proprietà / label): nodo `:OsmFeature` per `osm_ref` e `(:Cache)-[:NEAR {category, distance_m, location, link, cache_distance_m, waypoint}]->(:OsmFeature)`: `distance_m` va dall'elemento al waypoint, `cache_distance_m` dal waypoint alla cache. Posizione e categoria cambiano da un collegamento all'altro dello stesso elemento: stanno sulla relazione.

Alternativa scartata: nodo `:Waypoint` anche per i 16.786 collegamenti senza cache: la stessa stringa di waypoint ha fino a 8 posizioni, distanti fino a 532 km.

Operazioni che motivano la scelta: nessuna del workload ridotto (era B-OP6 dell'homework 1); resta perché è dominio del Gruppo B. La ricerca per `osm_ref` è in sezione 4.

Rischio al crescere dei dati (supernodi): basso: al massimo 166 collegamenti per elemento.

---

Elemento del dominio 8 (Utenti OpenCaching e utenti GeoKrety):

Scelta (nodo / relazione / proprietà / label): due label distinte, `:OcUser` e `:GkUser`.

Alternativa scartata: una sola label `:User`. Gli pseudonimi dei due gruppi derivano da identificativi diversi: la stessa persona non è riconoscibile, e una label comune suggerirebbe legami che i dati non provano.

Operazioni che motivano la scelta: G4, che collega i due insiemi solo attraverso la cache.

Rischio al crescere dei dati (supernodi): nessuno in più.

---

Corrispondenza tra i modelli:


| Elemento MongoDB                                             | Elemento Neo4j                                | Cosa cambia                                                                                                  |
| ------------------------------------------------------------ | --------------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| `caches` (documento)                                         | nodo `:Cache`                                 | Campi semplici e liste diventano proprietà (tranne `url` e `short_description`); `location` diventa `point`. |
| date (`$date` di Extended JSON)                              | proprietà `datetime` in UTC                   | Stesso istante al millisecondo, comprese le 26 date prima del 1970.                                          |
| `location` (GeoJSON `Point`)                                 | proprietà `point` WGS-84                      | Stesso ordine: longitudine, latitudine.                                                                      |
| sotto-documenti (`osm_links.tags`)                           | stringa JSON in `:OsmFeature.tags`            | Una proprietà non può contenere una mappa: i tag si leggono, non si interrogano.                             |
| `caches.recent_logs` (sottoinsieme incorporato)              | nessuno: relazioni `LOGGED` ordinate per data | Niente copia da mantenere; la scheda costa 17,5 ms invece di 4.                                              |
| `caches.owner_id` (riferimento)                              | relazione `OWNS` da `:OcUser`                 | Il riferimento non può puntare a un utente inesistente.                                                      |
| `caches.geokrety` (array di riferimenti incorporati)         | relazioni `IN_CACHE` da `:GeoKret`            | Spostare un GeoKret cambia una relazione, non due array.                                                     |
| `caches.alt_waypoints`, `protection_areas` (sotto-documenti) | non importati                                 | Nessuna operazione li usa.                                                                                   |
| `logs` (documento con due riferimenti)                       | relazione `LOGGED`                            | Da documento a relazione con proprietà; `node` e `quality_flags` non importati.                              |
| `users`                                                      | nodo `:OcUser`                                | I contatori restano proprietà.                                                                               |
| `geokrety`                                                   | nodo `:GeoKret`                               | `owner_id` e `holder_id` diventano `OWNS` e `HOLDS`.                                                         |
| `gk_moves` (documento con tre riferimenti)                   | nodo `:Move` con `OF`, `MADE`, `AT`           | `seq` diventa la catena `NEXT`.                                                                              |
| `gk_users`                                                   | nodo `:GkUser`                                | —                                                                                                            |
| `osm_links`                                                  | nodo `:OsmFeature` e relazione `NEAR`         | Solo i collegamenti con una cache.                                                                           |
| collezione `gk_hops` (costruita per G3)                      | relazione `GK_HOP`                            | In entrambi i modelli va ricavata dai movimenti.                                                             |
| `_id` ObjectId del Gruppo B                                  | non importato                                 | La chiave è `gk_id`, `user_id`, `osm_ref` o `gk_id`-`seq`.                                                   |


## 3. Import (max 100 parole)


| Nodo/relazione                                        | Numero di nodi/relazioni |
| ----------------------------------------------------- | ------------------------ |
| `:Cache`                                              | 199.096                  |
| `:OcUser`                                             | 143.130                  |
| `:GeoKret`                                            | 111.106                  |
| `:GkUser`                                             | 28.385                   |
| `:Move`                                               | 3.190.978                |
| `:OsmFeature`                                         | 20.867                   |
| **Nodi**                                              | **3.693.562**            |
| `LOGGED`                                              | 6.403.814                |
| `OWNS` (199.096 utente–cache, 110.349 utente–GeoKret) | 309.445                  |
| `HOLDS`                                               | 32.158                   |
| `IN_CACHE`                                            | 20.663                   |
| `OF`                                                  | 3.190.978                |
| `NEXT`                                                | 3.094.909                |
| `MADE`                                                | 517.396                  |
| `AT`                                                  | 2.355.267                |
| `GK_HOP`                                              | 260.071                  |
| `NEAR`                                                | 26.634                   |
| **Relazioni**                                         | **16.211.335**           |


Eventuali trasformazioni e dati persi o duplicati: export con `mongoexport` (date ISODate, nessun indice), CSV scritti da `neo4j/import/converti_csv.py`, caricamento con `neo4j-admin database import` in 2 min 18 s. Date diventate `datetime`, GeoJSON `point`, array liste. `NEXT` e `GK_HOP` sono ricavate. Persi: `recent_logs`, `alt_waypoints`, `protection_areas`, `url`, `short_description`, gli ObjectId del Gruppo B, 16.786 collegamenti OSM senza cache, l'`OWNS` di 757 GeoKrety senza proprietario e un GeoKret elencato in una cache ma assente da `geokrety`. Accorpate 639 `NEAR` doppie (stessa cache, elemento e categoria).

## 4. Vincoli e indici

Vincoli definiti: 8 di unicità (`Cache.code`, `OcUser.user_id`, `GkUser.user_id`, `GeoKret.gk_id` e `gk_code`, `OsmFeature.osm_ref`, `Move.move_id`, `LOGGED.log_id`) e 15 di esistenza e tipo (Enterprise, es. `LOGGED.date IS :: ZONED DATETIME`) in `schema.cypher`.

Cosa garantiva $jsonSchema e ora non è più garantito, e come lo si compensa: valori ammessi (`status`), intervalli (`difficulty` 1–5), regole tra campi (`founds` ≤ `logs_total`), estremi delle relazioni e catena `NEXT` sono verificati dalle 10 query di `verifica_vincoli.cypher` (0 violazioni in 9 controlli; 63 cache con `founds` disallineato come nell'HW1). `A-OP3` e `B-OP4`, provate con rollback, aggiornano contatori, `NEXT` e `IN_CACHE` nella stessa transazione.

Condizioni di misura, uguali in tutta la relazione: stesso computer (Windows, 8 GB di RAM), mai MongoDB e Neo4j attivi insieme, stessi parametri (`neo4j/queries/parametri.json`); per ogni query un'esecuzione a vuoto e la mediana di 3 esecuzioni senza `PROFILE` o `explain()`. Istanza Neo4j: heap 2 GB, page cache 2 GB.


| Indice                                                       | OP che lo usano                                          | Neo4j Operatore prima → dopo                               | db hits prima → dopo                                   | ms prima → dopo                         | File PROFILE                                  |
| ------------------------------------------------------------ | -------------------------------------------------------- | ---------------------------------------------------------- | ------------------------------------------------------ | --------------------------------------- | --------------------------------------------- |
| `cache_location` (POINT su `Cache.location`)                 | A-OP1                                                    | NodeByLabelScan → NodeIndexSeekByRange                     | 493.677 → 6.266                                        | 335,7 → 16,7                            | `profile/A-OP1_before.txt`, `_after.txt`      |
| `logged_type_date` (RANGE su relazione `LOGGED(type, date)`) | A2                                                       | NodeByLabelScan + Expand → DirectedRelationshipIndexSeek   | 18.932.943 → 1.496.626                                 | 3.351,2 → 10.588,0                      | `profile/A2_*.txt`                            |
| `move_location` (POINT su `Move.location`)                   | B-OP2                                                    | NodeByLabelScan → NodeIndexSeekByRange                     | 5.967.851 → 52.614                                     | 1.266,3 → 26,9                          | `profile/B-OP2_*.txt`                         |
| vincolo `cache_code`                                         | A-OP2                                                    | NodeByLabelScan → NodeUniqueIndexSeek                      | 403.999 → 5.721                                        | 159,7 → 17,5                            | `profile/A-OP2_*.txt`                         |
| vincolo `cache_code`                                         | G1 tipica / più trovata                                  | NodeByLabelScan → NodeUniqueIndexSeek                      | 8.199.565 → 1.962.697 / 8.226.752 → 11.048.065         | 1.385,3 → 365,4 / 1.555,9 → 2.398,3     | `profile/G1_tipica_*.txt`, `G1_pesante_*.txt` |
| vincolo `cache_code`                                         | G3 raggiungibili / cammino                               | NodeByLabelScan → NodeUniqueIndexSeek / MultiNodeIndexSeek | 398.772 → 581 / 796.457 → 71                           | 105,5 → 5,6 / 185,2 → 6,3               | `profile/G3_*.txt`                            |
| vincolo `ocuser_user_id`                                     | A-OP4                                                    | NodeByLabelScan → NodeUniqueIndexSeek                      | 494.426 → 209.327                                      | 462,3 → 95,2                            | `profile/A-OP4_*.txt`                         |
| vincolo `geokret_gk_id`                                      | B-OP1, G2 tipico / più lungo                             | NodeByLabelScan → NodeUniqueIndexSeek                      | 222.660 → 449; 223.410 → 1.199 / 256.866 → 34.667      | 42,1 → 8,9; 48,2 → 17,9 / 94,1 → 69,7   | `profile/B-OP1_*.txt`, `G2_*.txt`             |
| vincolo `gkuser_user_id`                                     | B-OP3 (AGG2), G4 tipico / più pesante                    | NodeByLabelScan → NodeUniqueIndexSeek                      | 60.670 → 3.901; 58.267 → 1.498 / 1.599.954 → 1.543.211 | 33,5 → 8,1; 35,3 → 18,3 / 323,9 → 319,0 | `profile/AGG2_*.txt`, `G4_*.txt`              |
| vincolo `geokret_gk_code`                                    | ricerca per `gk_code` (B-OP4)                            | NodeByLabelScan → NodeUniqueIndexSeek                      | 222.216 → 5                                            | 42,7 → 7,6                              | `profile/chiave_gk_code_*.txt`                |
| vincolo `logged_log_id`                                      | ricerca di un log per `log_id` (unicità in A-OP3)        | NodeByLabelScan → DirectedRelationshipUniqueIndexSeek      | 13.093.895 → 12                                        | 4.584,8 → 10,5                          | `profile/chiave_log_id_*.txt`                 |
| vincolo `move_move_id`                                       | ricerca di un movimento per `move_id` (unicità in B-OP4) | NodeByLabelScan → NodeUniqueIndexSeek                      | 12.349.707 → 10                                        | 837,4 → 8,9                             | `profile/chiave_move_id_*.txt`                |
| vincolo `osm_ref`                                            | elemento OSM e cache vicine                              | NodeByLabelScan → NodeUniqueIndexSeek                      | 41.744 → 11                                            | 19,7 → 8,0                              | `profile/chiave_osm_ref_*.txt`                |


In tutte le 19 misure le righe restituite prima e dopo sono identiche (`profile/risultati/`).

`logged_type_date`: i db hits calano di 12 volte, ma il tempo sale da 3,4 a 10,6 s (mediana di 3, cache calda). Senza indice il piano legge cache e relazioni nell'ordine in cui sono memorizzate; con l'indice parte dalle 299.360 relazioni del 2025 e per ognuna raggiunge la cache. Ipotesi non verificata: gli accessi sparsi costano più di quanto i db hits mostrino.

`cache_code` per G1: sulla cache tipica il piano parte dalla cache e scende da 1,4 a 0,37 s. Sulla cache più trovata peggiora (da 1,6 a 2,4 s): partendo dalla cache attraversa 2,16 milioni di log dei suoi 1.108 utenti, mentre prima il pianificatore univa due scansioni. L'indice trova il punto di partenza; il costo è nel grado degli utenti.

`ocuser_user_id` per A-OP4: trovato l'utente, Neo4j deve comunque leggere tutte le sue 41.589 relazioni per tenere le 20 più recenti (209.327 db hits): un indice sulle proprietà delle relazioni non serve a espandere da un nodo già trovato.

`move_location` per B-OP2: con l'ordinamento per data la query legge tutti i passaggi nel raggio prima di tenerne 5. Senza indice calcola la distanza per tutti i 3.190.978 movimenti; con l'indice legge solo quelli nel raggio.

Indici dei vincoli: una ricerca per chiave passa da una scansione a 5–12 db hits. Il caso estremo è `log_id`, che senza indice scorre tutti i 6,4 milioni di relazioni `LOGGED` (4,6 s). Gli stessi indici servono alle scritture: B-OP4 trova il GeoKret per `gk_code`, e A-OP3 e B-OP4 controllano a ogni inserimento l'unicità di `log_id` e `move_id`.

Evidenze sperimentali degli indici e del piano `PROFILE` su Neo4j (prima e dopo la creazione degli indici):

![Indici e vincoli attivi su Neo4j](neo4j/screenshots/05_indici_vincoli.png)

![Piano PROFILE di G3_cammino prima della creazione degli indici](neo4j/screenshots/04a_G3_cammino_profile_prima.png)

![Piano PROFILE di G3_cammino dopo la creazione degli indici](neo4j/screenshots/04_G3_cammino_profile.png)

Le due schermate di G3_cammino vengono da un'esecuzione a mano in Neo4j Browser, con i codici delle cache scritti nella query: i db hits (796.453 → 67) differiscono di poco da quelli della tabella, misurati da `misura_profile.py`.

Per confronto, lo stesso accesso di A-OP1 in MongoDB, con `explain()` in Compass sul database `geocaching_hw2`: l'indice `op1_status_location` porta a 276 chiavi e 221 documenti esaminati.

![Explain di A-OP1 in MongoDB Compass](mongodb/screenshots/01_A-OP1_explain.png)

## 5. Query in Cypher


| OP                                        | File MongoDB                          | File Cypher                                                  | Più semplice da scrivere e perché (1 riga)                                                                          |
| ----------------------------------------- | ------------------------------------- | ------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------- |
| A-OP1                                     | `mongodb/misura_query.js` (`F.op1`)   | `neo4j/queries/A-OP1.cypher`                                 | Pari: un filtro e una distanza; `$near` ordina da sé, in Cypher la distanza va calcolata e ordinata esplicitamente. |
| A-OP2                                     | `mongodb/misura_query.js` (`F.op2`)   | `neo4j/queries/A-OP2.cypher`                                 | MongoDB: un `findOne`, i 20 log sono già nel documento; Cypher ordina e raccoglie le relazioni.                     |
| A-OP4                                     | `mongodb/misura_query.js` (`F.op4_*`) | `neo4j/queries/A-OP4.cypher`                                 | MongoDB: due `find` su indici; in Cypher il limite va dopo l'ordinamento di tutte le relazioni.                     |
| A2 (pipeline HW1 Gruppo A)                | `mongodb/misura_query.js` (`A2`)      | `neo4j/queries/A2.cypher`                                    | Cypher: il paese si legge dalla cache in fondo alla relazione, senza `$lookup` e `$unwind`.                         |
| B-OP1                                     | `mongodb/misura_query.js` (`F.b1`)    | `neo4j/queries/B-OP1.cypher`                                 | Pari: filtro, ordinamento e paginazione si scrivono allo stesso modo.                                               |
| B-OP2                                     | `mongodb/misura_query.js` (`F.b2`)    | `neo4j/queries/B-OP2.cypher`                                 | Pari; in Cypher `<>` scarta i valori mancanti, serve `coalesce` per avere la semantica di `$ne`.                    |
| B-OP3 (pipeline AGG2 dell'HW1 Gruppo B)   | `mongodb/misura_query.js` (`AGG2`)    | `neo4j/queries/AGG2.cypher`                                  | Cypher: un pattern di tre nodi sostituisce `$lookup` e `$unwind`.                                                   |
| G1 (aggregazione con `WITH` e `count`)    | `mongodb/G1.js`                       | `neo4j/queries/G1.cypher`                                    | Cypher: un pattern, contro due query e una pipeline di 9 stage.                                                     |
| G2 (lunghezza variabile)                  | `mongodb/G2.js`                       | `neo4j/queries/G2.cypher`                                    | MongoDB: il viaggio è un ordinamento per `seq`; in Cypher serve la catena `NEXT*`.                                  |
| G3 (lunghezza variabile e `shortestPath`) | `mongodb/G3.js`                       | `neo4j/queries/G3_raggiungibili.cypher`, `G3_cammino.cypher` | Cypher: `*1..3` e `shortestPath`; MongoDB richiede `gk_hops`, `$graphLookup` e il cammino ricostruito nel codice.   |
| G4 (4 livelli di relazioni)               | `mongodb/G4.js`                       | `neo4j/queries/G4.cypher`                                    | Cypher: un pattern di 4 livelli, contro tre collezioni e due `$lookup` con pipeline.                                |


Completano la cartella `neo4j/queries/` le due scritture transazionali `A-OP3.cypher` e `B-OP4.cypher` (verificate con rollback nella sezione 4) e i quattro lookup puntuali sulle chiavi (`chiave_gk_code.cypher`, `chiave_log_id.cypher`, `chiave_move_id.cypher`, `chiave_osm_ref.cypher`).

Esempi di attraversamento su Neo4j Browser (`G2`, `G3_cammino` e `G4`):

![Viaggio di un GeoKret lungo la catena NEXT (G2)](neo4j/screenshots/02_G2_viaggio_graph.png)

![Cammino minimo tra cache tramite GK_HOP (G3)](neo4j/screenshots/01_G3_cammino_graph.png)

![Attraversamento a 4 livelli tra utenti GeoKrety e OpenCaching (G4)](neo4j/screenshots/03_G4_testimoni_graph.png)

## 6. Analisi comparativa (max 600 parole)

### Somiglianze

In entrambi conta il punto di partenza: senza indice MongoDB fa COLLSCAN e Neo4j NodeByLabelScan; con un indice arrivano subito al documento o al nodo. Valgono le regole dell'homework 1: indici geografici per A-OP1 e B-OP2, contatori aggiornati nella stessa scrittura. I due sistemi restituiscono righe identiche in tutte le 15 misure (`confronto_risultati.json`); `GK_HOP` e `gk_hops` hanno gli stessi 260.071 archi e contatori.

### Differenze

In MongoDB un collegamento è un valore da confrontare, in Neo4j è un oggetto memorizzato. Negli export c'è un GeoKret elencato in una cache ma assente da `geokrety`: nel grafo quel riferimento non può esistere. In compenso `$jsonSchema` controlla valori ammessi, intervalli e regole tra campi, che Neo4j non vincola. Db hits e documenti esaminati contano unità diverse: si confrontano i tempi.

### Esempi

G1 è l'esempio più netto: 0,37 s in Neo4j contro 17 s in MongoDB sulla cache tipica, 2,4 contro 60 s su quella più trovata. MongoDB legge gli utenti della cache, tutti i loro log e, con un `$lookup`, lo stato di decine di migliaia di cache. G4 sul proprietario con più drop: 0,32 contro 3,6 s. B-OP3 (AGG2) e G4 tipico (8 contro 288 ms, 18 contro 82) dipendevano da un indice mancante: con indici temporanei su `geokrety.gk_id` e `owner_id` (`*_indici_extra__*.json`) MongoDB scende a 7 e 14 ms; G4 pesante resta a 3,5 s. All'opposto, la scheda (A-OP2) costa 4 ms in MongoDB e 17,5 in Neo4j, lo storico (A-OP4) 6 contro 95.

### Vantaggi e limiti

MongoDB conviene quando l'operazione legge un oggetto e ciò che gli sta accanto: scheda, storico paginato, ricerche per attributi o per posizione. L'indice su utente e data restituisce i 20 log più recenti senza toccare gli altri; Neo4j deve espandere tutte le 41.589 relazioni dell'utente. Neo4j conviene quando la domanda attraversa più entità o più passaggi: raccomandazioni, cammini, unione dei dati dei due gruppi. Suoi limiti: supernodi e gestione (l'import è andato in `OutOfMemoryError` con l'heap predefinito di 1 GB). Per MongoDB il limite sui cammini è strutturale: `$graphLookup` mette tutti gli archi raggiunti in un documento, e la prima versione di G3 ha superato i 16 MB (33,8 MB).

### Prestazioni delle query

Scrittura: G4 sono 11 righe di Cypher contro una pipeline di 26 righe con due `$lookup`. Esecuzione: dove si attraversano più relazioni Neo4j è più veloce (G1 da 25 a 48 volte, G4 pesante 11, G3 cammino 9); dove si legge un documento o un tratto di indice lo è MongoDB (da 2 a 16 volte). B-OP2 si è invertita rendendola deterministica: ordinando per data entrambi leggono i circa 18.000 passaggi nel raggio, e Neo4j impiega 27 ms contro 107. Quasi pari G2 sul GeoKret più lungo (70 ms in Neo4j, 71 in MongoDB) e G3 raggiungibili (6 e 5 ms). Risorse: con 8 GB di RAM i tempi MongoDB delle query pesanti variano molto tra esecuzioni complete (G1 tipica 14, 46, 31 e 17 s; A2 7,6, 21,9, 14,7 e 8,3 s; `esecuzioni_precedenti.json`), quelli leggeri no. Per G3 MongoDB costruisce `gk_hops` in 45 s, Neo4j ha ricavato `GK_HOP` in import.

### Un'idea diffusa smentita o ridimensionata dai nostri dati

"Meno db hits vuol dire più veloce" e "un indice non peggiora una lettura". Con l'indice sulla relazione `LOGGED` la pipeline A2 passa da 18,9 a 1,5 milioni di db hits, ma da 3,4 a 10,6 s; MongoDB, senza indice sulla data, impiega 8,3 s. Anche G1 sulla cache più trovata peggiora con l'indice (da 1,6 a 2,4 s). I db hits contano gli accessi, non quanto costano.

## 7. Riflessione critica e uso dell'AI (max 250 parole)

Parti in cui è stata usata l'AI: gli strumenti di AI generativa hanno supportato lo sviluppo degli script Python e JavaScript, in particolare per la conversione in CSV dei dati eterogenei di entrambi i sottogruppi (`converti_csv.py`), prevenendo problemi di compatibilità tra formati (date Extended JSON, coordinate WGS-84, riferimenti mancanti), per la scrittura delle query, per gli script automatici di validazione incrociata dei risultati (`confronta_risultati.py`) e generazione dello schema (`modello_grafo.dot`), oltre che per l'analisi sperimentale e la revisione della documentazione.

Un suggerimento rifiutato e perché: nella definizione di G4, l'AI aveva suggerito di considerare il movimento successivo come termine della permanenza di un GeoKret in una cache. Analizzando i dati, abbiamo osservato che alcuni movimenti, come commenti o incontri nella stessa cache, non comportano necessariamente uno spostamento. Questa interpretazione determinava la chiusura prematura di 1.381 permanenze. Abbiamo quindi rivisto le condizioni di terminazione della permanenza, rendendole più coerenti con il dominio applicativo.

Cosa cambieremmo nel modello MongoDB dell'homework 1: sulla base dei risultati sperimentali, introdurremmo indici su `geokrety.gk_id` e `geokrety.owner_id`, avendo riscontrato miglioramenti significativi nei tempi di esecuzione. Valuteremmo inoltre una collezione dedicata ai passaggi tra cache qualora G3 diventasse un'operazione frequente. Manterremmo invece l'embedding di `recent_logs`, considerando i vantaggi prestazionali nella consultazione delle cache.