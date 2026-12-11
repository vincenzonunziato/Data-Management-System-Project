// Ricerca di un GeoKret per codice pubblico: misura l'indice del vincolo geokret_gk_code.
// È l'accesso con cui B-OP4 dell'homework 1 registra un movimento (gk_code).
// Parametri: $gk_code
MATCH (g:GeoKret {gk_code: $gk_code})
RETURN g.gk_id AS gk_id, g.gk_code AS gk_code, g.type AS type, g.state AS state;
