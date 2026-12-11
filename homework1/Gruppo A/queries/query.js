//query di ricerca - Data Management GeoCache Project
//Uso (dalla cartella homework1/Gruppo A del repository, dopo gli indici):
//mongosh "mongodb://localhost:27017/opencaching" queries/query.js
//Tre query con operatori diversi (confronto, logici, su array, proiezione, ordinamento, paginazione).
//Per ciascuna salva i risultati e un riepilogo dell'explain.
//Scrive queries/query_output.json.

//importa i moduli nativi di Node.js disponibili nell'ambiente mongosh per gestire file e percorsi
const fs = require("fs");
const path = require("path");

//Funzione ricorsiva che estrae l'albero degli stadi di esecuzione del piano vincente (winningPlan)
 //restituito da explain() (es. ["LIMIT", "SKIP", "FETCH", "IXSCAN"]).
function stadi(n) {
  const o = [];
  (function v(x) {
    if (!x) return;
    o.push(x.stage);                      //aggiunge lo stadio corrente (es. IXSCAN, COLLSCAN, SORT, FETCH)
    v(x.inputStage);                      //visita ricorsivamente lo stadio figlio singolo
    (x.inputStages || []).forEach(v);     //visita eventuali stadi figli multipli (es. in caso di OR / IXUNION)
  })(n.queryPlan || n);
  return o;
}

//Esegue .explain("executionStats") sul cursore per misurare l'efficienza degli indici
//senza alterare i risultati effettivi della query.
function riepilogoExplain(cursore) {
  const e = cursore.explain("executionStats");
  return {
    stadi: stadi(e.queryPlanner.winningPlan),                //Pipeline di esecuzione scelta dal Query Optimizer
    totalKeysExamined: e.executionStats.totalKeysExamined,   //numero di chiavi d'indice lette
    totalDocsExamined: e.executionStats.totalDocsExamined,   //numero di documenti effettivi letti su disco/RAM
    nReturned: e.executionStats.nReturned,                   //numero di documenti restituiti al client
    executionTimeMillis: e.executionStats.executionTimeMillis //tempo interno stimato dal motore di MongoDB
  };
}

//def. delle 3 query da testare
const QUERY = [
  {
    id: "Q1",
    titolo: "Cache mai trovate: occasioni per il primo ritrovamento",
    operatori: ["$eq", "$nin", "proiezione", "sort", "limit"],
    collezione: "caches",
    //Filtro: cache attive, con 0 ritrovamenti ($eq), escludendo tipologie non fisiche ($nin)
    filtro: {
      status: "Available",
      founds: { $eq: 0 },
      type: { $nin: ["Event", "Webcam", "Virtual"] }
    },
    //Proiezione inclusiva (1): restituisce solo i campi elencati (più _id di default)
    proiezione: { name: 1, type: 1, country: 1, difficulty: 1, terrain: 1, date_hidden: 1 },
    //Ordinamento decrescente (-1) per quando è stata nascosta: mostra le più recenti
    ordinamento: { date_hidden: -1 },
    salta: 0,
    limite: 10, // Paginazione: prima pagina da 10 elementi
  },
  {
    id: "Q2",
    titolo: "Sfide: difficolta' o terreno almeno 4,5, gia' trovate, in Polonia o Germania",
    operatori: ["$or", "$gte", "$gt", "$in", "proiezione", "sort", "limit"],
    collezione: "caches",
    //Filtro composto: AND implicito tra status, country ($in), founds ($gt) e disgiunzione logica ($or)
    filtro: {
      status: "Available",
      country: { $in: ["PL", "DE"] },
      founds: { $gt: 0 },
      $or: [
        { difficulty: { $gte: 4.5 } },
        { terrain: { $gte: 4.5 } }
      ]
    },
    proiezione: { name: 1, type: 1, country: 1, difficulty: 1, terrain: 1, founds: 1, recommendations: 1 },
    //Ordinamento multi-chiave: prima per raccomandazioni, a parità per ritrovamenti, infine per _id (tie-breaker deterministico)
    ordinamento: { recommendations: -1, founds: -1, _id: 1 },
    salta: 0,
    limite: 10,
  },
  {
    id: "Q3",
    titolo: "Cache con almeno 3 GeoKrety e un parcheggio indicato (seconda pagina)",
    operatori: ["$exists su elemento di array", "$elemMatch", "$slice in proiezione", "sort", "skip", "limit"],
    collezione: "caches",
    //Filtro avanzato su array:
    //- "geokrety.2": { $exists: true } verifica che esista l'indice 2 (quindi almeno 3 elementi nell'array)
    //- $elemMatch assicura che lo stesso sub-documento in alt_waypoints abbia type="parking" E location valorizzata
    filtro: {
      status: "Available",
      "geokrety.2": { $exists: true },
      alt_waypoints: { $elemMatch: { type: "parking", location: { $exists: true } } }
    },
    //Proiezione con $slice: 3 per troncare l'array geokrety ai primi 3 elementi in output
    proiezione: { name: 1, country: 1, geokrety: { $slice: 3 }, "alt_waypoints.type": 1 },
    ordinamento: { _id: 1 },
    salta: 10,  // Offset di 10 documenti per ottenere la seconda pagina
    limite: 10,
  },
];

//Oggetto contenitore per il report finale JSON
const risultato = {
  script: "query.js v1.0",
  eseguito_il: new Date(),
  server: db.version(),     // Versione dell'istanza MongoDB connessa
  database: db.getName(),   // Nome del database corrente ("opencaching")
  query: []
};

//Ciclo principale di esecuzione e benchmarking delle query
for (const q of QUERY) {
  const coll = db.getCollection(q.collezione);

  //factory function per istanziare un cursore fresco sia per l'esecuzione sia per l'explain()
  const cursore = () => coll.find(q.filtro, q.proiezione).sort(q.ordinamento).skip(q.salta).limit(q.limite);

  //misurazione del tempo lato client (wall-clock time) inclusa la materializzazione con .toArray()
  const t0 = Date.now();
  const documenti = cursore().toArray();
  const ms = Date.now() - t0;

  //conta il totale complessivo dei documenti che soddisfano il filtro (ignorando skip e limit)
  const totale = coll.countDocuments(q.filtro);

  //salva nel report i metadati della query, le metriche di performance, il piano explain e i documenti trovati
  risultato.query.push({
    ...q,
    documenti_che_soddisfano_il_filtro: totale,
    millisecondi: ms,
    explain: riepilogoExplain(cursore()),
    risultati: documenti
  });

  //stampa un riepilogo sintetico nella console di mongosh
  print(`${q.id} ${q.titolo}: ${totale} documenti, restituiti ${documenti.length}, ${ms} ms`);
}

//serializza l'oggetto risultato in Extended JSON (EJSON) formattato e lo scrive su disco nella stessa cartella dello script
fs.writeFileSync(
  path.join(__dirname, "query_output.json"),
  EJSON.stringify(risultato, null, 1, { relaxed: true }) + "\n",
  "utf8"
);
print(`scritto ${path.join(__dirname, "query_output.json")}`);