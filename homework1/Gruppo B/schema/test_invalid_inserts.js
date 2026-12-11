try {
  const risultato = db.geokrety.insertOne({
    gk_id: "12345", // ERRORE VOLUTO: stringa anziché intero
    gk_code: "GK3039",
    type: "Traditional",
    date_created: new Date(),
    date_updated: new Date(),
    missing: false,
    moves_count: 0,
    has_path: false
  });

  // Sicurezza: se il validatore non funziona, elimina il test.
  db.geokrety.deleteOne({ _id: risultato.insertedId });
  throw new Error("TEST FALLITO: inserimento non rifiutato");

} catch (e) {
  if (e.code !== 121) throw e;

  print("TEST SUPERATO: inserimento rifiutato");
  print("Messaggio: " + e.message);
  print("Dettagli:");
  printjson(e.errInfo ?? e.errorResponse?.errInfo);
}
