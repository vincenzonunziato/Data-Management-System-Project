// G3 (prima parte) - Cache raggiungibili da una cache in al massimo 3 passaggi di GeoKrety
// (lunghezza variabile sulla relazione materializzata GK_HOP)
// Parametri: $partenza
MATCH (a:Cache {code: $partenza})-[:GK_HOP*1..3]->(b:Cache)
WHERE b <> a
RETURN count(DISTINCT b) AS raggiungibili;
