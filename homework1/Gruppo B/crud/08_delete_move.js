const prova = db.getSiblingDB("geocaching_crud_test");

const filtro = { gk_id: 1048575, seq: 1 };
const movimento = prova.gk_moves.findOne(filtro);

if (!movimento) {
  print("Movimento gia' assente: nessuna cancellazione");
} else {
  // 1. DELETE: elimina il movimento errato
  const risultato = prova.gk_moves.deleteOne({
    _id: movimento._id
  });

  print("Movimenti eliminati: " + risultato.deletedCount);

  if (risultato.deletedCount === 1) {
    // 2. Aggiorna il contatore del GeoKret di prova
    prova.geokrety.updateOne(
      { gk_id: 1048575, moves_count: { $gte: 1 } },
      {
        $inc: { moves_count: -1 },
        $set: {
          date_updated: ISODate("2026-11-23T10:00:00Z")
        }
      }
    );

    // 3. Aggiorna il contatore dell'utente di prova
    prova.gk_users.updateOne(
      { user_id: movimento.user_id, moves_total: { $gte: 1 } },
      {
        $inc: { moves_total: -1 },
        $unset: { first_move: "", last_move: "" }
      }
    );
  }
}

// Verifica finale
print("Movimenti rimasti: " +
  prova.gk_moves.countDocuments(filtro));

print("GeoKret:");
printjson(prova.geokrety.findOne(
  { gk_id: 1048575 },
  { _id: 0, gk_id: 1, moves_count: 1 }
));

print("Utente:");
printjson(prova.gk_users.findOne(
  { user_id: "00000000000000000000000000000001" },
  { _id: 0, user_id: 1, moves_total: 1 }
));
