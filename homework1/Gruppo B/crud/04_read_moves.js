const prova = db.getSiblingDB("geocaching_crud_test");

const movimenti = prova.gk_moves.find(
  { gk_id: 1048575 },
  {
    _id: 0,
    gk_id: 1,
    seq: 1,
    date: 1,
    type: 1,
    user_id: 1
  }
)
.sort({ date: 1 })
.limit(10)
.toArray();

print("Storico del GeoKret:");
printjson(movimenti);
