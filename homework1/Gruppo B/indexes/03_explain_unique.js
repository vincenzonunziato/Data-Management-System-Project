const fs = require("fs");

// 1. Verifica automatica su OP1_scartato.json 
const scartato = JSON.parse(fs.readFileSync("explain/OP1_scartato.json", "utf8"));
const usedIndex = scartato.queryPlanner.winningPlan.inputStage.inputStage.indexName;
print(`Verifica OP1_scartato.json -> indice usato: ${usedIndex}`);

const sampleGk = db.geokrety.findOne({ gk_id: 33029 });
const sampleUser = db.gk_users.findOne({ user_id: "a0bdd8417144d5031dd7e7ec93207071" });

// 2. Rimozione temporanea dei soli 2 indici unique per misurare COLLSCAN prima
db.geokrety.dropIndex("idx_geokrety_gk_code_unique");
db.gk_users.dropIndex("idx_gk_users_user_id_unique");

const gkBefore = db.geokrety.find({ gk_code: sampleGk.gk_code }).explain("executionStats");
const userBefore = db.gk_users.find({ user_id: sampleUser.user_id }).explain("executionStats");

fs.writeFileSync("explain/OP1_lookup_prima.json", JSON.stringify(gkBefore, null, 2));
fs.writeFileSync("explain/OP3_lookup_prima.json", JSON.stringify(userBefore, null, 2));

// 3. Ricreazione dei 2 indici unique e misurazione IXSCAN dopo
db.geokrety.createIndex({ gk_code: 1 }, { name: "idx_geokrety_gk_code_unique", unique: true });
db.gk_users.createIndex({ user_id: 1 }, { name: "idx_gk_users_user_id_unique", unique: true });

const gkAfter = db.geokrety.find({ gk_code: sampleGk.gk_code }).explain("executionStats");
const userAfter = db.gk_users.find({ user_id: sampleUser.user_id }).explain("executionStats");

fs.writeFileSync("explain/OP1_lookup_dopo.json", JSON.stringify(gkAfter, null, 2));
fs.writeFileSync("explain/OP3_lookup_dopo.json", JSON.stringify(userAfter, null, 2));

// 4. Aggiornamento stats.json
const statsAll = {
  geokrety: db.geokrety.stats(),
  gk_moves: db.gk_moves.stats(),
  gk_users: db.gk_users.stats(),
  osm_links: db.osm_links.stats()
};
fs.writeFileSync("explain/stats.json", JSON.stringify(statsAll, null, 2));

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
  print(`${label.padEnd(18)} | stage: ${getStages(s.executionStages).padEnd(20)} | docs: ${String(s.totalDocsExamined).padEnd(8)} | keys: ${String(s.totalKeysExamined).padEnd(8)} | ret: ${String(s.nReturned).padEnd(4)} | ms: ${s.executionTimeMillis}`);
}

print("\n=== NUOVE RIGHE PER LA TABELLA ===");
printMetrics("OP1_lookup_prima", "explain/OP1_lookup_prima.json");
printMetrics("OP1_lookup_dopo", "explain/OP1_lookup_dopo.json");
printMetrics("OP3_lookup_prima", "explain/OP3_lookup_prima.json");
printMetrics("OP3_lookup_dopo", "explain/OP3_lookup_dopo.json");