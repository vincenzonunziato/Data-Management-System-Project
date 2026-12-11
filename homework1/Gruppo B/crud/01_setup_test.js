const principale = db.getSiblingDB("geocaching_test");
const prova = db.getSiblingDB("geocaching_crud_test");

const collezioni = [
  "geokrety",
  "gk_moves",
  "gk_users",
  "osm_links"
];

for (const nome of collezioni) {
  const info = principale.getCollectionInfos({ name: nome })[0];

  if (!info || !info.options.validator) {
    throw new Error("Validatore mancante: " + nome);
  }

  if (prova.getCollectionInfos({ name: nome }).length > 0) {
    print("Gia presente: " + nome);
    continue;
  }

  const risultato = prova.createCollection(nome, {
    validator: info.options.validator,
    validationLevel: "strict",
    validationAction: "error"
  });

  print("Creata: " + nome + " - ok: " + risultato.ok);
}
