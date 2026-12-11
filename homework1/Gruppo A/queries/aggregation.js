//Pipeline di aggregation - Data Management GeoCache Project
//Uso (dalla cartella homework1/Gruppo A del repository, dopo gli indici):
//mongosh "mongodb://localhost:27017/opencaching" queries/aggregation.js
//A1  log per anno e nodo, con l'anno nell'ora locale del nodo; confronto con l'anno in UTC e con i conteggi fatti sui file puliti (import/misure_modellazione.json)
//A2  paesi con piu' ritrovamenti nel 2025: $group, $lookup, $unwind, $group
//A3  cache disponibili i cui ultimi 3 log sono "Didn't find it": $unwind su recent_logs
//Per A2 e A3 esegue anche una variante con gli stage in un altro ordine e controlla che il risultato sia lo stesso. I tempi di una sola esecuzione cambiano molto da una volta all'altra
//(cache gia' in memoria o no): le due versioni si eseguono 3 volte ciascuna, alternandole, e si riporta la mediana. Scrive queries/aggregation_output.json.

const fs = require("fs");
const path = require("path");

//flag di qualità dati da escludere in A1 perché hanno date corrotte o prive di fuso orario
const FLAG_DATA = ["date_before_2000", "date_after_dump", "date_without_offset"];

//$switch per mappare ogni nodo nazionale al relativo fuso orario IANA,così da ricostruire l'ora locale esatta inclusa l'ora legale (DST)
const FUSO = {
  $switch: {
    branches: [
      { case: { $eq: ["$node", "PL"] }, then: "Europe/Warsaw" },
      { case: { $eq: ["$node", "DE"] }, then: "Europe/Berlin" },
      { case: { $eq: ["$node", "RO"] }, then: "Europe/Bucharest" },
      { case: { $eq: ["$node", "US"] }, then: "America/Chicago" },
    ],
    default: "UTC"
  }
};

//funzione di supporto per lanciare una pipeline e misurarne il tempo di esecuzione
//allowDiskUse: true permette a MongoDB di usare file temporanei su disco se si supera il limite di 100MB in RAM
function esegui(collezione, pipeline) {
  const t0 = Date.now();
  const r = db.getCollection(collezione).aggregate(pipeline, { allowDiskUse: true }).toArray();
  return { risultati: r, millisecondi: Date.now() - t0 };
}

const RIPETIZIONI = 3;

//calcola la mediana di un array di tempi per evitare che picchi isolati (es. disco freddo) falsino il benchmark
function mediana(v) {
  const s = [...v].sort((a, b) => a - b);
  return s[Math.floor(s.length / 2)];
}

//mette a confronto la pipeline ottimizzata con una versione non ottimizzata ("variante").
//le esegue 3 volte a testa alternando l'ordine (A-B, B-A, A-B) per bilanciare l'effetto della cache in RAM (WiredTiger),
//restituendo la mediana dei tempi e verificando che l'output sia identico al 100%.
function confronta(collezione, scelta, variante) {
  const tempi = { scelta: [], variante: [] };
  let risultatoScelta = null, risultatoVariante = null;

  for (let k = 0; k < RIPETIZIONI; k++) {
    const ordine = k % 2 === 0 ? ["scelta", "variante"] : ["variante", "scelta"];
    for (const quale of ordine) {
      const r = esegui(collezione, quale === "scelta" ? scelta : variante);
      tempi[quale].push(r.millisecondi);
      if (quale === "scelta") risultatoScelta = r.risultati;
      else risultatoVariante = r.risultati;
    }
  }

  return {
    risultati: risultatoScelta,
    millisecondi_mediana: mediana(tempi.scelta),
    millisecondi_esecuzioni: tempi.scelta,
    variante: {
      millisecondi_mediana: mediana(tempi.variante),
      millisecondi_esecuzioni: tempi.variante,
      stesso_risultato: EJSON.stringify(risultatoScelta) === EJSON.stringify(risultatoVariante)
    },
  };
}

const risultato = {
  script: "aggregation.js v1.2",
  eseguito_il: new Date(),
  server: db.version(),
  database: db.getName()
};

//A1: Analisi temporale e gestione dei fusi orari
const A1 = [
  //1. Filtra via i log con anomalie temporali
  { $match: { quality_flags: { $nin: FLAG_DATA } } },
  //2. Estrae l'anno convertendo la data UTC nel fuso orario locale del nodo
  { $project: { _id: 0, node: 1, anno: { $year: { date: "$date", timezone: FUSO } } } },
  //3. Raggruppa per coppia (anno, nodo) e conta i log
  { $group: { _id: { anno: "$anno", node: "$node" }, log: { $sum: 1 } } },
  //4. Ordina cronologicamente e per nodo
  { $sort: { "_id.anno": 1, "_id.node": 1 } },
];

//Esegue A1 sia con il fuso orario locale sia in UTC puro per misurare quanti log slittano d'anno a Capodanno
const a1 = esegui("logs", A1);
const a1utc = esegui("logs", [A1[0], { $project: { _id: 0, node: 1, anno: { $year: "$date" } } }, A1[2], A1[3]]);

//Aggrega i conteggi per singolo anno (sommando tutti i nodi)
const perAnno = (righe) => righe.reduce((o, r) => { o[r._id.anno] = (o[r._id.anno] || 0) + r.log; return o; }, {});
const locale = perAnno(a1.risultati), utc = perAnno(a1utc.risultati);

//Legge i conteggi pre-calcolati in fase di ETL/importazione per verificare l'integrità della migrazione
let misure = null;
try {
  misure = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "import", "misure_modellazione.json"), "utf8")).log_nel_tempo.log_per_anno;
} catch (e) { misure = null; }

const anni = [...new Set([...Object.keys(locale), ...Object.keys(utc)])].sort();
risultato.A1 = {
  titolo: "Log per anno e nodo, nell'ora locale del nodo",
  pipeline: A1,
  millisecondi: a1.millisecondi,
  risultati: a1.risultati,
  per_anno: anni.map((a) => ({
    anno: Number(a),
    ora_locale: locale[a] || 0,
    utc: utc[a] || 0,
    file_puliti: misure ? misure[a] || 0 : null
  })),
  //Ogni log che cambia anno a cavallo di mezzanotte causa +1 in un anno e -1 nell'altro: dividendo per 2 si ottiene il numero esatto di log
  log_che_cambiano_anno_in_utc: anni.reduce((s, a) => s + Math.abs((locale[a] || 0) - (utc[a] || 0)), 0) / 2,
  uguale_ai_conteggi_sui_file: misure ? anni.every((a) => (locale[a] || 0) === (misure[a] || 0)) : null,
};
print(`A1: ${a1.risultati.length} righe, ${a1.millisecondi} ms, uguale ai file: ${risultato.A1.uguale_ai_conteggi_sui_file}, ` +
      `log che cambiano anno in UTC: ${risultato.A1.log_che_cambiano_anno_in_utc}`);

//A2: Join tra collezioni ($lookup) e riduzione della cardinalità prima del join
const inizio2025 = new Date("2025-01-01T00:00:00Z"), inizio2026 = new Date("2026-01-01T00:00:00Z");

//raggruppa prima per cache_code riducendo drasticamente il numero di $lookup da eseguire
const A2 = [
  { $match: { type: "Found it", date: { $gte: inizio2025, $lt: inizio2026 } } },
  { $group: { _id: "$cache_code", trovate: { $sum: 1 } } }, // Riduce da N log a M cache distinte
  //Sub-pipeline nel $lookup per proiettare subito solo il campo 'country' ed evitare di trasferire documenti interi
  { $lookup: { from: "caches", localField: "_id", foreignField: "_id", as: "cache",
               pipeline: [{ $project: { _id: 0, country: 1 } }] } },
  { $unwind: "$cache" }, //Trasforma l'array di 1 elemento restituito dal $lookup in oggetto piatto (e scarta eventuali log orfani)
  { $group: { _id: "$cache.country", trovate: { $sum: "$trovate" }, cache_trovate: { $sum: 1 } } },
  { $sort: { trovate: -1, _id: 1 } },
  { $limit: 10 },
];

//esegue il $lookup su ogni singolo log del 2025 prima di raggruppare
const A2_lookup_prima = [
  A2[0],
  { $lookup: { from: "caches", localField: "cache_code", foreignField: "_id", as: "cache",
               pipeline: [{ $project: { _id: 0, country: 1 } }] } },
  { $unwind: "$cache" },
  { $group: { _id: { paese: "$cache.country", cache: "$cache_code" }, trovate: { $sum: 1 } } },
  { $group: { _id: "$_id.paese", trovate: { $sum: "$trovate" }, cache_trovate: { $sum: 1 } } },
  { $sort: { trovate: -1, _id: 1 } },
  { $limit: 10 },
];

const a2 = confronta("logs", A2, A2_lookup_prima);
const lookupFatti = db.logs.aggregate([A2[0], A2[1], { $count: "n" }]).toArray()[0];
const logNel2025 = db.logs.countDocuments(A2[0].$match);

risultato.A2 = {
  titolo: "Paesi con piu' ritrovamenti nel 2025 (UTC)",
  pipeline: A2,
  millisecondi_mediana: a2.millisecondi_mediana,
  millisecondi_esecuzioni: a2.millisecondi_esecuzioni,
  risultati: a2.risultati,
  variante_lookup_prima_del_group: { pipeline: A2_lookup_prima, ...a2.variante },
  //dimostra il risparmio di operazioni di join (M cache vs N log)
  lookup_eseguiti: { ordine_scelto: lookupFatti ? lookupFatti.n : 0, variante: logNel2025 },
};
print(`A2: mediana ${a2.millisecondi_mediana} ms (variante ${a2.variante.millisecondi_mediana} ms), ` +
      `lookup ${risultato.A2.lookup_eseguiti.ordine_scelto} invece di ${logNel2025}, stesso risultato: ${a2.variante.stesso_risultato}`);

//A3: Filtraggio anticipato ($match) prima dell'esplosione degli array ($unwind)
//filtra subito le cache disponibili il cui primo log recente è "Didn't find it"
const A3 = [
  { $match: { status: "Available", "recent_logs.0.type": "Didn't find it" } },
  //Srotola l'array recent_logs tenendo traccia dell'indice posizionale (0, 1, 2...)
  { $unwind: { path: "$recent_logs", includeArrayIndex: "posizione" } },
  //Mantiene solo i primi 3 elementi dell'array (gli ultimi 3 log in ordine cronologico inverso)
  { $match: { posizione: { $lt: 3 } } },
  //Ricompatta per cache contando quanti dei 3 log sono "Didn't find it"
  { $group: {
      _id: "$_id",
      paese: { $first: "$country" },
      nome: { $first: "$name" },
      dnf: { $sum: { $cond: [{ $eq: ["$recent_logs.type", "Didn't find it"] }, 1, 0] } },
      ultimo_log: { $max: "$recent_logs.date" }
  } },
  //Seleziona solo le cache in cui tutti e 3 i log erano DNF
  { $match: { dnf: 3 } },
  { $sort: { ultimo_log: -1, _id: 1 } },
];

//mette $unwind come primo stage, costringendo a srotolare tutti gli array
const A3_unwind_prima = [
  { $unwind: { path: "$recent_logs", includeArrayIndex: "posizione" } },
  { $match: { status: "Available", posizione: { $lt: 3 } } },
  A3[3], A3[4], A3[5],
];

const a3 = confronta("caches", A3, A3_unwind_prima);
const perPaese = a3.risultati.reduce((o, r) => { o[r.paese || "senza paese"] = (o[r.paese || "senza paese"] || 0) + 1; return o; }, {});

risultato.A3 = {
  titolo: "Cache disponibili con gli ultimi 3 log 'Didn't find it'",
  pipeline: A3,
  millisecondi_mediana: a3.millisecondi_mediana,
  millisecondi_esecuzioni: a3.millisecondi_esecuzioni,
  cache: a3.risultati.length,
  per_paese: perPaese,
  prime_20: a3.risultati.slice(0, 20),
  variante_unwind_prima_del_match: { pipeline: A3_unwind_prima, ...a3.variante },
  documenti_dopo_il_primo_match: db.caches.countDocuments(A3[0].$match),
  //Confronta quanti elementi d'array vengono generati in memoria nelle due versioni
  elementi_srotolati: {
    ordine_scelto: db.caches.aggregate([{ $match: A3[0].$match }, { $group: { _id: null, n: { $sum: { $size: "$recent_logs" } } } }]).toArray()[0].n,
    variante: db.caches.aggregate([{ $match: { status: "Available" } }, { $group: { _id: null, n: { $sum: { $size: "$recent_logs" } } } }]).toArray()[0].n,
  },
  //Ispeziona il Query Planner per mostrare come l'ottimizzatore di MongoDB riordina automaticamente il filtro status: "Available" (predicate pushdown)
  explain_variante: db.caches.explain("queryPlanner").aggregate(A3_unwind_prima).stages.map((st) => {
    const k = Object.keys(st).find((x) => x.startsWith("$"));
    return k === "$cursor" ? { $cursor: { parsedQuery: st.$cursor.queryPlanner.parsedQuery } } : { [k]: st[k] };
  }),
};
print(`A3: ${a3.risultati.length} cache, mediana ${a3.millisecondi_mediana} ms (variante ${a3.variante.millisecondi_mediana} ms), ` +
      `stesso risultato: ${a3.variante.stesso_risultato}`);

//Salva l'intero report in formato Extended JSON leggibile
fs.writeFileSync(path.join(__dirname, "aggregation_output.json"), EJSON.stringify(risultato, null, 1, { relaxed: true }) + "\n", "utf8");
print(`scritto ${path.join(__dirname, "aggregation_output.json")}`);