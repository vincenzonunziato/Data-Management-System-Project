// G3 - Cache collegate dai viaggi dei GeoKrety, versione MongoDB.
// MongoDB non ha una collezione di collegamenti tra cache: va costruita (gk_hops) con
// $setWindowFields, come la relazione GK_HOP del grafo, e poi si usa $graphLookup.
// $graphLookup dà le cache raggiungibili e la profondità, ma non il cammino: il
// cammino più breve si ricostruisce nel codice, all'indietro dalla cache di arrivo.

function G3_costruisci_gk_hops() {
  db.gk_moves.aggregate([
    { $match: { cache_code: { $exists: true } } },
    { $setWindowFields: { partitionBy: "$gk_id", sortBy: { seq: 1 },
                          output: { a: { $shift: { output: "$cache_code", by: 1 } },
                                    arrivo: { $shift: { output: "$date", by: 1 } } } } },
    { $match: { a: { $ne: null }, $expr: { $ne: ["$cache_code", "$a"] } } },
    { $group: { _id: { da: "$cache_code", a: "$a" }, geokrety: { $addToSet: "$gk_id" },
                passaggi: { $sum: 1 }, primo: { $min: "$arrivo" }, ultimo: { $max: "$arrivo" } } },
    { $project: { _id: 0, da: "$_id.da", a: "$_id.a", geokrety: { $size: "$geokrety" },
                  passaggi: 1, primo: 1, ultimo: 1 } },
    { $out: "gk_hops" },
  ], { allowDiskUse: true });
  db.gk_hops.createIndex({ da: 1 }, { name: "g3_da" });
  return db.gk_hops.estimatedDocumentCount();
}

function G3_raggiungibili_pipeline(partenza) {
  return [
    { $match: { _id: partenza } },
    { $graphLookup: { from: "gk_hops", startWith: "$_id", connectFromField: "a", connectToField: "da",
                      as: "archi", maxDepth: 2 } },
    { $project: { _id: 0, raggiungibili: {
        $size: { $setDifference: [{ $setUnion: ["$archi.a", []] }, [partenza]] } } } },
  ];
}

function G3_raggiungibili(partenza) {
  return db.caches.aggregate(G3_raggiungibili_pipeline(partenza)).toArray()[0];
}

// Cammino più breve. Il primo tentativo, un solo $graphLookup con maxDepth 9, fallisce:
// $graphLookup mette tutti gli archi raggiunti in un unico documento, che superava il limite
// di 16 MB dei documenti BSON (33,8 MB). Per questo la ricerca va per livelli (iterative
// deepening): profondità 0, 1, 2, ... finché la cache di arrivo compare, come una visita in
// ampiezza; il $unwind subito dopo $graphLookup restituisce un documento per arco.
function G3_cammino_pipeline(partenza, profondita) {
  return [
    { $match: { _id: partenza } },
    { $graphLookup: { from: "gk_hops", startWith: "$_id", connectFromField: "a", connectToField: "da",
                      as: "archi", maxDepth: profondita, depthField: "profondita" } },
    { $unwind: "$archi" },
    // depthField è un NumberLong: in mongosh diventa un oggetto Long, non un numero JavaScript
    { $project: { _id: 0, da: "$archi.da", a: "$archi.a", profondita: { $toInt: "$archi.profondita" } } },
  ];
}

function G3_cammino(partenza, arrivo, massimo = 10) {
  for (let d = 0; d < massimo; d++) {
    const archi = db.caches.aggregate(G3_cammino_pipeline(partenza, d), { allowDiskUse: true }).toArray();
    if (!archi.some((e) => e.a === arrivo)) continue;
    // livello minimo a cui si arriva a ogni cache
    const livello = { [partenza]: 0 };
    for (const e of archi) {
      const l = Number(e.profondita) + 1;
      if (livello[e.a] === undefined || l < livello[e.a]) livello[e.a] = l;
    }
    // all'indietro: da ogni cache si risale a una che sta un livello sopra
    const cammino = [arrivo];
    let x = arrivo;
    while (x !== partenza) {
      const e = archi.find((e) => e.a === x && livello[e.da] === livello[x] - 1);
      if (!e) throw new Error(`G3_cammino: nessun arco che arrivi a ${x} dal livello ${livello[x] - 1}`);
      x = e.da;
      cammino.unshift(x);
    }
    return { cache: cammino, passaggi: cammino.length - 1, profondita_graphlookup: d, archi_letti: archi.length };
  }
  return null;
}
