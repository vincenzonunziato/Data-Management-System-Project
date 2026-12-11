// A-OP1 - Cache disponibili entro un raggio da un punto, le 20 più vicine
// Ordinate per distanza esatta, come $near in MongoDB; a parità di distanza per codice.
// Parametri: $lon, $lat, $raggio_m
WITH point({longitude: $lon, latitude: $lat}) AS centro
MATCH (c:Cache)
WHERE c.status = 'Available' AND point.distance(c.location, centro) <= $raggio_m
WITH c, point.distance(c.location, centro) AS distanza
RETURN c.code AS code, c.name AS name, c.type AS type, round(distanza) AS distanza_m
ORDER BY distanza, code
LIMIT 20;
