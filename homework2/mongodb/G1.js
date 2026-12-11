// G1 - Chi ha trovato questa cache ha trovato anche (solo log Found it), versione MongoDB.
// Due passi sulla collezione logs: gli utenti che hanno trovato la cache (indice
// op2_cache_code_date_id), poi tutti i loro Found it raggruppati per cache (indice
// op4_user_id_date_id con $in). Lo stato della cache richiede un $lookup su caches
// prima del $limit, altrimenti le prime 10 potrebbero non essere disponibili.
function G1_utenti(code) {
  return db.logs.distinct("user_id", { cache_code: code, type: "Found it" });
}

function G1_pipeline(code, utenti) {
  return [
    { $match: { user_id: { $in: utenti }, type: "Found it", cache_code: { $ne: code } } },
    { $group: { _id: { cache: "$cache_code", utente: "$user_id" } } },
    { $group: { _id: "$_id.cache", trovatori_comuni: { $sum: 1 } } },
    { $lookup: { from: "caches", localField: "_id", foreignField: "_id", as: "c",
                 pipeline: [{ $project: { _id: 0, status: 1, name: 1 } }] } },
    { $unwind: "$c" },
    { $match: { "c.status": "Available" } },
    { $sort: { trovatori_comuni: -1, _id: 1 } },
    { $limit: 10 },
    { $project: { _id: 0, code: "$_id", name: "$c.name", trovatori_comuni: 1 } },
  ];
}

function G1(code) {
  return db.logs.aggregate(G1_pipeline(code, G1_utenti(code)), { allowDiskUse: true }).toArray();
}
