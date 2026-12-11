// G1 - Chi ha trovato questa cache ha trovato anche: le 10 cache disponibili
// trovate dal maggior numero degli stessi utenti (solo log Found it)
// Parametri: $code
MATCH (c:Cache {code: $code})<-[:LOGGED {type: 'Found it'}]-(u:OcUser)
      -[:LOGGED {type: 'Found it'}]->(altra:Cache)
WHERE altra <> c AND altra.status = 'Available'
WITH altra, count(DISTINCT u) AS trovatori_comuni
RETURN altra.code AS code, altra.name AS name, trovatori_comuni
ORDER BY trovatori_comuni DESC, code
LIMIT 10;
