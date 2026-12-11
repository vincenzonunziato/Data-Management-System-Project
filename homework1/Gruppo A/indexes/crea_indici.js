// Crea gli indici del progetto - Data Management GeoCache Project
//
// Uso (dalla cartella homework1/Gruppo A del repository):
//     mongosh "mongodb://localhost:27017/opencaching" indexes/crea_indici.js
//
// Gli indici sono definiti in indexes/indici.json. Per misurarne l'effetto con explain()
// prima e dopo la creazione si usa invece explain/misura_explain.js, che li crea a sua volta.

const fs = require("fs");
const path = require("path");
const indici = JSON.parse(fs.readFileSync(path.join(__dirname, "indici.json"), "utf8"));
for (const i of indici) {
  const t0 = Date.now();
  db.getCollection(i.collezione).createIndex(i.chiave, { name: i.nome });
  print(`${i.collezione}.${i.nome} (${i.operazioni.join(", ")}): ${((Date.now() - t0) / 1000).toFixed(1)} s`);
}
