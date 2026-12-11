// G2 - Viaggio di un GeoKret: le cache toccate, in ordine di seq, versione MongoDB.
// In MongoDB la catena dei movimenti è già un ordinamento: basta seq.
// L'indice idx_gk_moves_gk_id_date del Gruppo B seleziona i movimenti del GeoKret.
function G2_pipeline(gkId) {
  return [
    { $match: { gk_id: gkId, cache_code: { $exists: true } } },
    { $sort: { seq: 1 } },
    { $lookup: { from: "caches", localField: "cache_code", foreignField: "_id", as: "c",
                 pipeline: [{ $project: { _id: 0, name: 1 } }] } },
    { $project: { _id: 0, seq: 1, date: 1, type: 1, cache: "$cache_code", name: { $first: "$c.name" } } },
  ];
}

function G2(gkId) {
  return db.gk_moves.aggregate(G2_pipeline(gkId), { allowDiskUse: true }).toArray();
}
