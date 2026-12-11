const fs = require("fs");
fs.mkdirSync("explain", { recursive: true });

// Rilegge gli stessi identici parametri salvati in 01_explain_before.js
const params = JSON.parse(fs.readFileSync("explain/test_params.json", "utf8"));
print(`Parametri caricati -> gk_id: ${params.targetGkId}, user_id: ${params.targetUserId}, coords: [${params.targetCoords}]`);

// 1. TEST INDICE SCARTATO (ordine ESR invertito: Range/Sort prima di Equality)
print("\n[1/4] Test indice scartato { date: 1, gk_id: 1 }...");
db.gk_moves.createIndex({ date: 1, gk_id: 1 }, { name: "idx_gk_moves_date_gk_id_SCARTATO" });

const op1Scartato = db.gk_moves.find({
  gk_id: params.targetGkId,
  date: { $gte: ISODate("2012-01-01T00:00:00Z"), $lte: ISODate("2025-12-31T23:59:59Z") }
}).sort({ date: 1 }).limit(10).hint("idx_gk_moves_date_gk_id_SCARTATO").explain("executionStats");

fs.writeFileSync("explain/OP1_scartato.json", JSON.stringify(op1Scartato, null, 2));
db.gk_moves.dropIndex("idx_gk_moves_date_gk_id_SCARTATO");
print("Indice scartato rimosso con dropIndex.");

// 2. CREAZIONE INDICI DEFINITIVI
print("\n[2/4] Creazione indici definitivi...");
db.gk_moves.createIndex({ gk_id: 1, date: 1 }, { name: "idx_gk_moves_gk_id_date" });
db.gk_moves.createIndex({ user_id: 1, date: -1 }, { name: "idx_gk_moves_user_id_date", sparse: true });
db.gk_moves.createIndex({ location: "2dsphere" }, { name: "idx_gk_moves_location_2dsphere" });
db.osm_links.createIndex({ country: 1, category: 1, distance_m: 1 }, { name: "idx_osm_links_country_cat_dist" });
db.geokrety.createIndex({ gk_code: 1 }, { name: "idx_geokrety_gk_code_unique", unique: true });
db.gk_users.createIndex({ user_id: 1 }, { name: "idx_gk_users_user_id_unique", unique: true });

// 3. EXPLAIN DOPO LA CREAZIONE DEGLI INDICI
print("\n[3/4] Esecuzione explain dopo creazione indici...");
const op1After = db.gk_moves.find({
  gk_id: params.targetGkId,
  date: { $gte: ISODate("2012-01-01T00:00:00Z"), $lte: ISODate("2025-12-31T23:59:59Z") }
}).sort({ date: 1 }).limit(10).explain("executionStats");

const op2After = db.gk_moves.find({
  location: { $geoWithin: { $centerSphere: [params.targetCoords, 5 / 6378.1] } }
}).limit(20).explain("executionStats");

const op3After = db.gk_moves.find({
  user_id: params.targetUserId
}).sort({ date: -1 }).limit(10).explain("executionStats");

const op6After = db.osm_links.find({
  country: "PL",
  category: "forest",
  distance_m: { $lte: 200 }
}).explain("executionStats");

fs.writeFileSync("explain/OP1_dopo.json", JSON.stringify(op1After, null, 2));
fs.writeFileSync("explain/OP2_dopo.json", JSON.stringify(op2After, null, 2));
fs.writeFileSync("explain/OP3_dopo.json", JSON.stringify(op3After, null, 2));
fs.writeFileSync("explain/OP6_dopo.json", JSON.stringify(op6After, null, 2));

// 4. STATISTICHE COMPLETE DELLE COLLEZIONI
print("\n[4/4] Salvataggio stats() delle collezioni...");
const statsAll = {
  geokrety: db.geokrety.stats(),
  gk_moves: db.gk_moves.stats(),
  gk_users: db.gk_users.stats(),
  osm_links: db.osm_links.stats()
};
fs.writeFileSync("explain/stats.json", JSON.stringify(statsAll, null, 2));

// Helper per stampare la catena degli stage e le metriche pronte per la tabella
function getStages(stageObj) {
  const stages = [];
  let curr = stageObj;
  while (curr) {
    stages.push(curr.stage);
    curr = curr.inputStage || (curr.inputStages && curr.inputStages[0]);
  }
  return stages.join(" -> ");
}

function printMetrics(label, filePath) {
  const exp = JSON.parse(fs.readFileSync(filePath, "utf8"));
  const s = exp.executionStats;
  print(`${label.padEnd(14)} | stage: ${getStages(s.executionStages).padEnd(28)} | docs: ${String(s.totalDocsExamined).padEnd(8)} | keys: ${String(s.totalKeysExamined).padEnd(8)} | ret: ${String(s.nReturned).padEnd(4)} | ms: ${s.executionTimeMillis}`);
}

print("\n=== TABELLA METRICHE PRONTA PER RELAZIONE.MD ===");
printMetrics("OP1_prima", "explain/OP1_prima.json");
printMetrics("OP1_dopo", "explain/OP1_dopo.json");
printMetrics("OP1_scartato", "explain/OP1_scartato.json");
printMetrics("OP2_prima", "explain/OP2_prima.json");
printMetrics("OP2_dopo", "explain/OP2_dopo.json");
printMetrics("OP3_prima", "explain/OP3_prima.json");
printMetrics("OP3_dopo", "explain/OP3_dopo.json");
printMetrics("OP6_prima", "explain/OP6_prima.json");
printMetrics("OP6_dopo", "explain/OP6_dopo.json");