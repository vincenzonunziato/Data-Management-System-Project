const fs = require("fs");
fs.mkdirSync("queries", { recursive: true });

/*
 * Q1 (Riferimento OP1 — Timeline paginata degli spostamenti fisici di un GeoKret)
 * Obiettivo: recupera la seconda pagina (elementi 6-10) degli eventi fisici ("drop", "grab", "dip")
 * registrati per il GeoKret 33029 tra il 2012 e il 2025, ordinati cronologicamente.
 * Operatori utilizzati: confronto ($gte, $lte), appartenenza ($in), proiezione con esclusione _id,
 * ordinamento (sort) e paginazione (skip + limit).
 * Note prestazionali: sfrutta l'indice composto idx_gk_moves_gk_id_date per filtrare gk_id
 * e scorrere l'intervallo temporale già ordinato senza SORT in memoria.
 */
const q1 = db.gk_moves.find(
  {
    gk_id: 33029,
    date: { $gte: ISODate("2012-01-01T00:00:00Z"), $lte: ISODate("2025-12-31T23:59:59Z") },
    type: { $in: ["drop", "grab", "dip"] }
  },
  { _id: 0, seq: 1, date: 1, type: 1, waypoint: 1, distance_km: 1 }
).sort({ date: 1 }).skip(5).limit(5).toArray();

/*
 * Q2 (Riferimento OP2 — Ricerca geospaziale entro raggio con filtro altimetrico)
 * Obiettivo: individua 5 passaggi entro un raggio di 5 km dalle coordinate [14.51192, 53.545]
 * situati ad almeno 100 m di altitudine, escludendo le coordinate stimate dall'evento precedente.
 * Operatori utilizzati: filtro geospaziale ($geoWithin con $centerSphere), confronto ($gte, $ne),
 * proiezione su campo annidato ("location.coordinates") e limit.
 * Note prestazionali: utilizza l'indice geospaziale idx_gk_moves_location_2dsphere.
 */
const q2 = db.gk_moves.find(
  {
    location: { $geoWithin: { $centerSphere: [[14.51192, 53.545], 5 / 6378.1] } },
    elevation_m: { $gte: 100 },
    location_origin: { $ne: "previous_event" }
  },
  { _id: 0, gk_id: 1, date: 1, type: 1, elevation_m: 1, location_origin: 1, "location.coordinates": 1 }
).limit(5).toArray();

/*
 * Q3 (Riferimento OP1/OP3 — GeoKrety non smarriti né parcheggiati con collegamento cache affidabile)
 * Obiettivo: estrae i 5 oggetti aggiornati più di recente che non risultano né smarriti né parcheggiati,
 * hanno percorso almeno 200 km e dispongono di un collegamento esplicito via codice cache
 * oppure di un'associazione per prossimità entro 50 metri.
 * Operatori utilizzati: logici ($and, $nor, $or), confronto ($gte, $lte), proiezione,
 * ordinamento decrescente (sort) e limit.
 */
const q3 = db.geokrety.find(
  {
    $and: [
      { $nor: [{ missing: true }, { parked: true }] },
      { distance_km: { $gte: 200 } },
      {
        $or: [
          { cache_link: "code" },
          { $and: [{ cache_link: "proximity" }, { cache_distance_m: { $lte: 50 } }] }
        ]
      }
    ]
  },
  { _id: 0, gk_id: 1, gk_code: 1, type: 1, state: 1, distance_km: 1, cache_link: 1, cache_distance_m: 1 }
).sort({ date_updated: -1 }).limit(5).toArray();

/*
 * Q4 (Riferimento OP5/OP6 — Audit su array quality_flags e metadati OSM annidati)
 * Obiettivo: individua 5 associazioni OpenStreetMap entro 100 m dal waypoint che presentano
 * esattamente un'anomalia ("waypoint_far_from_cache") e il tag di superficie valorizzato.
 * Operatori utilizzati: operatori su array ($all, $size), esistenza su sotto-documento ($exists),
 * confronto ($lte), proiezione e limit.
 */
const q4 = db.osm_links.find(
  {
    quality_flags: { $all: ["waypoint_far_from_cache"], $size: 1 },
    distance_m: { $lte: 100 },
    "tags.surface": { $exists: true }
  },
  { _id: 0, waypoint: 1, country: 1, category: 1, distance_m: 1, cache_distance_m: 1, tags: 1, quality_flags: 1 }
).limit(5).toArray();

/*
 * Q5 (Riferimento OP1/OP3 — Classifica Top 10 GeoKrety per distanza totale percorsa)
 * Obiettivo: restituisce i 10 GeoKrety non smarriti con il chilometraggio cumulativo più elevato,
 * mostrando codice identificativo, tipologia, distanza totale, numero di movimenti e stato attuale.
 * Operatori utilizzati: confronto ($gt), proiezione con esclusione _id, sort decrescente e limit.
 * Note prestazionali: applica l'ottimizzazione Top-K sort in memoria senza richiedere indici
 * aggiuntivi su distance_km (evitando overhead sulle scritture di OP4).
 */
const q5 = db.geokrety.find(
  {
    missing: false,
    distance_km: { $gt: 0 }
  },
  { _id: 0, gk_id: 1, gk_code: 1, type: 1, distance_km: 1, moves_count: 1, state: 1 }
).sort({ distance_km: -1 }).limit(10).toArray();

const results = {
  Q1_timeline_paginata: q1,
  Q2_geo_quota_verificata: q2,
  Q3_geokrety_logica_cache: q3,
  Q4_audit_array_osm: q4,
  Q5_top10_distanza_km: q5
};
fs.writeFileSync("queries/output_queries.json", JSON.stringify(results, null, 2));

print("=== RISULTATI QUERY (Q1 - Q5) ===");
printjson(results);