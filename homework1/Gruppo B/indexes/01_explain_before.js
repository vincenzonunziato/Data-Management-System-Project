const fs = require("fs");
fs.mkdirSync("explain", { recursive: true });

// Verifica che non ci siano ancora indici secondari
print("Indici attuali su gk_moves:", JSON.stringify(db.gk_moves.getIndexes().map(i => i.name)));

// Selezione robusta con fallback garantito
const sampleGk = db.geokrety.findOne({ path_points_count: { $gte: 10 }, location: { $exists: true } })
  || db.geokrety.findOne({ location: { $exists: true } });

const sampleMove = db.gk_moves.findOne({
  gk_id: sampleGk ? sampleGk.gk_id : { $exists: true },
  user_id: { $exists: true },
  location: { $exists: true }
}) || db.gk_moves.findOne({ user_id: { $exists: true }, location: { $exists: true } });

const sampleUser = db.gk_users.findOne({ moves_total: { $gte: 10 } })
  || { user_id: sampleMove.user_id };

const params = {
  targetGkId: sampleGk ? sampleGk.gk_id : sampleMove.gk_id,
  targetUserId: sampleUser.user_id,
  targetCoords: sampleMove.location.coordinates // [lon, lat]
};

fs.writeFileSync("explain/test_params.json", JSON.stringify(params, null, 2));
print(`Parametri selezionati -> gk_id: ${params.targetGkId}, user_id: ${params.targetUserId}, coords: [${params.targetCoords}]`);

// OP1: Timeline di un GeoKret con filtro temporale e sort
const op1Before = db.gk_moves.find({
  gk_id: params.targetGkId,
  date: { $gte: ISODate("2012-01-01T00:00:00Z"), $lte: ISODate("2025-12-31T23:59:59Z") }
}).sort({ date: 1 }).limit(10).explain("executionStats");

// OP2: Ricerca geografica entro 5 km (5 / 6378.1 radianti)
const op2Before = db.gk_moves.find({
  location: { $geoWithin: { $centerSphere: [params.targetCoords, 5 / 6378.1] } }
}).limit(20).explain("executionStats");

// OP3: Ultimi 10 movimenti di un utente
const op3Before = db.gk_moves.find({
  user_id: params.targetUserId
}).sort({ date: -1 }).limit(10).explain("executionStats");

// OP6: Analisi ambientale OSM per Paese, categoria e distanza <= 200m
const op6Before = db.osm_links.find({
  country: "PL",
  category: "forest",
  distance_m: { $lte: 200 }
}).explain("executionStats");

fs.writeFileSync("explain/OP1_prima.json", JSON.stringify(op1Before, null, 2));
fs.writeFileSync("explain/OP2_prima.json", JSON.stringify(op2Before, null, 2));
fs.writeFileSync("explain/OP3_prima.json", JSON.stringify(op3Before, null, 2));
fs.writeFileSync("explain/OP6_prima.json", JSON.stringify(op6Before, null, 2));

print("File *_prima.json salvati correttamente in explain/.");