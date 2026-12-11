// Coerenza dei dati duplicati con i log - Data Management GeoCache Project
//
// Uso (dalla cartella homework1/Gruppo A del repository, dopo gli indici):
//     mongosh "mongodb://localhost:27017/opencaching" crud/verifica_coerenza.js
//
// Ricalcola dai log i dati che il modello duplica e li confronta con quelli salvati:
//   caches: founds, notfounds, last_found, recommendations
//   users:  logs_total, founds, first_log, last_log, caches_owned (dalle cache)
// Per founds, last_found e recommendations prova due definizioni e conta quante cache
// rispettano ciascuna: e' cosi' che si sceglie la regola usata da crud/operazioni.js.
// Non modifica nulla. Scrive crud/verifica_coerenza_output.json.

const fs = require("fs");
const path = require("path");
const t0 = Date.now();
const FLAG_DATA = ["date_before_2000", "date_after_dump", "date_without_offset"];
const conta = (cond) => ({ $sum: { $cond: [cond, 1, 0] } });
const ugualeData = (a, b) => ({ $eq: [{ $ifNull: [a, null] }, { $ifNull: [b, null] }] });

// ---------------------------------------------------------------- cache
const cache = db.logs.aggregate([
  { $group: {
    _id: "$cache_code",
    found_it: conta({ $eq: ["$type", "Found it"] }),
    found_attended: conta({ $in: ["$type", ["Found it", "Attended"]] }),
    dnf: conta({ $eq: ["$type", "Didn't find it"] }),
    raccomandati: conta("$recommended"),
    ultima_found_it: { $max: { $cond: [{ $eq: ["$type", "Found it"] }, "$date", null] } },
    ultima_found_attended: { $max: { $cond: [{ $in: ["$type", ["Found it", "Attended"]] }, "$date", null] } },
  } },
  { $lookup: { from: "caches", localField: "_id", foreignField: "_id", as: "c",
               pipeline: [{ $project: { founds: 1, notfounds: 1, last_found: 1, recommendations: 1 } }] } },
  { $unwind: "$c" },
  { $group: {
    _id: null,
    cache_con_log: { $sum: 1 },
    founds_uguale_found_it: conta({ $eq: ["$c.founds", "$found_it"] }),
    founds_uguale_found_it_piu_attended: conta({ $eq: ["$c.founds", "$found_attended"] }),
    notfounds_uguale_dnf: conta({ $eq: ["$c.notfounds", "$dnf"] }),
    recommendations_uguale_log_raccomandati: conta({ $eq: ["$c.recommendations", "$raccomandati"] }),
    last_found_uguale_ultimo_found_it: conta(ugualeData("$c.last_found", "$ultima_found_it")),
    last_found_uguale_ultimo_found_it_o_attended: conta(ugualeData("$c.last_found", "$ultima_found_attended")),
  } },
], { allowDiskUse: true }).toArray()[0];
cache.cache_senza_log = db.caches.countDocuments({ recent_logs: { $size: 0 } });
cache.cache_senza_log_con_founds_maggiore_di_0 = db.caches.countDocuments({ recent_logs: { $size: 0 }, founds: { $gt: 0 } });
print("cache:"); printjson(cache);

// ---------------------------------------------------------------- utenti
const utenti = db.logs.aggregate([
  { $group: {
    _id: "$user_id",
    log: { $sum: 1 },
    found_it: conta({ $eq: ["$type", "Found it"] }),
    primo: { $min: { $cond: [{ $gt: [{ $size: { $setIntersection: [{ $ifNull: ["$quality_flags", []] }, FLAG_DATA] } }, 0] }, null, "$date"] } },
    ultimo: { $max: { $cond: [{ $gt: [{ $size: { $setIntersection: [{ $ifNull: ["$quality_flags", []] }, FLAG_DATA] } }, 0] }, null, "$date"] } },
  } },
  { $lookup: { from: "users", localField: "_id", foreignField: "_id", as: "u" } },
  { $unwind: { path: "$u", preserveNullAndEmptyArrays: true } },
  { $group: {
    _id: null,
    utenti_con_log: { $sum: 1 },
    autori_assenti_in_users: conta({ $eq: [{ $type: "$u" }, "missing"] }),
    logs_total_uguale: conta({ $eq: ["$u.logs_total", "$log"] }),
    founds_uguale_found_it: conta({ $eq: ["$u.founds", "$found_it"] }),
    first_log_uguale: conta(ugualeData("$u.first_log", "$primo")),
    last_log_uguale: conta(ugualeData("$u.last_log", "$ultimo")),
  } },
], { allowDiskUse: true }).toArray()[0];
utenti.utenti_senza_log = db.users.countDocuments({ logs_total: 0 });

const proprietari = db.caches.aggregate([
  { $group: { _id: "$owner_id", cache: { $sum: 1 } } },
  { $lookup: { from: "users", localField: "_id", foreignField: "_id", as: "u", pipeline: [{ $project: { caches_owned: 1 } }] } },
  { $group: {
    _id: null,
    proprietari: { $sum: 1 },
    proprietari_assenti_in_users: conta({ $eq: [{ $size: "$u" }, 0] }),
    caches_owned_uguale: conta({ $eq: [{ $first: "$u.caches_owned" }, "$cache"] }),
  } },
]).toArray()[0];
utenti.proprietari = proprietari;
utenti.utenti_con_caches_owned_ma_nessuna_cache = db.users.countDocuments({ caches_owned: { $gt: 0 } }) - proprietari.proprietari;
print("utenti:"); printjson(utenti);

const risultato = {
  script: "verifica_coerenza.js v1.0", eseguito_il: new Date(), server: db.version(), database: db.getName(),
  secondi: Math.round((Date.now() - t0) / 100) / 10, cache, utenti,
};
delete risultato.cache._id; delete risultato.utenti._id; delete risultato.utenti.proprietari._id;
fs.writeFileSync(path.join(__dirname, "verifica_coerenza_output.json"), EJSON.stringify(risultato, null, 1, { relaxed: true }) + "\n", "utf8");
print(`${risultato.secondi} s | scritto ${path.join(__dirname, "verifica_coerenza_output.json")}`);
