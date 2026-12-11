// Effetto degli indici misurato con explain("executionStats") - Data Management GeoCache Project
//
// Uso (dalla cartella homework1/Gruppo A del repository, dopo l'import e i validatori):
//     mongosh "mongodb://localhost:27017/opencaching" explain/misura_explain.js
//
// 1. Verifica che sulle collezioni ci siano solo gli indici su _id (cancella quelli di
//    indexes/indici.json e le due alternative qui sotto, se sono rimasti da un'esecuzione precedente).
// 2. Ricava dai dati i parametri delle query (nessun valore scelto a mano, tranne i filtri di OP5).
// 3. Esegue ogni query con explain("executionStats") prima degli indici, crea gli indici di
//    indexes/indici.json e ripete le stesse query.
// 4. Misura due alternative, poi le cancella:
//    - l'indice scartato per OP4, { user_id, type, date, _id };
//    - per OP5 lo stesso indice con l'ordine Equality-Range-Sort invece di Equality-Sort-Range.
// Ogni explain viene eseguito 3 volte: si salva per intero l'ultimo e si riporta la mediana dei tempi.
//
// Scrive explain/<misura>.json (explain completi), explain/riepilogo.json e indexes/stats_<collezione>.json.

const fs = require("fs");
const path = require("path");
const CARTELLA = __dirname;
const CARTELLA_INDICI = path.join(__dirname, "..", "indexes");
const RIPETIZIONI = 3;
const RAGGIO_M = 5000;

const indici = JSON.parse(fs.readFileSync(path.join(CARTELLA_INDICI, "indici.json"), "utf8"));
const ALTERNATIVE = [
  { collezione: "logs", nome: "scartato_user_id_type_date_id", chiave: { user_id: 1, type: 1, date: -1, _id: -1 } },
  { collezione: "caches", nome: "confronto_op5_ordine_ERS",
    chiave: { country: 1, status: 1, type: 1, difficulty: 1, terrain: 1, recommendations: -1, founds: -1 } },
];
// nomi della versione 1.0 (indici senza _id in coda): se presenti vengono cancellati anche loro
const NOMI_PRECEDENTI = ["op2_cache_code_date", "op4_user_id_date", "scartato_user_id_type_date"];
const GESTITI = new Set([...indici, ...ALTERNATIVE].map((i) => i.nome).concat(NOMI_PRECEDENTI));

function salva(nome, oggetto) {
  fs.writeFileSync(path.join(CARTELLA, `${nome}.json`), EJSON.stringify(oggetto, null, 1, { relaxed: true }) + "\n", "utf8");
}

// ---------------------------------------------------------------- stato di partenza
for (const c of ["caches", "logs", "users"]) {
  for (const i of db.getCollection(c).getIndexes()) {
    if (i.name === "_id_") continue;
    if (!GESTITI.has(i.name)) {
      throw new Error(`${c} ha l'indice '${i.name}', che questo script non gestisce: cancellalo prima di misurare`);
    }
    db.getCollection(c).dropIndex(i.name);
    print(`cancellato ${c}.${i.name} (da un'esecuzione precedente)`);
  }
}

// ---------------------------------------------------------------- parametri dai dati
print("parametri delle query ...");
const cella = db.caches.aggregate([
  { $match: { status: "Available", location: { $exists: true } } },
  { $project: { lon: { $arrayElemAt: ["$location.coordinates", 0] }, lat: { $arrayElemAt: ["$location.coordinates", 1] } } },
  { $group: { _id: { x: { $floor: { $multiply: ["$lon", 10] } }, y: { $floor: { $multiply: ["$lat", 10] } } },
              cache: { $sum: 1 }, lon: { $avg: "$lon" }, lat: { $avg: "$lat" } } },
  { $sort: { cache: -1 } },
  { $limit: 1 },
]).next();
const punto = { type: "Point", coordinates: [Math.round(cella.lon * 1e6) / 1e6, Math.round(cella.lat * 1e6) / 1e6] };

const cacheTop = db.logs.aggregate([
  { $group: { _id: "$cache_code", log: { $sum: 1 } } },
  { $sort: { log: -1 } },
  { $limit: 1 },
], { allowDiskUse: true }).next();
// ultimo elemento mostrato nella scheda: la pagina successiva parte da (date, _id) di questo log
const ventesimo = db.caches.findOne({ _id: cacheTop._id }, { u: { $arrayElemAt: ["$recent_logs", -1] } }).u;

const utenteTop = db.users.find({}, { logs_total: 1 }).sort({ logs_total: -1 }).limit(1).next();

const parametri = {
  OP1: { punto, raggio_m: RAGGIO_M, origine: "centro della cella di 0,1° x 0,1° con piu' cache disponibili",
         cache_disponibili_nella_cella: cella.cache },
  OP2: { cache_code: cacheTop._id, log_della_cache: cacheTop.log, dopo: { date: ventesimo.date, log_id: ventesimo.log_id },
         origine: "cache con piu' log; 'mostra altri' parte da (date, log_id) del 20esimo elemento di recent_logs" },
  OP4: { user_id: utenteTop._id, logs_total: utenteTop.logs_total, tipo_filtrato: "Didn't find it",
         origine: "utente con piu' log" },
  OP5: { country: "PL", status: "Available", type: "Traditional", difficulty_max: 2, terrain_max: 2,
         origine: "la combinazione paese/stato/tipo piu' numerosa (47.306 cache); difficolta' e terreno fino a 2 scelti come esempio" },
};
printjson(parametri);

// ---------------------------------------------------------------- query
const Q = {
  OP1_within: () => db.caches.find({ status: "Available",
    location: { $geoWithin: { $centerSphere: [punto.coordinates, RAGGIO_M / 6378100] } } }),
  OP1_near: () => db.caches.find({ status: "Available",
    location: { $near: { $geometry: punto, $maxDistance: RAGGIO_M } } }).limit(20),
  // paginazione per chiave (date, _id): con la sola data si perderebbero i log con la stessa data dell'ultimo mostrato
  OP2_mostra_altri: () => db.logs.find({ cache_code: cacheTop._id,
    $or: [{ date: { $lt: ventesimo.date } }, { date: ventesimo.date, _id: { $lt: ventesimo.log_id } }] })
    .sort({ date: -1, _id: -1 }).limit(20),
  OP4_storico: () => db.logs.find({ user_id: utenteTop._id }).sort({ date: -1, _id: -1 }).limit(20),
  OP4_storico_per_tipo: () => db.logs.find({ user_id: utenteTop._id, type: "Didn't find it" }).sort({ date: -1, _id: -1 }).limit(20),
  OP5_ricerca: () => db.caches.find({ country: "PL", status: "Available", type: "Traditional",
    difficulty: { $lte: 2 }, terrain: { $lte: 2 } }).sort({ recommendations: -1, founds: -1 }).limit(20),
};

function stadi(piano) {
  const out = [];
  (function visita(n) {
    if (!n) return;
    out.push(n.stage);
    visita(n.inputStage);
    (n.inputStages || []).forEach(visita);
  })(piano.queryPlan || piano);
  return out;
}

function mediana(v) {
  const s = [...v].sort((a, b) => a - b);
  return s[Math.floor(s.length / 2)];
}

const misure = {};
function misura(nomeQuery, fase, hint) {
  const chiave = `${nomeQuery}_${fase}`;
  const tempi = [];
  let ultimo = null;
  try {
    for (let k = 0; k < RIPETIZIONI; k++) {
      let cursore = Q[nomeQuery]();
      if (hint) cursore = cursore.hint(hint);
      ultimo = cursore.explain("executionStats");
      tempi.push(ultimo.executionStats.executionTimeMillis);
    }
  } catch (e) {
    misure[chiave] = { errore: e.message, codice: e.code };
    salva(chiave, { errore: e.message, codice: e.code, codeName: e.codeName });
    print(`${chiave.padEnd(34)} errore: ${e.message}`);
    return;
  }
  const s = ultimo.executionStats;
  const piano = ultimo.queryPlanner.winningPlan;
  misure[chiave] = {
    stadi: stadi(piano),
    indice: (JSON.stringify(piano).match(/"indexName":"([^"]+)"/) || [])[1] || null,
    nReturned: s.nReturned,
    totalKeysExamined: s.totalKeysExamined,
    totalDocsExamined: s.totalDocsExamined,
    executionTimeMillis_mediana: mediana(tempi),
    executionTimeMillis_esecuzioni: tempi,
    file: `explain/${chiave}.json`,
  };
  salva(chiave, ultimo);
  const m = misure[chiave];
  print(`${chiave.padEnd(34)} ${m.stadi.join(" < ").padEnd(46)} keys ${String(m.totalKeysExamined).padStart(8)} ` +
        `docs ${String(m.totalDocsExamined).padStart(8)} n ${String(m.nReturned).padStart(4)} ms ${m.executionTimeMillis_mediana}`);
}

function crea(i) {
  const t0 = Date.now();
  db.getCollection(i.collezione).createIndex(i.chiave, { name: i.nome });
  return Math.round((Date.now() - t0) / 100) / 10;
}

function dimensioniIndici(c) {
  return db.getCollection(c).aggregate([{ $collStats: { storageStats: {} } }]).next().storageStats.indexSizes;
}

// ---------------------------------------------------------------- prima
print("\nPRIMA degli indici");
for (const q of Object.keys(Q)) misura(q, "prima");

// ---------------------------------------------------------------- creazione
print("\ncreazione degli indici");
const creazione = {};
for (const i of indici) {
  creazione[i.nome] = { collezione: i.collezione, chiave: i.chiave, operazioni: i.operazioni, secondi: crea(i) };
  print(`  ${i.collezione}.${i.nome}: ${creazione[i.nome].secondi} s`);
}

// ---------------------------------------------------------------- dopo
print("\nDOPO gli indici");
for (const q of Object.keys(Q)) misura(q, "dopo");

// ---------------------------------------------------------------- alternative
print("\nalternative (create, misurate con hint e cancellate)");
const alternative = {};
for (const a of ALTERNATIVE) {
  const secondi = crea(a);
  const dimensione = dimensioniIndici(a.collezione)[a.nome];
  if (a.collezione === "logs") {
    misura("OP4_storico_per_tipo", "indice_scartato", a.nome);
    misura("OP4_storico", "indice_scartato", a.nome);
  } else {
    misura("OP5_ricerca", "ordine_ERS", a.nome);
  }
  db.getCollection(a.collezione).dropIndex(a.nome);
  alternative[a.nome] = { collezione: a.collezione, chiave: a.chiave, secondi_creazione: secondi, byte: dimensione };
}

// ---------------------------------------------------------------- dimensioni e stats
const dimensioni = {};
for (const c of ["caches", "logs", "users"]) {
  dimensioni[c] = dimensioniIndici(c);
  fs.writeFileSync(path.join(CARTELLA_INDICI, `stats_${c}.json`),
    EJSON.stringify(db.getCollection(c).stats(), null, 1, { relaxed: true }) + "\n", "utf8");
}

salva("riepilogo", {
  script: "misura_explain.js v1.1",
  eseguito_il: new Date(),
  server: db.version(),
  database: db.getName(),
  ripetizioni_per_misura: RIPETIZIONI,
  parametri,
  creazione_indici: creazione,
  dimensioni_indici_byte: dimensioni,
  alternative,
  misure,
});
print(`\nscritti explain/riepilogo.json, ${Object.keys(misure).length} explain in explain/ e indexes/stats_*.json`);
