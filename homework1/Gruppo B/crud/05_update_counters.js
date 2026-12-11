const prova = db.getSiblingDB("geocaching_crud_test");

const gkId = 1048575;

// Recuperiamo il movimento già registrato
const movimento = prova.gk_moves.findOne({
  gk_id: gkId,
  seq: 1
});

if (!movimento) {
  throw new Error("Movimento non trovato");
}

// UPDATE del GeoKret
const risultatoGK = prova.geokrety.updateOne(
  { gk_id: gkId, moves_count: 0 },
  {
    $inc: { moves_count: 1 },
    $set: { date_updated: movimento.date }
  }
);

// UPDATE dell'utente
const risultatoUser = prova.gk_users.updateOne(
  { user_id: movimento.user_id, moves_total: 0 },
  {
    $inc: { moves_total: 1 },
    $set: {
      first_move: movimento.date,
      last_move: movimento.date
    }
  }
);

print("GeoKret aggiornato: " + risultatoGK.modifiedCount);
print("Utente aggiornato: " + risultatoUser.modifiedCount);

print("Contatore GeoKret:");
printjson(prova.geokrety.findOne(
  { gk_id: gkId },
  { _id: 0, gk_id: 1, moves_count: 1 }
));

print("Contatore utente:");
printjson(prova.gk_users.findOne(
  { user_id: movimento.user_id },
  { _id: 0, user_id: 1, moves_total: 1 }
));
