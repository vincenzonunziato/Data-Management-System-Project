// Scenario CRUD sui dati reali, con ripristino e verifica - Data Management GeoCache Project
//
// Uso (dalla cartella homework1/Gruppo A del repository, dopo validatori e indici):
//     mongosh "mongodb://localhost:27017/opencaching" crud/scenario.js
//
// Esegue le operazioni di crud/operazioni.js su cache e utenti reali, con log e un utente di prova
// dai codici inesistenti:
//   1. OP3 registra un "Found it" raccomandato (insertOne, $push con $sort/$slice, $inc, $max, upsert)
//   2. OP3 lo corregge in "Didn't find it" (findOneAndUpdate, update dell'elemento con arrayFilters)
//   3. OP3 lo cancella                     (findOneAndDelete, $pull, riempimento di recent_logs)
//   4. OP3 con un utente nuovo             (l'upsert crea il documento in users)
//   5. OP6 sposta un GeoKret e lo riporta  ($pull e $push)
//   6. letture OP1, OP2 (con "mostra altri" fino alla fine), OP4, OP5
// Dopo ogni gruppo di scritture confronta i documenti toccati con la copia presa all'inizio:
// devono tornare identici. In ogni caso, alla fine, cancella i documenti di prova e, se serve,
// rimette le copie iniziali. Scrive crud/scenario_output.json.

const fs = require("fs");
const path = require("path");
load(path.join(__dirname, "operazioni.js"));

const ID_LOG_1 = "000000000000000000000000000c0d01";
const ID_LOG_2 = "000000000000000000000000000c0d02";
const ID_UTENTE_NUOVO = "000000000000000000000000000c0de0";

for (const [c, id] of [["logs", ID_LOG_1], ["logs", ID_LOG_2], ["users", ID_UTENTE_NUOVO]]) {
  if (db.getCollection(c).findOne({ _id: id }, { _id: 1 })) throw new Error(`${c} contiene gia' ${id}`);
}

// Copia con le chiavi in ordine, per confrontare due documenti senza dipendere dall'ordine dei campi
function canonico(v) {
  if (Array.isArray(v)) return v.map(canonico);
  if (v instanceof Date) return { $date: v.getTime() };
  if (v && typeof v === "object" && !(v._bsontype)) {
    return Object.keys(v).sort().reduce((o, k) => { o[k] = canonico(v[k]); return o; }, {});
  }
  return v;
}
function uguale(a, b) { return EJSON.stringify(canonico(a)) === EJSON.stringify(canonico(b)); }
function differenze(a, b) {
  const k = new Set([...Object.keys(a || {}), ...Object.keys(b || {})]);
  return [...k].filter((x) => !uguale((a || {})[x], (b || {})[x]));
}

// ---------------------------------------------------------------- documenti reali
// Cache disponibile con 20 elementi in recent_logs e altri log oltre questi (per provare il riempimento)
const cache = db.caches.find({ status: "Available", node: "PL", "recent_logs.19": { $exists: true },
  founds: { $gt: 30 }, location: { $exists: true } }).sort({ _id: 1 }).limit(1).next();
const utenteId = cache.recent_logs[0].user_id;
// Cache disponibile con almeno due GeoKrety: si sposta l'ultimo (riportandolo, l'ordine resta lo stesso)
const cacheGk = db.caches.find({ status: "Available", "geokrety.1": { $exists: true }, _id: { $ne: cache._id } })
  .sort({ _id: 1 }).limit(1).next();
const gk = cacheGk.geokrety[cacheGk.geokrety.length - 1];

const copie = {
  cache: db.caches.findOne({ _id: cache._id }),
  utente: db.users.findOne({ _id: utenteId }),
  cacheGk: db.caches.findOne({ _id: cacheGk._id }),
};
const passi = [];
function registra(passo, dati) { passi.push({ passo, ...dati }); print(`${passo}: ${EJSON.stringify(dati, { relaxed: true }).slice(0, 220)}`); }
function stato() {
  const c = db.caches.findOne({ _id: cache._id }, { founds: 1, notfounds: 1, recommendations: 1, last_found: 1, recent_logs: 1 });
  const u = db.users.findOne({ _id: utenteId });
  return {
    cache: { founds: c.founds, notfounds: c.notfounds, recommendations: c.recommendations, last_found: c.last_found, recent_logs: c.recent_logs.length,
             primo_recente: c.recent_logs[0] && { log_id: c.recent_logs[0].log_id, type: c.recent_logs[0].type } },
    utente: { logs_total: u.logs_total, founds: u.founds, first_log: u.first_log, last_log: u.last_log },
  };
}

const risultato = {
  script: "scenario.js v1.1", eseguito_il: new Date(), server: db.version(), database: db.getName(),
  documenti_usati: { cache: cache._id, utente: utenteId, cache_con_geokrety: cacheGk._id, geokret: gk.gk_code },
};

try {
  registra("0 stato iniziale", stato());

  // 1-3: un log registrato, corretto e cancellato
  const log1 = { _id: ID_LOG_1, node: cache.node, cache_code: cache._id, user_id: utenteId, type: "Found it",
                 date: new Date(), date_created: new Date(new Date().toISOString().slice(0, 10)),
                 recommended: true, comment_length: 0 };
  op3RegistraLog(log1);
  registra("1 OP3 registra Found it raccomandato", stato());
  op3CorreggiTipo(ID_LOG_1, "Didn't find it");
  registra("2 OP3 corregge in Didn't find it", stato());
  op3CancellaLog(ID_LOG_1);
  registra("3 OP3 cancella il log", stato());
  risultato.dopo_1_3 = {
    cache_identica_alla_copia: uguale(db.caches.findOne({ _id: cache._id }), copie.cache),
    utente_identico_alla_copia: uguale(db.users.findOne({ _id: utenteId }), copie.utente),
    campi_diversi_cache: differenze(db.caches.findOne({ _id: cache._id }), copie.cache),
    campi_diversi_utente: differenze(db.users.findOne({ _id: utenteId }), copie.utente),
  };

  // 4: utente nuovo, creato dall'upsert
  const log2 = { ...log1, _id: ID_LOG_2, user_id: ID_UTENTE_NUOVO, date: new Date() };
  const up = op3RegistraLog(log2);
  registra("4 OP3 con utente nuovo", { upsertedCount: up.upsertedCount, utente_creato: db.users.findOne({ _id: ID_UTENTE_NUOVO }) });
  op3CancellaLog(ID_LOG_2);
  registra("4b log cancellato", { utente_dopo: db.users.findOne({ _id: ID_UTENTE_NUOVO }) });
  db.users.deleteOne({ _id: ID_UTENTE_NUOVO });
  risultato.dopo_4 = { cache_identica_alla_copia: uguale(db.caches.findOne({ _id: cache._id }), copie.cache) };

  // 5: GeoKret prelevato da una cache, lasciato in un'altra, poi riportato
  const preso = op6Preleva(cacheGk._id, gk.gk_code);
  op6Lascia(cache._id, preso);
  registra("5 OP6 spostato", {
    da: db.caches.findOne({ _id: cacheGk._id }, { geokrety: 1 }).geokrety.map((g) => g.gk_code),
    a: db.caches.findOne({ _id: cache._id }, { geokrety: 1 }).geokrety.map((g) => g.gk_code),
  });
  op6Lascia(cacheGk._id, op6Preleva(cache._id, gk.gk_code));
  risultato.dopo_5 = {
    cache_con_geokrety_identica: uguale(db.caches.findOne({ _id: cacheGk._id }), copie.cacheGk),
    cache_identica: uguale(db.caches.findOne({ _id: cache._id }), copie.cache),
  };
} finally {
  db.logs.deleteMany({ _id: { $in: [ID_LOG_1, ID_LOG_2] } });
  db.users.deleteMany({ _id: ID_UTENTE_NUOVO });
  risultato.ripristini = [];
  for (const [nome, coll, copia] of [["cache", "caches", copie.cache], ["utente", "users", copie.utente], ["cacheGk", "caches", copie.cacheGk]]) {
    if (!uguale(db.getCollection(coll).findOne({ _id: copia._id }), copia)) {
      db.getCollection(coll).replaceOne({ _id: copia._id }, copia);
      risultato.ripristini.push(nome);
    }
  }
}

// 6: letture
const [lon, lat] = cache.location.coordinates;
const vicine = op1CacheVicine(lon, lat, 5000);
const scheda = op2Scheda(cache._id);
// "mostra altri" fino alla fine: insieme a recent_logs deve dare tutti i log della cache, nell'ordine giusto
let letti = scheda.recent_logs.map((e) => e.log_id);
let ultimo = { date: scheda.recent_logs[scheda.recent_logs.length - 1].date, _id: letti[letti.length - 1] };
let pagine = 0;
while (true) {
  const p = op2MostraAltri(cache._id, ultimo);
  if (!p.length) break;
  pagine++;
  letti = letti.concat(p.map((l) => l._id));
  ultimo = p[p.length - 1];
}
const tutti = db.logs.find({ cache_code: cache._id }, { _id: 1 }).sort(ORDINE_LOG).toArray().map((l) => l._id);

// Quanti log salterebbe, sulla cache con piu' log, una paginazione con la sola data ("date < ultima mostrata")
const top = db.logs.aggregate([{ $group: { _id: "$cache_code", n: { $sum: 1 } } }, { $sort: { n: -1 } }, { $limit: 1 }],
  { allowDiskUse: true }).next();
let soloData = 0, ultimaData = null;
while (true) {
  const f = { cache_code: top._id };
  if (ultimaData) f.date = { $lt: ultimaData };
  const p = db.logs.find(f, { date: 1 }).sort({ date: -1 }).limit(20).toArray();
  if (!p.length) break;
  soloData += p.length;
  ultimaData = p[p.length - 1].date;
}

const profilo = op4Profilo(utenteId);
const profilo2 = op4Profilo(utenteId, null, profilo.log[profilo.log.length - 1]);
const ricerca = op5Ricerca("PL", "Traditional", 2, 2);

risultato.letture = {
  OP1: { centro: [lon, lat], raggio_m: 5000, cache: vicine.length, prima: vicine[0] && vicine[0]._id },
  OP2: { recent_logs: scheda.recent_logs.length, pagine_mostra_altri: pagine, log_letti: letti.length,
         log_della_cache: tutti.length, paginazione_completa_e_in_ordine: JSON.stringify(letti) === JSON.stringify(tutti) },
  OP2_paginazione_con_sola_data: { cache: top._id, log: top.n, letti: soloData, saltati: top.n - soloData },
  OP4: { utente: profilo.utente && { logs_total: profilo.utente.logs_total, founds: profilo.utente.founds },
         pagina_1: profilo.log.length, pagina_2: profilo2.log.length,
         pagine_senza_sovrapposizioni: !profilo2.log.some((l) => profilo.log.some((m) => m._id === l._id)) },
  OP5: { risultati: ricerca.length, prima: ricerca[0] && { _id: ricerca[0]._id, recommendations: ricerca[0].recommendations } },
};
risultato.passi = passi;
risultato.tutto_ripristinato = risultato.ripristini.length === 0 &&
  [risultato.dopo_1_3, risultato.dopo_4, risultato.dopo_5].every((x) => x && Object.values(x).every((v) => v === true || Array.isArray(v) && v.length === 0));
printjson(risultato.letture);
print(`tutto ripristinato senza bisogno delle copie: ${risultato.tutto_ripristinato}`);
fs.writeFileSync(path.join(__dirname, "scenario_output.json"), EJSON.stringify(risultato, null, 1, { relaxed: true }) + "\n", "utf8");
print(`scritto ${path.join(__dirname, "scenario_output.json")}`);
