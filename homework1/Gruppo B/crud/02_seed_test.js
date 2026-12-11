const prova = db.getSiblingDB("geocaching_crud_test");

const gkId = 1048575;
const userId = "00000000000000000000000000000001";

// Crea un utente di prova
if (!prova.gk_users.findOne({ user_id: userId })) {
  prova.gk_users.insertOne({
    user_id: userId,
    geokrety_owned: 1,
    geokrety_held: 1,
    moves_total: 0
  });
  print("Utente di prova inserito");
} else {
  print("Utente di prova già presente");
}

// Crea un GeoKret di prova
if (!prova.geokrety.findOne({ gk_id: gkId })) {
  prova.geokrety.insertOne({
    gk_id: gkId,
    gk_code: "GKFFFFF",
    type: "Traditional",
    date_created: ISODate("2026-11-23T10:00:00Z"),
    date_updated: ISODate("2026-11-23T10:00:00Z"),
    missing: false,
    moves_count: 0,
    has_path: false,
    owner_id: userId,
    holder_id: userId,
    distance_km: Double(0),
    places_count: 0
  });
  print("GeoKret di prova inserito");
} else {
  print("GeoKret di prova già presente");
}

print("GeoKrety di prova: " + prova.geokrety.countDocuments({ gk_id: gkId }));
print("Utenti di prova: " + prova.gk_users.countDocuments({ user_id: userId }));
