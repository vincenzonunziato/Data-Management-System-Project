// Prova i validatori con inserimenti e aggiornamenti sbagliati - Data Management GeoCache Project
//
// Uso (dalla cartella homework1/Gruppo A del repository, dopo applica_validatori.js):
//     mongosh "mongodb://localhost:27017/opencaching" schema/test_rifiuti.js
//
// Lavora solo su documenti di prova con codici che non esistono nel dataset, copiati da
// documenti reali, e alla fine li cancella: i dati veri non vengono modificati.
// Scrive schema/test_rifiuti_output.json con esito, codice e messaggio d'errore di ogni caso.

const fs = require("fs");
const path = require("path");

const ID_CACHE = "OPTEST";                       // rispetta il formato dei codici, ma non esiste
const ID_CACHE_US = "OUTEST";
const ID_LOG = "0000000000000000000000000000test".replace("test", "abcd");
const ID_UTENTE = "ffffffffffffffffffffffffffff0000";

function pulisci() {
  db.caches.deleteMany({ _id: { $in: [ID_CACHE, ID_CACHE_US] } });
  db.logs.deleteMany({ _id: ID_LOG });
  db.users.deleteMany({ _id: ID_UTENTE });
}

// I codici di prova non devono esistere nei dati veri
for (const [c, id] of [["caches", ID_CACHE], ["caches", ID_CACHE_US], ["logs", ID_LOG], ["users", ID_UTENTE]]) {
  if (db.getCollection(c).findOne({ _id: id }, { _id: 1 })) {
    throw new Error(`${c} contiene gia' _id ${id}: scegliere un altro codice di prova`);
  }
}

const baseCache = db.caches.findOne({ "recent_logs.19": { $exists: true }, location: { $exists: true } });
const baseLog = db.logs.findOne({ date_created: { $exists: true } });
const baseUtente = db.users.findOne({ first_log: { $exists: true } });
if (!baseCache || !baseLog || !baseUtente) throw new Error("servono una cache con 20 recent_logs, un log e un utente con log");

const casi = [];
function prova(id, descrizione, operazione, atteso, fn) {
  const caso = { caso: id, descrizione, operazione, atteso };
  try {
    const r = fn();
    // un update che non trova il documento non prova niente: lo si segnala a parte
    caso.esito = r && r.matchedCount === 0 ? "nessun documento trovato" : "accettato";
  } catch (e) {
    caso.esito = "rifiutato";
    caso.codice = e.code;
    caso.messaggio = e.message;
    if (e.errInfo) caso.dettagli = e.errInfo;
  }
  caso.come_atteso = caso.esito === atteso;
  casi.push(caso);
  print(`${id} ${caso.esito.padEnd(10)} ${caso.come_atteso ? "ok " : "NO "} ${descrizione}`);
}

const nuovoElemento = { log_id: ID_LOG, user_id: baseLog.user_id, type: "Found it", date: new Date(), recommended: false };

pulisci();

prova("A", "Cache valida, copia di una cache reale con un codice di prova (controllo)",
  "db.caches.insertOne({...cache reale, _id: 'OPTEST'})", "accettato",
  () => db.caches.insertOne({ ...baseCache, _id: ID_CACHE }));

prova("B", "Log con tipo scritto in modo diverso dall'elenco ammesso",
  "db.logs.insertOne({...log reale, _id: <prova>, type: 'Found It'})", "rifiutato",
  () => db.logs.insertOne({ ...baseLog, _id: ID_LOG, type: "Found It" }));

prova("C", "Log con la data come testo invece che come data (import senza conversione)",
  "db.logs.insertOne({...log reale, _id: <prova>, date: '2026-11-21T10:00:00+01:00'})", "rifiutato",
  () => db.logs.insertOne({ ...baseLog, _id: ID_LOG, date: "2026-11-21T10:00:00+01:00" }));

prova("D", "Cache con coordinate invertite [lat, lon] in un punto degli Stati Uniti",
  "db.caches.insertOne({...cache reale, _id: 'OUTEST', node: 'US', location: {type: 'Point', coordinates: [32.819917, -97.1956]}})", "rifiutato",
  () => db.caches.insertOne({ ...baseCache, _id: ID_CACHE_US, node: "US",
                              location: { type: "Point", coordinates: [32.819917, -97.1956] } }));

prova("E", "21esimo elemento in recent_logs con $push senza $slice",
  "db.caches.updateOne({_id: 'OPTEST'}, {$push: {recent_logs: <nuovo log>}})", "rifiutato",
  () => db.caches.updateOne({ _id: ID_CACHE }, { $push: { recent_logs: nuovoElemento } }));

prova("F", "Stesso elemento con $push, $sort e $slice, come in OP3 (controllo)",
  "db.caches.updateOne({_id: 'OPTEST'}, {$push: {recent_logs: {$each: [<nuovo log>], $sort: {date: -1}, $slice: 20}}})", "accettato",
  () => db.caches.updateOne({ _id: ID_CACHE },
    { $push: { recent_logs: { $each: [nuovoElemento], $sort: { date: -1 }, $slice: 20 } } }));

prova("G", "Utente con piu' ritrovamenti che log",
  "db.users.insertOne({...utente reale, _id: <prova>, logs_total: 3, founds: 10})", "rifiutato",
  () => db.users.insertOne({ ...baseUtente, _id: ID_UTENTE, logs_total: 3, founds: 10 }));

const dopoF = db.caches.findOne({ _id: ID_CACHE }, { n: { $size: "$recent_logs" }, primo: { $first: "$recent_logs.log_id" } });
pulisci();

const risultato = {
  script: "test_rifiuti.js v1.0",
  eseguito_il: new Date().toISOString(),
  server: db.version(),
  database: db.getName(),
  documenti_di_partenza: { cache: baseCache._id, log: baseLog._id, utente: baseUtente._id },
  recent_logs_dopo_il_caso_F: dopoF ? { elementi: dopoF.n, primo_e_il_nuovo_log: dopoF.primo === ID_LOG } : null,
  tutti_come_atteso: casi.every((c) => c.come_atteso),
  casi,
};
const uscita = path.join(__dirname, "test_rifiuti_output.json");
fs.writeFileSync(uscita, EJSON.stringify(risultato, null, 1, { relaxed: true }) + "\n", "utf8");
print(`tutti come atteso: ${risultato.tutti_come_atteso} | scritto ${uscita}`);
