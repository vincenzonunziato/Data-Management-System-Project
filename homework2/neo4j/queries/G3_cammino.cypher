// G3 (seconda parte) - Cammino più breve tra due cache lungo i passaggi dei GeoKrety
// Parametri: $partenza, $arrivo
MATCH (a:Cache {code: $partenza}), (b:Cache {code: $arrivo})
MATCH p = shortestPath((a)-[:GK_HOP*..10]->(b))
RETURN [n IN nodes(p) | n.code] AS cache, length(p) AS passaggi;
