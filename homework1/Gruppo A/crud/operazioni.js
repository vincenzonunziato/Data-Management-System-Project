// Operazioni CRUD dell'applicazione - Data Management GeoCache Project
//
// Funzioni per le operazioni della sezione 1 della relazione. Si caricano in mongosh con
//     load("crud/operazioni.js")
// e lavorano sul database corrente (db). Le usa crud/scenario.js.
//
// MongoDB e' avviato come standalone: niente transazioni. Ogni scrittura parte dal log
// (la fonte di verita') e poi aggiorna i dati derivati; crud/verifica_coerenza.js controlla
// che i dati derivati coincidano con i log.

const N_RECENTI = 20;
// Regole verificate sui dati con crud/verifica_coerenza.js:
//   founds = log "Found it" + "Attended", notfounds = log "Didn't find it",
//   recommendations = log con recommended = true
const TIPI_TROVATA = ["Found it", "Attended"];
const TIPI_NON_TROVATA = ["Didn't find it"];
// L'utente conta solo i "Found it" (come in pulisci_okapi.py)
const TIPO_FOUND_UTENTE = "Found it";
const ORDINE_LOG = { date: -1, _id: -1 };                 // stesso ordine di recent_logs e degli indici
const ORDINE_RECENTI = { date: -1, log_id: -1 };

function elementoRecente(log) {
  return { log_id: log._id, user_id: log.user_id, type: log.type, date: log.date, recommended: log.recommended };
}

function contatoriCache(tipo, segno) {
  const inc = {};
  if (TIPI_TROVATA.includes(tipo)) inc.founds = segno;
  if (TIPI_NON_TROVATA.includes(tipo)) inc.notfounds = segno;
  return inc;
}

// Contatori toccati da un log intero: quelli del tipo piu' la raccomandazione
function contatoriLog(log, segno) {
  const inc = contatoriCache(log.type, segno);
  if (log.recommended === true) inc.recommendations = segno;
  return inc;
}

// Pagina di log dopo (date, _id) dell'ultimo mostrato: con la sola data si perderebbero i pareggi
function filtroDopo(base, ultimo) {
  if (!ultimo) return base;
  return { ...base, $or: [{ date: { $lt: ultimo.date } }, { date: ultimo.date, _id: { $lt: ultimo._id } }] };
}

// ---------------------------------------------------------------- letture

// OP1: cache disponibili entro raggio_m da un punto, dalla piu' vicina (indice op1_status_location)
function op1CacheVicine(lon, lat, raggio_m, tipo, limite = 20) {
  const filtro = { status: "Available", location: { $near: { $geometry: { type: "Point", coordinates: [lon, lat] }, $maxDistance: raggio_m } } };
  if (tipo) filtro.type = tipo;
  return db.caches.find(filtro, { name: 1, type: 1, size: 1, difficulty: 1, terrain: 1, location: 1 }).limit(limite).toArray();
}

// OP2: scheda della cache, con gli ultimi log gia' dentro (_id)
function op2Scheda(codice) {
  return db.caches.findOne({ _id: codice });
}

// OP2 "mostra altri": i log piu' vecchi dell'ultimo mostrato (indice op2_cache_code_date_id)
function op2MostraAltri(codice, ultimo, limite = 20) {
  return db.logs.find(filtroDopo({ cache_code: codice }, ultimo)).sort(ORDINE_LOG).limit(limite).toArray();
}

// OP4: profilo dell'utente e una pagina del suo storico (indice op4_user_id_date_id)
function op4Profilo(userId, tipo, ultimo, limite = 20) {
  const base = { user_id: userId };
  if (tipo) base.type = tipo;
  return {
    utente: db.users.findOne({ _id: userId }),
    log: db.logs.find(filtroDopo(base, ultimo), { comment_length: 0 }).sort(ORDINE_LOG).limit(limite).toArray(),
  };
}

// OP5: ricerca per paese e caratteristiche (indice op5_..., ordine ESR)
function op5Ricerca(paese, tipo, maxDifficolta, maxTerreno, limite = 20) {
  return db.caches.find(
    { country: paese, status: "Available", type: tipo, difficulty: { $lte: maxDifficolta }, terrain: { $lte: maxTerreno } },
    { name: 1, recommendations: 1, founds: 1, difficulty: 1, terrain: 1 },
  ).sort({ recommendations: -1, founds: -1 }).limit(limite).toArray();
}

// ---------------------------------------------------------------- dati derivati

function ricalcolaLastFound(codice) {
  const ultimo = db.logs.find({ cache_code: codice, type: { $in: TIPI_TROVATA } }, { date: 1 }).sort(ORDINE_LOG).limit(1).toArray()[0];
  return db.caches.updateOne({ _id: codice }, ultimo ? { $set: { last_found: ultimo.date } } : { $unset: { last_found: "" } });
}

// first_log e last_log contano solo le date plausibili, come in pulisci_okapi.py: i log con la data segnalata sono esclusi
const FLAG_DATA = ["date_before_2000", "date_after_dump", "date_without_offset"];

function ricalcolaDateUtente(userId) {
  const filtro = { user_id: userId, quality_flags: { $nin: FLAG_DATA } };
  const primo = db.logs.find(filtro, { date: 1 }).sort({ date: 1, _id: 1 }).limit(1).toArray()[0];
  const ultimo = db.logs.find(filtro, { date: 1 }).sort(ORDINE_LOG).limit(1).toArray()[0];
  return db.users.updateOne({ _id: userId }, primo
    ? { $set: { first_log: primo.date, last_log: ultimo.date } }
    : { $unset: { first_log: "", last_log: "" } });
}

// Dopo un $pull da recent_logs: se l'array e' sceso sotto 20 e la cache ha altri log, aggiunge il successivo
function riempiRecenti(codice) {
  const cache = db.caches.findOne({ _id: codice }, { recent_logs: 1 });
  const k = cache.recent_logs.length;
  if (k >= N_RECENTI) return 0;
  const ultimo = k ? { date: cache.recent_logs[k - 1].date, _id: cache.recent_logs[k - 1].log_id } : null;
  const nuovi = op2MostraAltri(codice, ultimo, N_RECENTI - k);
  if (!nuovi.length) return 0;
  db.caches.updateOne({ _id: codice },
    { $push: { recent_logs: { $each: nuovi.map(elementoRecente), $sort: ORDINE_RECENTI, $slice: N_RECENTI } } });
  return nuovi.length;
}

// ---------------------------------------------------------------- scritture

// OP3: registra un log (insert) e aggiorna cache e utente
function op3RegistraLog(log) {
  db.logs.insertOne(log);                                                     // 1. la fonte di verita'
  const aggiornamento = {
    $push: { recent_logs: { $each: [elementoRecente(log)], $sort: ORDINE_RECENTI, $slice: N_RECENTI } },
  };
  const inc = contatoriLog(log, 1);
  if (Object.keys(inc).length) aggiornamento.$inc = inc;
  if (TIPI_TROVATA.includes(log.type)) aggiornamento.$max = { last_found: log.date };
  const r = db.caches.updateOne({ _id: log.cache_code }, aggiornamento);     // 2. la cache
  if (r.matchedCount !== 1) {
    db.logs.deleteOne({ _id: log._id });
    throw new Error(`cache ${log.cache_code} inesistente: log annullato`);
  }
  return db.users.updateOne(                                                  // 3. l'utente (upsert)
    { _id: log.user_id },
    {
      $inc: { logs_total: 1, founds: log.type === TIPO_FOUND_UTENTE ? 1 : 0 },
      $min: { first_log: log.date },
      $max: { last_log: log.date },
      $setOnInsert: { node: log.node, caches_owned: 0 },
    },
    { upsert: true },
  );
}

// OP3: correzione del tipo di un log (update del log, dell'elemento in recent_logs e dei contatori)
function op3CorreggiTipo(logId, nuovoTipo) {
  const prima = db.logs.findOneAndUpdate({ _id: logId }, { $set: { type: nuovoTipo } }, { returnDocument: "before" });
  if (!prima) throw new Error(`log ${logId} inesistente`);
  if (prima.type === nuovoTipo) return prima;
  const inc = {};
  for (const [k, v] of Object.entries(contatoriCache(prima.type, -1))) inc[k] = (inc[k] || 0) + v;
  for (const [k, v] of Object.entries(contatoriCache(nuovoTipo, 1))) inc[k] = (inc[k] || 0) + v;
  const aggiornamento = { $set: { "recent_logs.$[l].type": nuovoTipo } };    // elemento dell'array, se c'e'
  if (Object.keys(inc).length) aggiornamento.$inc = inc;
  db.caches.updateOne({ _id: prima.cache_code }, aggiornamento, { arrayFilters: [{ "l.log_id": logId }] });
  if (TIPI_TROVATA.includes(nuovoTipo)) {
    db.caches.updateOne({ _id: prima.cache_code }, { $max: { last_found: prima.date } });
  } else if (TIPI_TROVATA.includes(prima.type)) {
    const c = db.caches.findOne({ _id: prima.cache_code }, { last_found: 1 });
    if (c && c.last_found && c.last_found.getTime() === prima.date.getTime()) ricalcolaLastFound(prima.cache_code);
  }
  const delta = (nuovoTipo === TIPO_FOUND_UTENTE ? 1 : 0) - (prima.type === TIPO_FOUND_UTENTE ? 1 : 0);
  if (delta) db.users.updateOne({ _id: prima.user_id }, { $inc: { founds: delta } });
  return prima;
}

// OP3: cancellazione di un log (delete) e riallineamento dei dati derivati
function op3CancellaLog(logId) {
  const log = db.logs.findOneAndDelete({ _id: logId });                      // 1. la fonte di verita'
  if (!log) throw new Error(`log ${logId} inesistente`);
  const aggiornamento = { $pull: { recent_logs: { log_id: logId } } };
  const inc = contatoriLog(log, -1);
  if (Object.keys(inc).length) aggiornamento.$inc = inc;
  const cache = db.caches.findOneAndUpdate({ _id: log.cache_code }, aggiornamento,   // 2. la cache
    { returnDocument: "before", projection: { last_found: 1 } });
  riempiRecenti(log.cache_code);
  // last_found si ricalcola solo se il log cancellato era quello che lo determinava
  if (TIPI_TROVATA.includes(log.type) && cache && cache.last_found && cache.last_found.getTime() === log.date.getTime()) {
    ricalcolaLastFound(log.cache_code);
  }
  const utente = db.users.findOneAndUpdate({ _id: log.user_id },              // 3. l'utente
    { $inc: { logs_total: -1, founds: log.type === TIPO_FOUND_UTENTE ? -1 : 0 } },
    { returnDocument: "before", projection: { first_log: 1, last_log: 1 } });
  const t = log.date.getTime();
  if (utente && ((utente.first_log && utente.first_log.getTime() === t) || (utente.last_log && utente.last_log.getTime() === t))) {
    ricalcolaDateUtente(log.user_id);
  }
  return log;
}

// OP6: un utente preleva un GeoKret da una cache ($pull)
function op6Preleva(codiceCache, gkCode) {
  const cache = db.caches.findOne({ _id: codiceCache, "geokrety.gk_code": gkCode }, { "geokrety.$": 1 });
  if (!cache) throw new Error(`GeoKret ${gkCode} non presente in ${codiceCache}`);
  db.caches.updateOne({ _id: codiceCache }, { $pull: { geokrety: { gk_code: gkCode } } });
  // come nei dati importati, una cache senza GeoKrety non ha il campo (niente array vuoto)
  db.caches.updateOne({ _id: codiceCache, geokrety: { $size: 0 } }, { $unset: { geokrety: "" } });
  return cache.geokrety[0];
}

// OP6: un utente lascia un GeoKret in una cache ($push, solo se non c'e' gia')
function op6Lascia(codiceCache, geokret) {
  return db.caches.updateOne({ _id: codiceCache, "geokrety.gk_code": { $ne: geokret.gk_code } },
    { $push: { geokrety: geokret } });
}
