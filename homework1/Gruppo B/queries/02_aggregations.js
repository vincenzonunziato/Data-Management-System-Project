const fs = require("fs");
fs.mkdirSync("queries", { recursive: true });

/*
 * AGG1 (Riferimento OP6 — Analisi ambientale OSM e affidabilità dei collegamenti alle cache)
 * Obiettivo: aggrega per Paese ("PL", "DE", "FR") e categoria ambientale (tutte le 4 categorie
 * del dominio: "forest", "park", "trail", "attraction") gli elementi OpenStreetMap entro 300 m
 * dal waypoint, calcolando conteggio totale, distanza media e percentuale di match via codice ("code").
 * Pipeline (4 stage): $match -> $group -> $project -> $sort.
 * Impatto dell'ordine degli stage: anticipare $match riduce i documenti in ingresso al $group
 * e consente l'utilizzo dell'indice composto idx_osm_links_country_cat_dist.
 */
const agg1 = db.osm_links.aggregate([
  { $match: { country: { $in: ["PL", "DE", "FR"] }, distance_m: { $lte: 300 } } },
  {
    $group: {
      _id: { country: "$country", category: "$category" },
      totale_link: { $sum: 1 },
      distanza_media_m: { $avg: "$distance_m" },
      link_esatti_code: { $sum: { $cond: [{ $eq: ["$cache_link", "code"] }, 1, 0] } }
    }
  },
  {
    $project: {
      _id: 0,
      country: "$_id.country",
      category: "$_id.category",
      totale_link: 1,
      distanza_media_m: { $round: ["$distanza_media_m", 1] },
      perc_link_code: {
        $round: [{ $multiply: [{ $divide: ["$link_esatti_code", "$totale_link"] }, 100] }, 1]
      }
    }
  },
  { $sort: { country: 1, category: 1 } }
]).toArray();

/*
 * AGG2 (Riferimento OP3 — Storico recente di un utente arricchito con anagrafica GeoKret)
 * Obiettivo: recupera gli ultimi 5 movimenti registrati dall'utente "a0bdd8417144d5031dd7e7ec93207071"
 * e li unisce alla collezione geokrety tramite gk_id per mostrare codice, tipologia e stato attuale.
 * Pipeline (6 stage): $match -> $sort -> $limit -> $lookup -> $unwind -> $project.
 * Impatto dell'ordine degli stage: eseguire $match, $sort e $limit: 5 (coperti dall'indice
 * idx_gk_moves_user_id_date) prima di $lookup limita il join a soli 5 documenti anziché a tutti
 * i 322 movimenti dell'utente.
 */
const agg2 = db.gk_moves.aggregate([
  { $match: { user_id: "a0bdd8417144d5031dd7e7ec93207071" } },
  { $sort: { date: -1 } },
  { $limit: 5 },
  {
    $lookup: {
      from: "geokrety",
      localField: "gk_id",
      foreignField: "gk_id",
      as: "geokret_info"
    }
  },
  { $unwind: "$geokret_info" },
  {
    $project: {
      _id: 0,
      date: 1,
      type: 1,
      waypoint: 1,
      gk_id: 1,
      gk_code: "$geokret_info.gk_code",
      gk_type: "$geokret_info.type",
      stato_attuale: "$geokret_info.state"
    }
  }
]).toArray();

/*
 * AGG3 (Riferimento OP5 — Distribuzione delle anomalie quality_flags per tipologia di movimento)
 * Obiettivo: esplode l'array quality_flags sui movimenti segnalati in gk_moves e conta le occorrenze
 * per coppia (flag, move_type), calcolando la distanza media dalla geocache associata.
 * Pipeline (5 stage): $match -> $unwind -> $group -> $project -> $sort.
 * Impatto dell'ordine degli stage: il $match iniziale scarta oltre 3 milioni di documenti privi
 * di segnalazioni prima di eseguire $unwind, evitando di espandere array inesistenti o vuoti.
 */
const agg3 = db.gk_moves.aggregate([
  { $match: { quality_flags: { $exists: true, $ne: [] } } },
  { $unwind: "$quality_flags" },
  {
    $group: {
      _id: { flag: "$quality_flags", move_type: "$type" },
      occorrenze: { $sum: 1 },
      distanza_media_cache_m: { $avg: "$cache_distance_m" }
    }
  },
  {
    $project: {
      _id: 0,
      flag: "$_id.flag",
      move_type: "$_id.move_type",
      occorrenze: 1,
      distanza_media_cache_m: { $round: ["$distanza_media_cache_m", 1] }
    }
  },
  { $sort: { flag: 1, move_type: 1 } }
]).toArray();

const aggResults = {
  AGG1_affidabilita_osm_cache: agg1,
  AGG2_cronologia_utente_arricchita: agg2,
  AGG3_audit_quality_flags_moves: agg3
};
fs.writeFileSync("queries/output_aggregations.json", JSON.stringify(aggResults, null, 2));

print("=== RISULTATI AGGREGATION (AGG1 - AGG3) ===");
printjson(aggResults);