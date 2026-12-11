const prova = db.getSiblingDB("geocaching_crud_test");

const filtro = { gk_id: 1048575, seq: 1 };

if (prova.gk_moves.findOne(filtro)) {
  print("Movimento già presente");
} else {
  const risultato = prova.gk_moves.insertOne({
    gk_id: 1048575,
    seq: 1,
    date: ISODate("2026-11-24T09:00:00Z"),
    type: "dip",
    user_id: "00000000000000000000000000000001"
  });

  print("Movimento inserito: " + risultato.acknowledged);
}

printjson(prova.gk_moves.findOne(filtro));
