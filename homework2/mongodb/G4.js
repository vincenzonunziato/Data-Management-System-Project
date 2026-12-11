// G4 - Utenti OpenCaching che hanno trovato una cache mentre c'era dentro un GeoKret
// di un utente GeoKrety, versione MongoDB.
// La permanenza va dal drop al primo movimento successivo che porta via il GeoKret:
// un grab o un archive, oppure un movimento (non un commento) fuori da quella cache.
// Tre collezioni: geokrety (proprietario), gk_moves (drop e fine della permanenza),
// logs (Found it nella cache durante la permanenza). Due $lookup con pipeline.
function G4_gk(userId) {
  return db.geokrety.find({ owner_id: userId }, { _id: 0, gk_id: 1 }).toArray().map((g) => g.gk_id);
}

function G4_pipeline(gk) {
  return [
    { $match: { gk_id: { $in: gk }, type: "drop", cache_code: { $exists: true } } },
    { $lookup: { from: "gk_moves", let: { g: "$gk_id", s: "$seq", c: "$cache_code" }, as: "fine",
                 pipeline: [
                   { $match: { $expr: { $and: [{ $eq: ["$gk_id", "$$g"] }, { $gt: ["$seq", "$$s"] }] } } },
                   { $match: { $expr: { $or: [
                       { $in: ["$type", ["grab", "archive"]] },
                       { $and: [{ $ne: ["$type", "comment"] }, { $ne: ["$cache_code", "$$c"] }] }] } } },
                   { $sort: { seq: 1 } },
                   { $limit: 1 },
                   { $project: { _id: 0, date: 1 } }] } },
    { $set: { ripreso: { $first: "$fine.date" } } },
    { $lookup: { from: "logs", let: { c: "$cache_code", da: "$date",
                                      a: { $ifNull: ["$ripreso", ISODate("9999-12-31T00:00:00Z")] } },
                 as: "testimoni",
                 pipeline: [{ $match: { $expr: { $and: [{ $eq: ["$cache_code", "$$c"] },
                                                        { $gte: ["$date", "$$da"] },
                                                        { $lt: ["$date", "$$a"] }] } } },
                            { $match: { type: "Found it" } },
                            { $group: { _id: "$user_id" } }] } },
    { $project: { _id: 0, gk_id: 1, cache: "$cache_code", lasciato: "$date", ripreso: 1,
                  possibili_testimoni: { $size: "$testimoni" } } },
    { $match: { possibili_testimoni: { $gt: 0 } } },
    { $sort: { possibili_testimoni: -1, gk_id: 1, cache: 1, lasciato: 1 } },  // lo stesso GeoKret può tornare nella stessa cache
    { $limit: 20 },
  ];
}

function G4(userId) {
  return db.gk_moves.aggregate(G4_pipeline(G4_gk(userId)), { allowDiskUse: true }).toArray();
}
