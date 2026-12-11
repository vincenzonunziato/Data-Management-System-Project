const prova = db.getSiblingDB("geocaching_crud_test");

const userId = "00000000000000000000000000000003";

const risultato = prova.gk_users.updateOne(
  { user_id: userId },
  {
    $setOnInsert: {
      geokrety_owned: 0,
      geokrety_held: 0,
      moves_total: 0
    }
  },
  { upsert: true }
);

print("Utente creato: " + Boolean(risultato.upsertedId));

printjson(
  prova.gk_users.findOne(
    { user_id: userId },
    { _id: 0 }
  )
);
