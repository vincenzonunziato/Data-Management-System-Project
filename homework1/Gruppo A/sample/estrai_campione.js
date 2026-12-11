// Campione casuale di 1000 documenti per collezione - Data Management GeoCache Project
//
// Uso (dalla cartella homework1/Gruppo A del repository, a database completo):
//     mongosh "mongodb://localhost:27017/opencaching" sample/estrai_campione.js
//
// Per ogni collezione esegue db.<collezione>.aggregate([{ $sample: { size: 1000 } }]) e scrive
// sample/<collezione>.json: un array in Extended JSON "relaxed" (le date come {"$date": ...}).
// Per ricaricare un campione in un database di prova:
//     mongoimport --db prova --collection caches --jsonArray --file sample/caches.json

const fs = require("fs");
const path = require("path");
const DIMENSIONE = 1000;

for (const c of ["caches", "logs", "users"]) {
  const documenti = db.getCollection(c).aggregate([{ $sample: { size: DIMENSIONE } }]).toArray();
  fs.writeFileSync(path.join(__dirname, `${c}.json`), EJSON.stringify(documenti, null, 1, { relaxed: true }) + "\n", "utf8");
  print(`${c}: ${documenti.length} documenti su ${db.getCollection(c).estimatedDocumentCount()} -> sample/${c}.json`);
}
