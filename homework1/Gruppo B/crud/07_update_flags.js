const prova = db.getSiblingDB("geocaching_crud_test");

const filtro = { gk_id: 1048575, seq: 1 };

if (!prova.gk_moves.findOne(filtro)) {
  throw new Error("Movimento di prova non trovato");
}

// 1. Aggiungiamo una segnalazione e una posizione di prova
prova.gk_moves.updateOne(
  filtro,
  {
    $addToSet: { quality_flags: "position_to_verify" },
    $set: {
      location: {
        type: "Point",
        coordinates: [14.20, 40.80]
      }
    }
  }
);

// 2. Correggiamo la longitudine nell'array annidato
prova.gk_moves.updateOne(
  filtro,
  {
    $set: { "location.coordinates.0": 14.25 }
  }
);

print("Dopo la correzione:");
printjson(prova.gk_moves.findOne(filtro, {
  _id: 0,
  location: 1,
  quality_flags: 1
}));

// 3. Rimuoviamo la segnalazione dopo la verifica
prova.gk_moves.updateOne(
  filtro,
  {
    $pull: { quality_flags: "position_to_verify" }
  }
);

print("Dopo la rimozione della segnalazione:");
printjson(prova.gk_moves.findOne(filtro, {
  _id: 0,
  location: 1,
  quality_flags: 1
}));
