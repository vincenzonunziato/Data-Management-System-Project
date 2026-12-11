// Misura le versioni MongoDB delle operazioni confrontate con Cypher (homework 2, Indiana Json).
// Parametri: gli stessi delle query Cypher (../neo4j/queries/parametri.json).
//
// Per ogni operazione:
//   - explain("executionStats") di ogni query che la compone, salvato intero in explain/<ID>__<parte>.json
//     e riassunto nell'output (stage, indici usati, chiavi e documenti esaminati, collection scan);
//   - un'esecuzione a vuoto e tre misurate: mediana in ms, come per PROFILE in Neo4j;
//   - tutte le righe dell'ultima esecuzione in risultati/<ID>.json, per neo4j/profile/confronta_risultati.py.
// Le proiezioni e gli ordinamenti sono gli stessi delle query Cypher, così i risultati si
// confrontano riga per riga. Alla fine un esperimento in più (indici_extra) misura B-OP3 (AGG2)
// e G4 con indici temporanei su geokrety.gk_id e owner_id, che il modello dell'homework 1 non ha.
//
// Uso (dalla cartella homework2/mongodb, con gli indici dell'homework 1 già creati):
//     mongosh "mongodb://localhost:27017/geocaching_hw2" misura_query.js
const fs = require("fs");
const path = require("path");
const QUI = __dirname;
for (const f of ["G1.js", "G2.js", "G3.js", "G4.js"]) load(path.join(QUI, f));
const p = JSON.parse(fs.readFileSync(path.join(QUI, "..", "neo4j", "queries", "parametri.json"), "utf8"));
const CARTELLA_EXPLAIN = path.join(QUI, "explain");
fs.mkdirSync(CARTELLA_EXPLAIN, { recursive: true });
const RIPETIZIONI = 3;
const mediana = (v) => [...v].sort((a, b) => a - b)[Math.floor(v.length / 2)];
const ES = "executionStats";

// ---------------------------------------------------------------- query
const A2 = [
  { $match: { type: "Found it", date: { $gte: ISODate(p.A2.da), $lt: ISODate(p.A2.a) } } },
  { $group: { _id: "$cache_code", trovate: { $sum: 1 } } },
  { $lookup: { from: "caches", localField: "_id", foreignField: "_id", as: "cache",
               pipeline: [{ $project: { _id: 0, country: 1 } }] } },
  { $unwind: "$cache" },
  { $group: { _id: "$cache.country", trovate: { $sum: "$trovate" }, cache_trovate: { $sum: 1 } } },
  { $sort: { trovate: -1, _id: 1 } },
  { $limit: 10 },
];
const AGG2 = [
  { $match: { user_id: p["B-OP3"].user_id } },
  { $sort: { date: -1, gk_id: 1, seq: -1 } },   // a parità di data decidono GeoKret e seq
  { $limit: 5 },
  { $lookup: { from: "geokrety", localField: "gk_id", foreignField: "gk_id", as: "geokret_info" } },
  { $unwind: "$geokret_info" },
  { $project: { _id: 0, date: 1, type: 1, waypoint: 1, gk_id: 1, seq: 1, gk_code: "$geokret_info.gk_code",
                gk_type: "$geokret_info.type", stato_attuale: "$geokret_info.state" } },
];
const o1 = p["A-OP1"], o4 = p["A-OP4"], b1 = p["B-OP1"], b2 = p["B-OP2"];
const F = {
  op1: () => db.caches.find({ status: "Available", location: { $near: {
           $geometry: { type: "Point", coordinates: [o1.lon, o1.lat] }, $maxDistance: o1.raggio_m } } },
         { name: 1, type: 1 }).limit(20),
  op2: () => db.caches.find({ _id: p["A-OP2"].code },
         { name: 1, type: 1, status: 1, difficulty: 1, terrain: 1, founds: 1, "recent_logs.log_id": 1,
           "recent_logs.type": 1, "recent_logs.date": 1, "recent_logs.user_id": 1 }).limit(1),
  op4_utente: () => db.users.find({ _id: o4.user_id }, { logs_total: 1, founds: 1, first_log: 1, last_log: 1 }).limit(1),
  op4_storico: () => db.logs.find({ user_id: o4.user_id }, { _id: 1, date: 1, type: 1, cache_code: 1 })
         .sort({ date: -1, _id: -1 }).limit(20),
  b1: () => db.gk_moves.find({ gk_id: b1.gk_id, date: { $gte: ISODate(b1.da), $lte: ISODate(b1.a) },
           type: { $in: ["drop", "grab", "dip"] } },
         { _id: 0, seq: 1, date: 1, type: 1, waypoint: 1, distance_km: 1 }).sort({ date: 1, seq: 1 }).skip(5).limit(5),
  b2: () => db.gk_moves.find({ location: { $geoWithin: { $centerSphere: [[b2.lon, b2.lat], b2.raggio_m / 6378100] } },
           elevation_m: { $gte: 100 }, location_origin: { $ne: "previous_event" } },
         { _id: 0, gk_id: 1, seq: 1, date: 1, type: 1, elevation_m: 1, location_origin: 1, "location.coordinates": 1 })
         .sort({ date: -1, gk_id: 1, seq: 1 }).limit(5),
};

// Ogni operazione: come eseguirla e quali query spiegare (nome della parte, funzione che dà l'explain).
function g1(code) {
  return { esegui: () => G1(code), spiega: () => {
    const utenti = G1_utenti(code);
    return [["utenti", db.logs.explain(ES).distinct("user_id", { cache_code: code, type: "Found it" })],
            ["cache_comuni", db.logs.explain(ES).aggregate(G1_pipeline(code, utenti), { allowDiskUse: true })]];
  } };
}
function g2(gk) {
  return { esegui: () => G2(gk), spiega: () => [["viaggio", db.gk_moves.explain(ES).aggregate(G2_pipeline(gk))]] };
}
function g4(user) {
  return { esegui: () => G4(user), spiega: () => {
    const gk = G4_gk(user);
    return [["geokrety", db.geokrety.find({ owner_id: user }, { _id: 0, gk_id: 1 }).explain(ES)],
            ["permanenze", db.gk_moves.explain(ES).aggregate(G4_pipeline(gk), { allowDiskUse: true })]];
  } };
}
const Q = {
  "A-OP1": { esegui: () => F.op1().toArray(), spiega: () => [["find", F.op1().explain(ES)]] },
  "A-OP2": { esegui: () => F.op2().toArray(), spiega: () => [["find", F.op2().explain(ES)]] },
  "A-OP4": { esegui: () => F.op4_utente().toArray().concat(F.op4_storico().toArray()),
             spiega: () => [["utente", F.op4_utente().explain(ES)], ["storico", F.op4_storico().explain(ES)]] },
  "A2": { esegui: () => db.logs.aggregate(A2, { allowDiskUse: true }).toArray(),
          spiega: () => [["aggregate", db.logs.explain(ES).aggregate(A2, { allowDiskUse: true })]] },
  "B-OP1": { esegui: () => F.b1().toArray(), spiega: () => [["find", F.b1().explain(ES)]] },
  "B-OP2": { esegui: () => F.b2().toArray(), spiega: () => [["find", F.b2().explain(ES)]] },
  "AGG2": { esegui: () => db.gk_moves.aggregate(AGG2).toArray(),
            spiega: () => [["aggregate", db.gk_moves.explain(ES).aggregate(AGG2)]] },
  "G1_tipica": g1(p.G1.tipica.code),
  "G1_pesante": g1(p.G1.pesante.code),
  "G2_tipico": g2(p.G2.tipico.gk_id),
  "G2_pesante": g2(p.G2.pesante.gk_id),
  "G3_raggiungibili": { esegui: () => [G3_raggiungibili(p.G3.partenza)],
    spiega: () => [["graphLookup", db.caches.explain(ES).aggregate(G3_raggiungibili_pipeline(p.G3.partenza))]] },
  "G3_cammino": { esegui: () => [G3_cammino(p.G3.partenza, p.G3.arrivo)],
    spiega: () => {
      const r = G3_cammino(p.G3.partenza, p.G3.arrivo);   // l'explain è quello dell'ultimo livello
      return [["graphLookup", db.caches.explain(ES).aggregate(G3_cammino_pipeline(p.G3.partenza, r.profondita_graphlookup),
                                                                { allowDiskUse: true })]];
    } },
  "G4_tipico": g4(p.G4.tipico.user_id),
  "G4_pesante": g4(p.G4.pesante.user_id),
};

// ---------------------------------------------------------------- riassunto di un explain
// i contatori di $lookup sono NumberLong: in mongosh arrivano come oggetti Long, non come numeri
const numero = (v) => (typeof v === "number" ? v : (v && typeof v.toNumber === "function" ? v.toNumber() : null));
function riassumi(ex) {
  const r = { stage: [], indici: new Set(), chiavi_esaminate: 0, documenti_esaminati: 0, collection_scan: 0 };
  function stadiPiano(o) {                       // stage del piano vincente, dall'alto in basso
    if (Array.isArray(o)) return o.forEach(stadiPiano);
    if (!o || typeof o !== "object") return;
    if (typeof o.stage === "string") { r.stage.push(o.stage); if (o.stage === "COLLSCAN") r.collection_scan += 1; }
    if (o.indexName) r.indici.add(o.indexName);
    for (const k of ["inputStage", "inputStages", "queryPlan"]) if (o[k]) stadiPiano(o[k]);
  }
  function visita(o) {
    if (Array.isArray(o)) return o.forEach(visita);
    if (!o || typeof o !== "object") return;
    for (const [k, v] of Object.entries(o)) {
      if (k === "rejectedPlans" || k === "allPlansExecution" || k === "slotBasedPlan") continue;
      if (k === "winningPlan") { stadiPiano(v); continue; }
      if (k === "totalKeysExamined" && numero(v) !== null) r.chiavi_esaminate += numero(v);
      if (k === "totalDocsExamined" && numero(v) !== null) r.documenti_esaminati += numero(v);
      if (k === "collectionScans" && numero(v) !== null) r.collection_scan += numero(v);
      if (k === "indexesUsed" && Array.isArray(v)) v.forEach((i) => r.indici.add(i));
      visita(v);
    }
  }
  visita(ex);
  // per un aggregate: gli stage della pipeline al primo livello, dopo quelli della query iniziale
  if (Array.isArray(ex.stages)) {
    for (const st of ex.stages) {
      const k = Object.keys(st).find((x) => x.startsWith("$") && x !== "$cursor");
      if (k) r.stage.push(k);
    }
  }
  if (ex.executionStats) r.n_restituiti = ex.executionStats.nReturned;
  r.indici = [...r.indici];
  return r;
}

// Impronta di gk_hops, calcolata come quella di GK_HOP in neo4j/schema/esegui_verifiche.py:
// numero di archi, somme dei contatori e SHA-256 delle righe ordinate "da|a|geokrety|passaggi|primo|ultimo"
// (date in secondi dal 1970).
function improntaGkHops() {
  const crypto = require("crypto");
  const righe = [];
  let g = 0, pa = 0;
  db.gk_hops.find({}, { _id: 0, da: 1, a: 1, geokrety: 1, passaggi: 1, primo: 1, ultimo: 1 }).forEach((x) => {
    const sec = (d) => Math.floor(d.getTime() / 1000);
    righe.push(`${x.da}|${x.a}|${x.geokrety}|${x.passaggi}|${sec(x.primo)}|${sec(x.ultimo)}`);
    g += Number(x.geokrety); pa += Number(x.passaggi);
  });
  righe.sort();
  return { archi: righe.length, somma_geokrety: g, somma_passaggi: pa,
           sha256: crypto.createHash("sha256").update(righe.join("\n"), "utf8").digest("hex") };
}

// ---------------------------------------------------------------- esecuzione
// Con la variabile d'ambiente SOLO (per esempio SOLO=G3_cammino) si rimisurano solo quelle
// operazioni: l'output esistente viene aggiornato e gk_hops non viene ricostruita se c'è già.
const FILE_OUTPUT = path.join(QUI, "misura_query_output.json");
const SOLO = (process.env.SOLO || "").split(",").map((x) => x.trim()).filter((x) => x);
let out;
if (SOLO.length && fs.existsSync(FILE_OUTPUT)) {
  out = EJSON.parse(fs.readFileSync(FILE_OUTPUT, "utf8"));
  out.rimisurate = { il: new Date(), operazioni: SOLO };
} else {
  out = { script: "misura_query.js", eseguito_il: new Date(), server: db.version(), database: db.getName(),
          ripetizioni: RIPETIZIONI, indici: {}, misure: {} };
}
for (const c of ["caches", "logs", "users", "geokrety", "gk_moves", "gk_users", "osm_links"]) {
  out.indici[c] = db.getCollection(c).getIndexes().map((i) => i.name);
}
let t0 = Date.now();
if (!(SOLO.length && db.gk_hops.estimatedDocumentCount() > 0)) {
  out.gk_hops = { documenti: G3_costruisci_gk_hops(), secondi_per_costruirla: (Date.now() - t0) / 1000 };
  print(`gk_hops: ${out.gk_hops.documenti} documenti in ${out.gk_hops.secondi_per_costruirla} s`);
  out.gk_hops.impronta = improntaGkHops();
  print(`gk_hops impronta: ${JSON.stringify(out.gk_hops.impronta)}`);
}

for (const [id, q] of Object.entries(Q)) {
  if (SOLO.length && !SOLO.includes(id)) continue;
  try {
    const spiegazioni = {};
    for (const [parte, ex] of q.spiega()) {
      fs.writeFileSync(path.join(CARTELLA_EXPLAIN, `${id}__${parte}.json`), EJSON.stringify(ex, null, 1, { relaxed: true }));
      spiegazioni[parte] = { file: `explain/${id}__${parte}.json`, ...riassumi(ex) };
    }
    q.esegui();
    const tempi = [];
    let r = null;
    for (let k = 0; k < RIPETIZIONI; k++) {
      t0 = Date.now();
      r = q.esegui();
      tempi.push(Date.now() - t0);
    }
    fs.mkdirSync(path.join(QUI, "risultati"), { recursive: true });
    fs.writeFileSync(path.join(QUI, "risultati", `${id}.json`), EJSON.stringify(r, null, 1, { relaxed: true }));
    out.misure[id] = { ms_mediana: mediana(tempi), ms_esecuzioni: tempi, righe: r.length,
                       explain: spiegazioni, file_risultati: `risultati/${id}.json` };
    const sintesi = Object.entries(spiegazioni).map(([k, s]) =>
      `${k}: chiavi ${s.chiavi_esaminate}, doc ${s.documenti_esaminati}, indici ${s.indici.join("+") || "nessuno"}`).join(" | ");
    print(`${id}: ${r.length} righe, ${mediana(tempi)} ms | ${sintesi}`);
  } catch (e) {
    out.misure[id] = { errore: String(e) };
    print(`${id}: errore ${e}`);
  }
}
// ---------------------------------------------------------------- esperimento in più
// Il modello MongoDB dell'homework 1 non indicizza geokrety.gk_id né geokrety.owner_id: B-OP3 (AGG2)
// e G4 fanno collection scan su geokrety. Si creano due indici temporanei, si rimisurano quelle
// operazioni e si tolgono gli indici, per separare l'effetto del modello da quello degli indici.
if (!SOLO.length || SOLO.includes("indici_extra")) {
  const extra = [["gk_id", "extra_gk_id"], ["owner_id", "extra_owner_id"]];
  out.indici_extra = { indici: extra.map(([k, n]) => `geokrety.${k} (${n})`), misure: {} };
  try {
    for (const [k, n] of extra) {
      t0 = Date.now();
      db.geokrety.createIndex({ [k]: 1 }, { name: n });
      out.indici_extra[`secondi_${n}`] = (Date.now() - t0) / 1000;
    }
    for (const id of ["AGG2", "G4_tipico", "G4_pesante"]) {
      const q = Q[id];
      const spiegazioni = {};
      for (const [parte, ex] of q.spiega()) {
        fs.writeFileSync(path.join(CARTELLA_EXPLAIN, `${id}_indici_extra__${parte}.json`),
                         EJSON.stringify(ex, null, 1, { relaxed: true }));
        spiegazioni[parte] = { file: `explain/${id}_indici_extra__${parte}.json`, ...riassumi(ex) };
      }
      q.esegui();
      const tempi = [];
      let r = null;
      for (let k = 0; k < RIPETIZIONI; k++) {
        t0 = Date.now();
        r = q.esegui();
        tempi.push(Date.now() - t0);
      }
      out.indici_extra.misure[id] = { ms_mediana: mediana(tempi), ms_esecuzioni: tempi, righe: r.length, explain: spiegazioni };
      print(`${id} con indici extra: ${r.length} righe, ${mediana(tempi)} ms`);
    }
  } catch (e) {
    out.indici_extra.errore = String(e);
    print(`indici extra: errore ${e}`);
  } finally {
    for (const [, n] of extra) {
      try { db.geokrety.dropIndex(n); } catch (e) { /* indice non creato */ }
    }
  }
}

fs.writeFileSync(FILE_OUTPUT, EJSON.stringify(out, null, 1, { relaxed: true }));
// copia di ogni esecuzione: i tempi delle query pesanti cambiano tra un'esecuzione e l'altra
const STORICO = path.join(QUI, "storico");
fs.mkdirSync(STORICO, { recursive: true });
fs.writeFileSync(path.join(STORICO, `misura_query_${new Date().toISOString().replace(/[:.]/g, "-")}.json`),
                 EJSON.stringify(out, null, 1, { relaxed: true }));
print("scritto misura_query_output.json");
