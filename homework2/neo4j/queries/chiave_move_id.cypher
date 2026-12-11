// Ricerca di un movimento per move_id: misura l'indice del vincolo move_move_id.
// move_id è la chiave dei movimenti registrati di GeoKrety (non dei punti del percorso).
// Lo stesso indice controlla l'unicità di move_id a ogni movimento registrato da B-OP4.
// Parametri: $move_id
MATCH (m:Move {move_id: $move_id})-[:OF]->(g:GeoKret)
RETURN m.move_id AS move_id, m.seq AS seq, m.date AS date, m.type AS type, g.gk_id AS gk_id;
