// Applica i validatori $jsonSchema alle tre collezioni - Data Management GeoCache Project
//
// Uso (dalla cartella homework1/Gruppo A del repository):
//     mongosh "mongodb://localhost:27017/opencaching" schema/applica_validatori.js
//
// Per ogni collezione:
//   1. conta i documenti gia' presenti che violerebbero il validatore e, se ce ne sono,
//      indica quali campi li fanno fallire;
//   2. applica il validatore con collMod (validationLevel "strict", validationAction "error").
// Misura anche i dati citati nella relazione per i vincoli non imposti.
// Scrive schema/applica_validatori_output.json.

const fs = require("fs");
const path = require("path");

const COLLEZIONI = ["caches", "logs", "users"];
const risultato = {
  script: "applica_validatori.js v1.0",
  eseguito_il: new Date().toISOString(),
  server: db.version(),
  database: db.getName(),
  collezioni: {},
};

function conta(nome, filtro) {
  return db.getCollection(nome).countDocuments(filtro);
}

// Quali parti del validatore falliscono: un controllo per campo obbligatorio, per proprieta', per $expr
function diagnostica(nome, validatore) {
  const schema = validatore.$jsonSchema;
  const d = { campi_obbligatori_assenti: {}, proprieta_non_valide: {} };
  for (const campo of schema.required || []) {
    const n = conta(nome, { [campo]: { $exists: false } });
    if (n) d.campi_obbligatori_assenti[campo] = n;
  }
  for (const [campo, regola] of Object.entries(schema.properties || {})) {
    const n = conta(nome, { $nor: [{ $jsonSchema: { properties: { [campo]: regola } } }] });
    if (n) d.proprieta_non_valide[campo] = n;
  }
  if (validatore.$expr) d.expr_non_soddisfatta = conta(nome, { $nor: [{ $expr: validatore.$expr }] });
  return d;
}

for (const nome of COLLEZIONI) {
  const file = path.join(__dirname, `${nome}.validator.json`);
  const validatore = JSON.parse(fs.readFileSync(file, "utf8"));
  const t0 = Date.now();
  const esito = { documenti: db.getCollection(nome).estimatedDocumentCount() };
  esito.violazioni = conta(nome, { $nor: [validatore] });
  if (esito.violazioni) esito.diagnostica = diagnostica(nome, validatore);
  const r = db.runCommand({ collMod: nome, validator: validatore, validationLevel: "strict", validationAction: "error" });
  esito.collMod_ok = r.ok;
  const info = db.getCollectionInfos({ name: nome })[0].options;
  esito.applicato = { validationLevel: info.validationLevel, validationAction: info.validationAction };
  esito.secondi = Math.round((Date.now() - t0) / 100) / 10;
  risultato.collezioni[nome] = esito;
  print(`${nome}: ${esito.documenti} documenti, ${esito.violazioni} violazioni, collMod ok=${esito.collMod_ok}, ${esito.secondi} s`);
  if (esito.diagnostica) printjson(esito.diagnostica);
}

// Dati per i vincoli che si e' scelto di non imporre
const dueMila = new Date("2000-01-01T00:00:00Z");
risultato.vincoli_non_imposti = {
  caches_watchers_negativo: conta("caches", { watchers: { $lt: 0 } }),
  caches_date_hidden_prima_del_2000: conta("caches", { date_hidden: { $lt: dueMila } }),
  logs_date_prima_del_2000: conta("logs", { date: { $lt: dueMila } }),
  caches_senza_location: conta("caches", { location: { $exists: false } }),
  caches_senza_country: conta("caches", { country: { $exists: false } }),
};
print("vincoli non imposti:");
printjson(risultato.vincoli_non_imposti);

const uscita = path.join(__dirname, "applica_validatori_output.json");
fs.writeFileSync(uscita, JSON.stringify(risultato, null, 1) + "\n", "utf8");
print(`scritto ${uscita}`);
