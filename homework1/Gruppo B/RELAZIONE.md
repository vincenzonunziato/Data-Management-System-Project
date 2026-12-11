# Relazione – Gruppo B

**Componenti:** E22700224 – Caldarelli Giovanni; E22700148 – Falcone Michele

## Dominio e applicazione

Il progetto analizza l'ecosistema GeoKrety, oggetti tracciabili che viaggiano tra geocache. Il database MongoDB comprende quattro collezioni: geokrety (111.106 oggetti), gk\_moves (3.190.978 movimenti e punti di percorso), gk\_users (28.385 utenti pseudonimizzati) e osm\_links (44.059 associazioni con elementi OpenStreetMap).

I dati provengono dai dump XML di https://geokrety.org, dal recupero degli storici dei percorsi e dalle raccolte OpenStreetMap di Polonia, Germania e Francia disponibili su https://download.geofabrik.de.

Il preprocessing ha previsto l'unificazione dei dati, la normalizzazione dei tipi e delle date (convertite in formato ISO-8601 UTC e importate come veri oggetti BSON Date / ISODate per abilitare confronti e ordinamenti cronologici nativi), la pseudonimizzazione degli utenti, l'integrazione geografica con le geocache e la segnalazione delle anomalie tramite quality\_flags, senza eliminare i record problematici. Il consolidamento finale per MongoDB è documentato nello script import/Profilazione-Pulizia-Integrazione/04\_MongoDB\_ready.py.

L'applicazione permette di consultare le cronologie dei GeoKrety, registrare movimenti, effettuare ricerche geografiche e analizzare il contesto ambientale.

## 1\. Operazioni e workload

L'applicazione ipotizzata è una piattaforma per la consultazione e il monitoraggio degli spostamenti dei GeoKrety, con funzionalità di ricerca geografica, analisi delle attività degli utenti e studio del contesto ambientale dei luoghi attraversati.

| ID | Operazione | Tipo (R/W) | Frequenza stimata | Collezioni coinvolte | Campi di filtro/ordinamento | Motivazione della stima |
| :---- | :---- | :---: | :---: | :---- | :---- | :---- |
| **OP1** | Consultazione della timeline di un GeoKret, eventualmente in un intervallo temporale, in ordine cronologico. | R | Alta | geokrety, gk\_moves | Filtri: gk\_code, gk\_id, date; ordinamento: date crescente. | È la funzionalità centrale per chi segue gli spostamenti dei propri oggetti. |
| **OP2** | Ricerca dei GeoKrety con almeno un passaggio entro un raggio da un punto GPS. | R | Media | gk\_moves | Filtro geospaziale: location; eventuale intervallo su date. | L'esplorazione di un'area è meno frequente della consultazione di un singolo storico. |
| **OP3** | Consultazione degli ultimi movimenti attribuiti a un utente pseudonimizzato e dei GeoKrety eventualmente detenuti. | R | Media | gk\_users, gk\_moves, geokrety | Filtri: user\_id, holder\_id; ordinamento: date decrescente. | Gli utenti controllano periodicamente la propria attività, non a ogni accesso. |
| **OP4** | Registrazione di un movimento drop, grab o dip e aggiornamento delle informazioni collegate. | W | Media | gk\_moves, geokrety, gk\_users | Identificativi: gk\_id, user\_id; campi aggiornati secondo il tipo di evento. | Le interazioni fisiche generano scritture regolari, meno frequenti delle letture. |
| **OP5** | Inserimento o rimozione di segnalazioni di qualità, correzione o cancellazione di eventi errati. | W | Bassa | gk\_moves, geokrety | Filtri: gk\_id, seq; aggiornamento: quality\_flags. | Le correzioni costituiscono manutenzione occasionale. |
| **OP6** | Analisi statistica degli elementi OSM entro 500 m dai waypoint, per Paese e categoria, considerando i collegamenti alle geocache del Gruppo A. | R | Bassa | osm\_links, geokrety | Filtri: country, category, distance\_m, waypoint, cache\_code; raggruppamento: country, category; ordinamento per Paese e categoria. | È un approfondimento analitico meno frequente delle interrogazioni operative. |

Le frequenze sono stime progettuali, non misurazioni di utilizzo reale. Per OP6 distinguiamo gli abbinamenti alle geocache per codice da quelli per prossimità (100 m): la vicinanza spaziale non prova necessariamente una visita.

## 2\. Modellazione

La modellazione privilegia il *referencing* per le relazioni ad alta cardinalità e l'*embedding* per informazioni compatte, come coordinate, tag e segnalazioni di qualità. La collezione esterna geocaches, gestita dal Gruppo A, è collegabile tramite codice quando disponibile.

### Relazione 1 \- GeoKret e movimenti

* **Cardinalità:** 1:N.  
* **Scelta:** *referencing* tramite gk\_id, presente in geokrety e gk\_moves.  
* **Alternativa scartata:** incorporare l'intero storico dei movimenti nel documento GeoKret.  
* **Operazioni:** OP1 (consultazione), OP4 (nuovi eventi), OP5 (correzioni).  
* **Rischio al crescere dei dati:** gli eventi possono aumentare indefinitamente. Un array incorporato potrebbe superare il limite BSON di 16 MB per documento. Il *referencing* consente di gestire e indicizzare autonomamente i movimenti, richiedendo però collegamenti tra collezioni.  
* **Esempio:** più documenti gk\_moves condividono il medesimo gk\_id del documento geokrety corrispondente.

### Relazione 2 \- Utente e GeoKret (proprietà e possesso)

* **Cardinalità:** 1:N per ciascun ruolo; un utente può possedere o detenere più GeoKrety, mentre ogni oggetto ha al massimo un proprietario e un detentore correnti, quando noti.  
* **Scelta:** *referencing* tramite owner\_id e holder\_id in geokrety.  
* **Alternativa scartata:** incorporare nell'utente l'elenco degli oggetti posseduti o detenuti.  
* **Operazioni:** OP3 (ricerca degli oggetti detenuti), OP4 (aggiornamento del detentore).  
* **Rischio al crescere dei dati:** liste incorporate potenzialmente illimitate e necessità di mantenere coerenti i contatori derivati geokrety\_owned e geokrety\_held in gk\_users.  
* **Esempio:** più documenti geokrety possono avere lo stesso holder\_id.

### Relazione 3 \- Utente e movimento

* **Cardinalità:** 1:N tra utente e movimenti attribuiti; indirettamente N:M tra utenti e GeoKrety attraverso le interazioni.  
* **Scelta:** *referencing* tramite user\_id, facoltativo in gk\_moves. Ogni movimento conserva date, type e, quando presenti, location e cache\_code.  
* **Alternativa scartata:** incorporare i movimenti nel documento utente.  
* **Operazioni:** OP3 (attività dell'utente), OP4 (registrazione di movimenti).  
* **Rischio al crescere dei dati:** array senza limite; inoltre, alcuni punti del percorso non hanno un user\_id. Il contatore moves\_total deve riferirsi alle azioni attribuibili all'utente, non ai semplici punti della traiettoria.  
* **Esempio:** più movimenti condividono lo stesso user\_id pseudonimizzato.

### Relazione 4 \- Movimento e geocache (collegamento esterno)

* **Cardinalità:** N:1 per i movimenti associati a una geocache; il collegamento è opzionale.  
* **Scelta:** *referencing* tramite gk\_moves.cache\_code, collegabile a geocaches.code del Gruppo A; cache\_link distingue code e proximity.  
* **Alternativa scartata:** duplicare il documento completo della geocache in ogni movimento.  
* **Operazioni:** OP1 (timeline), OP6 (analisi delle cache associate).  
* **Rischio al crescere dei dati:** duplicazioni su milioni di eventi e maggiori costi di aggiornamento. Un collegamento proximity, descritto anche da cache\_distance\_m, non costituisce una prova di visita.  
* **Esempio:** un movimento può indicare cache\_code: "OP88YA" con cache\_link: "code".

### Relazione 5 \- Waypoint ed elementi OpenStreetMap

* **Cardinalità:** N:M; un waypoint può avere più elementi OSM vicini e uno stesso elemento può riferirsi a waypoint differenti.  
* **Scelta:** modello ibrido. osm\_links conserva waypoint, location, osm\_ref, categoria, distance\_m e i tag incorporati; il collegamento ai GeoKrety è ricostruibile tramite waypoint e coordinate.  
* **Alternativa scartata:** incorporare gli elementi OSM direttamente in geokrety.  
* **Operazioni:** OP6 (contesto ambientale).  
* **Rischio al crescere dei dati:** possibile duplicazione dei metadati OSM. L'assenza di gk\_id o di una chiave autonoma del waypoint rende fragile il collegamento ricostruito tramite (waypoint, location) se cambiano le coordinate.  
* **Esempio:** un waypoint può avere associazioni OSM distinte per trail, forest e park.

### Informazioni incorporate e array

I campi location (punto GeoJSON), tags (sottodocumento di attributi OSM) e quality\_flags (array di segnalazioni) sono incorporati perché descrivono direttamente il rispettivo record. OP5 interviene sugli array con operatori quali \$addToSet e \$pull.

### Esempi di documenti

Gli esempi seguenti sono documenti estratti dal database MongoDB geocaching\_test, riportati in formato Extended JSON (in cui i campi temporali BSON Date / ISODate sono serializzati tramite \$date). La struttura effettiva varia in base alla presenza di campi facoltativi.

**geokrety \- anagrafica degli oggetti viaggianti**

```
{
  "_id": { "$oid": "6afd7a7240bed21ed0fe5549" },
  "gk_id": 39734,
  "gk_code": "GK9B36",
  "type_id": 0,
  "type": "Traditional",
  "state_id": 5,
  "state": "dip",
  "missing": false,
  "collectible": true,
  "parked": false,
  "distance_km": 182,
  "places_count": 16,
  "owner_id": "fcad5f2dbec272b5a36320e6f5e0f100",
  "holder_id": "b27cca1dd3baab4ea5c110040b43778c",
  "waypoint": "OP0045",
  "waypoint_source": "geokrety-details.xml",
  "location": {
    "type": "Point",
    "coordinates": [19.63968, 51.71092]
  },
  "location_source": "geokrety-details.xml",
  "date_created": { "$date": "2013-11-30T20:20:59Z" },
  "date_updated": { "$date": "2024-01-10T21:13:57Z" },
  "last_move_id": 761010,
  "last_position_move_id": 761010,
  "cache_code": "OP0045",
  "cache_link": "code",
  "cache_distance_m": 0.4,
  "moves_count": 10,
  "has_path": true,
  "path_points_count": 16
}
```

**gk\_moves \- storico dei movimenti**

```
{
  "_id": { "$oid": "6afd7a83f5518a89b5ce00d2" },
  "gk_id": 41740,
  "seq": 20,
  "date": { "$date": "2015-05-16T10:00:00Z" },
  "move_id": 697908,
  "type_id": 0,
  "type": "drop",
  "user_id": "aa4d7a770fd2d3db1d2a99d8d60a5b65",
  "distance_km": 7,
  "location": {
    "type": "Point",
    "coordinates": [16.96288, 52.6004]
  },
  "location_origin": "path",
  "elevation_m": 107,
  "waypoint": "OP88YA",
  "cache_code": "OP88YA",
  "cache_link": "code",
  "cache_distance_m": 0.2
}
```

**gk\_users \- utenti pseudonimizzati**

```
{
  "_id": { "$oid": "6afd7a91ebae2ce120c31dbc" },
  "user_id": "04b9f9f9eabd1a55df0e3a5ebd214089",
  "geokrety_owned": 0,
  "geokrety_held": 0,
  "moves_total": 2,
  "first_move": { "$date": "2017-08-21T17:59:00Z" },
  "last_move": { "$date": "2017-08-21T18:00:00Z" }
}
```

**osm\_links \- collegamenti con OpenStreetMap**

```
{
  "_id": { "$oid": "6afd7a917e22d52ceaa91ddb" },
  "waypoint": "OP4A21",
  "country": "PL",
  "category": "trail",
  "osm_ref": "way:358309206",
  "osm_type": "way",
  "osm_id": 358309206,
  "distance_m": 23.4,
  "location": {
    "type": "Point",
    "coordinates": [17.00222, 51.1311]
  },
  "cache_code": "OP4A21",
  "cache_link": "code",
  "cache_distance_m": 1859.4,
  "waypoint_geokrety_count": 1,
  "waypoint_coordinates_count": 1,
  "waypoint_max_deviation_m": 0,
  "tags": {
    "highway": "path",
    "surface": "ground"
  },
  "quality_flags": ["waypoint_far_from_cache"]
}
```

I due esempi geokrety e gk\_moves non contengono il campo opzionale quality\_flags, presente rispettivamente in 1.521 e 119.760 documenti delle relative collezioni. Nell'esempio osm\_links, l'elemento OSM dista 23,4 metri dal waypoint, mentre la geocache collegata per codice dista 1.859,4 metri dal medesimo waypoint: il record è stato conservato, segnalando l'anomalia con quality\_flags.

## 3\. Validazione

I validatori \$jsonSchema prevengono errori di tipo imponendo anche il tipo BSON date (ISODate) sui campi temporali:

* **geokrety (OP1, OP4):** ID tipizzati, formato di gk\_code, tipo enumerato, date BSON (ISODate) obbligatorie e contatori non negativi.  
* **gk\_moves (OP1, OP2, OP4, OP5):** gk\_id, seq, date (ISODate) obbligatori; azioni e origine spaziale enumerate; coordinate GeoJSON e quality\_flags tipizzati.  
* **gk\_users (OP3, OP4):** identificativo obbligatorio e contatori non negativi.  
* **osm\_links (OP6):** waypoint, category, GeoJSON e tags obbligatori; categorie enumerate e distanza fra 0 e 500 m.

**Inserimento rifiutato:** schema/test\_invalid\_inserts.js → gk\_id stringa → Document failed validation (type did not match).

**Vincolo non imposto:** user\_id e location facoltativi in gk\_moves: mancano in alcuni eventi storici.

## 4\. CRUD

| Operazione | File | OP di riferimento |
| :---- | :---- | :---: |
| CREATE \- Inserimento di un movimento | crud/03\_create\_move.js | OP4 |
| READ \- Consultazione della timeline | crud/04\_read\_moves.js | OP1 |
| UPDATE \- Aggiornamento dei contatori | crud/05\_update\_counters.js | OP4 |
| UPSERT \- Inserimento di un utente se assente | crud/06\_upsert\_user.js | OP4 |
| UPDATE ARRAY \- Gestione delle segnalazioni e correzione delle coordinate | crud/07\_update\_flags.js | OP5 |
| DELETE \- Eliminazione di un movimento errato | crud/08\_delete\_move.js | OP5 |

**Coerenza dei dati duplicati.** I movimenti risiedono in gk\_moves, mentre geokrety e gk\_users conservano dati derivati. Gli script dimostrano aggiornamento e ripristino dei contatori sui dati di prova. Nel dataset originale moves\_count non equivale necessariamente a tutti i movimenti storici: in produzione servirebbero transazioni o procedure di riconciliazione per mantenere coerenti le collezioni.

## 5\. Indici

### Evidenza sperimentale

I valori riportano i risultati dei benchmark sul dataset completo contenuti negli output explain; i tempi in millisecondi dipendono anche dall'ambiente di esecuzione. La riga dell'indice scartato riporta il confronto sperimentale prima e durante il relativo test.

| Indice | OP servite | Stage prima → dopo | docsExamined prima → dopo | keysExamined prima → dopo | nReturned prima → dopo | ms prima → dopo | File explain |
| :---- | :---: | :---- | :---: | :---: | :---: | :---: | :---- |
| idx\_gk\_moves\_gk\_id\_date | OP1 | SORT → COLLSCAN → LIMIT → FETCH → IXSCAN | 3.190.978 → 10 | 0 → 10 | 10 → 10 | 8.208 → 20 | explain/OP1\_prima.json, explain/OP1\_dopo.json |
| idx\_gk\_moves\_date\_gk\_id\_SCARTATO | OP1 | SORT → COLLSCAN → LIMIT → FETCH → IXSCAN | 3.190.978 → 10 | 0 → 247.872 | 10 → 10 | 8.208 → 1.920 | explain/OP1\_prima.json, explain/OP1\_scartato.json |
| idx\_gk\_moves\_location\_2dsphere | OP2 | LIMIT → COLLSCAN → LIMIT → FETCH → IXSCAN | 3.048 → 59 | 0 → 61 | 20 → 20 | 31 → 25 | explain/OP2\_prima.json, explain/OP2\_dopo.json |
| idx\_gk\_moves\_user\_id\_date | OP3 | SORT → COLLSCAN → LIMIT → FETCH → IXSCAN | 3.190.978 → 10 | 0 → 10 | 10 → 10 | 8.042 → 29 | explain/OP3\_prima.json, explain/OP3\_dopo.json |
| idx\_osm\_links\_country\_cat\_dist | OP6 | COLLSCAN → FETCH → IXSCAN | 44.059 → 9.050 | 0 → 9.050 | 9.050 → 9.050 | 267 → 71 | explain/OP6\_prima.json, explain/OP6\_dopo.json |
| idx\_geokrety\_gk\_code\_unique | OP1, OP4 | COLLSCAN → EXPRESS\_IXSCAN | 111.106 → 1 | 0 → 1 | 1 → 1 | 536 → 24 | explain/OP1\_lookup\_prima.json, explain/OP1\_lookup\_dopo.json |
| idx\_gk\_users\_user\_id\_unique | OP3, OP4 | COLLSCAN → EXPRESS\_IXSCAN | 28.385 → 1 | 0 → 1 | 1 → 1 | 109 → 25 | explain/OP3\_lookup\_prima.json, explain/OP3\_lookup\_dopo.json |

### Giustificazione degli indici e ordine dei campi

**idx\_gk\_moves\_gk\_id\_date \- { gk\_id: 1, date: 1 } (OP1).** La chiave gk\_id applica il filtro di uguaglianza; date (memorizzato come ISODate) gestisce intervallo e ordinamento cronologico secondo la regola ESR (Equality, Sort, Range). Il piano indicizzato evita la scansione completa e il SORT in memoria: i documenti esaminati passano da 3.190.978 a 10, con tempi da 8.208 a 20 ms.

**idx\_gk\_moves\_user\_id\_date \- { user\_id: 1, date: \-1 }, sparse: true (OP3).** L'uguaglianza su user\_id precede l'ordinamento decrescente su date, supportando il recupero degli ultimi movimenti. I documenti esaminati passano da 3.190.978 a 10 e i tempi da 8.042 a 29 ms. Essendo un indice composto, sparse: true non esclude i documenti senza user\_id quando date è presente; per ottenere quell'esclusione servirebbe un indice parziale.

**idx\_gk\_moves\_location\_2dsphere \- { location: "2dsphere" } (OP2).** Supporta le ricerche sferiche \$geoWithin sulle coordinate GeoJSON dei movimenti. Con limit(20) la scansione iniziale si fermava dopo 3.048 documenti nell'area scelta, mentre l'indice ha esaminato 59 documenti, usando 61 chiavi. In aree meno dense, una scansione senza indice potrebbe essere più estesa.

**idx\_osm\_links\_country\_cat\_dist \- { country: 1, category: 1, distance\_m: 1 } (OP6).** L'ordine segue ESR: uguaglianza su country e category, poi intervallo su distance\_m. Nella query di benchmark per la Polonia, la categoria forest ed entro 200 metri, i documenti esaminati passano da 44.059 a 9.050 e il tempo da 267 a 71 ms.

**idx\_geokrety\_gk\_code\_unique \- { gk\_code: 1 }, unique: true (OP1, OP4).** Impone l'unicità del codice pubblico e accelera l'accesso puntuale: da 111.106 documenti esaminati con COLLSCAN a una chiave con EXPRESS\_IXSCAN, riducendo il tempo da 536 a 24 ms.

**idx\_gk\_users\_user\_id\_unique \- { user\_id: 1 }, unique: true (OP3, OP4).** Impone l'unicità dell'identificativo pseudonimizzato e accelera consultazione e aggiornamento dei contatori: da 28.385 documenti esaminati con COLLSCAN a uno con EXPRESS\_IXSCAN, con tempi da 109 a 25 ms.

**Indice scartato \- idx\_gk\_moves\_date\_gk\_id\_SCARTATO, { date: 1, gk\_id: 1 } (OP1).** Anteporre date a gk\_id costringe MongoDB ad attraversare 247.872 chiavi cronologiche di diversi GeoKrety per trovare i 10 eventi richiesti. La query impiega 1.920 ms contro i 20 ms ottenuti con { gk\_id: 1, date: 1 }. Per questo l'indice è stato rimosso con dropIndex.

### Query utilizzate per il benchmark

**OP1 \- Timeline di un GeoKret in un intervallo temporale**

```
db.gk_moves.find({
  gk_id: 33029,
  date: {
    $gte: ISODate("2012-01-01T00:00:00Z"),
    $lte: ISODate("2025-12-31T23:59:59Z")
  }
}).sort({ date: 1 }).limit(10);
```

**OP2 \- Ricerca geografica entro 5 km**

```
db.gk_moves.find({
  location: {
    $geoWithin: {
      $centerSphere: [[14.51192, 53.545], 5 / 6378.1]
    }
  }
}).limit(20);
```

**OP3 \- Ultimi dieci movimenti di un utente**

```
db.gk_moves.find({
  user_id: "a0bdd8417144d5031dd7e7ec93207071"
}).sort({ date: -1 }).limit(10);
```

**OP6 \- Elementi OSM in Polonia, categoria forest, entro 200 m**

```
db.osm_links.find({
  country: "PL",
  category: "forest",
  distance_m: { $lte: 200 }
});
```

**Lookup anagrafici su geokrety e gk\_users**

```
db.geokrety.find({ gk_code: "GK8105" });
db.gk_users.find({
  user_id: "a0bdd8417144d5031dd7e7ec93207071"
});
```

## 6\. Query e aggregation

Le interrogazioni e i relativi risultati completi sono disponibili nei file queries/01\_queries.js, queries/output\_queries.json, queries/02\_aggregations.js e queries/output\_aggregations.json, mentre gli screenshot dei piani explain da MongoDB Compass sono salvati in queries/screenshot/.

### Query find

**Q1 – Storico paginato degli spostamenti reali di un GeoKret (OP1, gk\_moves):** recupera la seconda pagina degli spostamenti fisici (\$in: \["drop", "grab", "dip"\], escludendo commenti o archiviazioni) del GeoKret 33029 in un intervallo temporale (\$gte, \$lte su ISODate). Proietta i soli campi essenziali (\_id: 0\) con ordinamento cronologico (sort({ date: 1 })) e paginazione (skip(5).limit(5)), sfruttando idx\_gk\_moves\_gk\_id\_date (67 chiavi esaminate, 0 ms, nessun ordinamento in memoria).

**Q2 – Ricerca di passaggi verificati in quota entro 5 km da un punto GPS (OP2, gk\_moves):** individua fino a 5 passaggi in area montana/collinare (elevation\_m: { \$gte: 100 }) nel raggio di 5 km (\$geoWithin \+ \$centerSphere), scartando le coordinate stimate dall'evento precedente (location\_origin: { \$ne: "previous\_event" }) e proiettando location.coordinates. Sfrutta idx\_gk\_moves\_location\_2dsphere (12 ms).

**Q3 – Vetrina dei GeoKrety attivi a lunga percorrenza con posizione cache affidabile (OP1/OP3, geokrety):** estrae per la homepage i 5 oggetti aggiornati più di recente (sort({ date\_updated: \-1 })) che non risultano smarriti né parcheggiati (\$nor), hanno percorso almeno 200 km (\$gte) e hanno un aggancio affidabile a una geocache tramite codice oppure per prossimità entro 50 m (\$and, \$or, \$lte).

**Q4 – Pannello di revisione amministrativa sui waypoint con coordinate incoerenti rispetto alla cache (OP5/OP6, osm\_links):** supporta la manutenzione dei dati individuando fino a 5 associazioni OSM vicine al waypoint (distance\_m: { \$lte: 100 }) con tag di superficie valorizzato ("tags.surface": { \$exists: true }), ma segnalate con la sola anomalia waypoint\_far\_from\_cache (\$all, \$size: 1).

**Q5 – Classifica Top 10 dei GeoKrety per chilometri percorsi (OP1/OP3, geokrety):** genera la graduatoria dei 10 trackable non smarriti (missing: false) con chilometraggio positivo (distance\_km: { \$gt: 0 }) ordinati per distance\_km decrescente, sfruttando l'ottimizzazione *Top-K sort* in memoria senza indici aggiuntivi su distance\_km.

### Pipeline di aggregation

#### AGG1 \- Collegamenti cache e contesto ambientale OSM per Paese e categoria (OP6)

**Collezione:** osm\_links. **Stage:** 4\. La pipeline considera le categorie forest, park, trail, attraction nei Paesi PL, DE e FR, limitando le associazioni agli elementi entro 300 m dal waypoint.

| Stage | Ruolo | Influenza dell'ordine sulle prestazioni |
| :---- | :---- | :---- |
| 1\. \$match | Filtra i record dei tre Paesi con distance\_m \<= 300\. | Il filtro iniziale usa l'indice disponibile e riduce i documenti in ingresso al raggruppamento (38.384 su 44.059; 94 ms nel test). |
| 2\. \$group | Raggruppa per country e category, calcolando conteggio, distanza media e collegamenti per codice. | Lavora sul sottoinsieme filtrato, non sull'intera collezione. |
| 3\. \$project | Rimuove \_id, arrotonda la distanza media e calcola la percentuale dei collegamenti per codice. | Applica i calcoli soltanto ai 12 gruppi ottenuti. |
| 4\. \$sort | Ordina alfabeticamente per Paese e categoria. | Ordina soltanto i 12 risultati aggregati. |

L'ordine degli stage è rilevante: anticipare \$match evita di raggruppare documenti che verrebbero successivamente esclusi.

#### AGG2 \- Cronologia recente di un utente arricchita con l'anagrafica GeoKret (OP3)

**Collezione:** gk\_moves. **Stage:** 6\. La pipeline ricerca i movimenti dell'utente pseudonimizzato a0bdd8417144d5031dd7e7ec93207071 e recupera i metadati dei GeoKrety associati.

| Stage | Ruolo | Influenza dell'ordine sulle prestazioni |
| :---- | :---- | :---- |
| 1\. \$match | Seleziona i movimenti dell'utente tramite user\_id. | Utilizza il prefisso dell'indice idx\_gk\_moves\_user\_id\_date e restringe i candidati a 322\. |
| 2\. \$sort | Ordina gli eventi per date decrescente. | Sfrutta l'ordine dell'indice composto senza ordinamento aggiuntivo in memoria. |
| 3\. \$limit | Mantiene i cinque eventi più recenti. | Riduce da 322 a 5 i documenti passati agli stage successivi. |
| 4\. \$lookup | Collega i movimenti a geokrety tramite gk\_id per ottenere i metadati. | Dopo \$limit effettua cinque collegamenti; anticipato, ne richiederebbe 322\. |
| 5\. \$unwind | Trasforma l'array geokret\_info in un oggetto collegato per risultato. | Opera su cinque documenti invece che sull'insieme iniziale. |
| 6\. \$project | Seleziona data, tipo, waypoint, codice, tipologia e stato del GeoKret. | Riduce la quantità di dati restituiti dall'applicazione. |

L'ordine è decisivo: nel confronto riportato, la pipeline con \$limit prima di \$lookup ha impiegato 316 ms, contro 20.883 ms della variante non ottimale (circa 66 volte di più).

#### AGG3 \- Distribuzione delle anomalie per tipologia di movimento (OP5)

**Collezione:** gk\_moves. **Stage:** 5\. La pipeline analizza le segnalazioni contenute in quality\_flags, distinguendole per tipo di movimento.

| Stage | Ruolo | Influenza dell'ordine sulle prestazioni |
| :---- | :---- | :---- |
| 1\. \$match | Seleziona i movimenti con quality\_flags presente e non vuoto. | Esclude oltre tre milioni di documenti privi di segnalazioni, lasciandone 119.760. |
| 2\. \$unwind | Espande l'array quality\_flags in un documento per segnalazione. | Evita l'espansione dei documenti già esclusi dal filtro. |
| 3\. \$group | Raggruppa per anomalia e tipo di movimento, calcolando occorrenze e distanza media dalla cache. | Riduce 119.792 elementi espansi a nove gruppi. |
| 4\. \$project | Rimuove \_id, formatta i campi e arrotonda la distanza media. | Applica \$round soltanto ai nove gruppi finali. |
| 5\. \$sort | Ordina per anomalia e tipo di movimento. | Ordina in memoria un insieme di soli nove risultati. |

L'ordine degli stage è rilevante: \$match prima di \$unwind riduce il numero di documenti che devono essere espansi e aggregati.

### Interpretazione di quality\_flags ed estratti dei risultati

Il campo opzionale quality\_flags è un array di stringhe presente nelle collezioni geokrety, gk\_moves e osm\_links. Consente di registrare le anomalie durante il preprocessing senza eliminare i record: user\_missing indica l'assenza di un utente attribuibile a un evento, mentre waypoint\_far\_from\_cache segnala uno scostamento superiore a 500 m fra coordinate del waypoint e geocache collegata.

**AGG1 \- Confronto tra Polonia e Francia, categoria forest:**

```
[
  {
    "totale_link": 9821,
    "country": "PL",
    "category": "forest",
    "distanza_media_m": 47.5,
    "perc_link_code": 80.4
  },
  {
      "totale_link": 1591,
      "country": "FR",
      "category": "forest",
      "distanza_media_m": 53.7,
      "perc_link_code": 0.2
   },
]
```

AGG3 \- Esempi di anomalie in gk\_moves:

```
[
  {
    "occorrenze": 61346,
    "flag": "user_missing",
    "move_type": "grab",
    "distanza_media_cache_m": 6
  },
  {
    "occorrenze": 662,
    "flag": "waypoint_far_from_cache",
    "move_type": "drop",
    "distanza_media_cache_m": 484202.1
  }
]
```

## 7\. Riflessione critica e uso dell'AI

Nel corso del progetto abbiamo impiegato strumenti di AI generativa come supporto al ragionamento progettuale per confrontare alternative architetturali e compromessi prestazionali, limitandone l'uso pratico ad alcuni script accessori e di preprocessing, oltre che alle verifiche di integrazione dei dati.

Il confronto è stato utile per valutare:

* il bilanciamento tra *referencing* ed *embedding* per evitare il limite BSON di 16 MB su gk\_moves;  
* la calibrazione dei vincoli \$jsonSchema sulle incompletezze storiche tramite quality\_flags;  
* la gestione dei tipi temporali, individuando durante le prove di caricamento che le date importate come semplici stringhe fallivano la validazione e richiedevano la conversione esplicita in oggetti BSON Date / ISODate;  
* l'ordinamento degli indici secondo la regola ESR e l'anticipo degli stage selettivi (\$match, \$limit) nelle pipeline.

Le scelte prestazionali sono state verificate tramite explain("executionStats"), permettendoci di correggere un'assunzione errata sull'indice { user\_id: 1, date: \-1 } con sparse: true: contrariamente all'ipotesi iniziale, un indice composto sparso omette un documento solo se mancano tutti i campi indicizzati. Poiché date è sempre presente, i movimenti senza user\_id restano indicizzati e servirebbe un partialFilterExpression per escluderli; abbiamo quindi mantenuto l'indice correggendone la motivazione tecnica.

La scelta migliorabile, su cui restiamo meno convinti, riguarda i collegamenti alle geocache per prossimità: coordinate vicine non dimostrano necessariamente una visita effettiva.