// G4 - Utenti OpenCaching che hanno trovato una cache mentre c'era dentro un GeoKret
// di un utente GeoKrety. 4 livelli: GkUser -> GeoKret <- Move -> Cache <- OcUser.
// La permanenza va dal drop al primo movimento successivo che porta via il GeoKret:
// un grab o un archive, oppure un movimento (non un commento) fuori da quella cache.
// Non la chiudono un commento né un met, un drop o un dip nella stessa cache.
// Le date lungo la catena NEXT non diminuiscono mai (verificato in import), quindi la
// data minima tra i movimenti che chiudono la permanenza è quella del primo.
// Parametri: $user_id
MATCH (:GkUser {user_id: $user_id})-[:OWNS]->(g:GeoKret)<-[:OF]-(m:Move {type: 'drop'})-[:AT]->(c:Cache)
OPTIONAL MATCH (m)-[:NEXT*1..]->(fine:Move)
WHERE fine.type IN ['grab', 'archive']
   OR (coalesce(fine.type, '') <> 'comment' AND NOT EXISTS { (fine)-[:AT]->(c) })
WITH g, m, c, min(fine.date) AS ripreso
MATCH (c)<-[l:LOGGED {type: 'Found it'}]-(u:OcUser)
WHERE l.date >= m.date AND (ripreso IS NULL OR l.date < ripreso)
RETURN g.gk_id AS gk_id, c.code AS cache, m.date AS lasciato, ripreso,
       count(DISTINCT u) AS possibili_testimoni
ORDER BY possibili_testimoni DESC, gk_id, cache, lasciato
LIMIT 20;
