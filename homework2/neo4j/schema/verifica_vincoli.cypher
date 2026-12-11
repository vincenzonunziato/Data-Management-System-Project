// Controlli che sostituiscono le regole $jsonSchema dell'homework 1 che Neo4j non sa imporre.
// Ogni query deve restituire 0 violazioni. Si eseguono dopo l'import e dopo le scritture
// (esegui_verifiche.py). Il conteggio va fatto in un WITH senza altre colonne: con la stringa
// del controllo nello stesso RETURN, zero violazioni darebbero zero righe invece di una riga con 0.

// Valori ammessi (enum di $jsonSchema)
MATCH (c:Cache) WHERE NOT c.status IN ['Available', 'Temporarily unavailable', 'Archived']
WITH count(c) AS violazioni
RETURN 'Cache.status fuori dai valori ammessi' AS controllo, violazioni;

// Intervalli (minimum / maximum di $jsonSchema)
MATCH (c:Cache) WHERE NOT (1 <= c.difficulty <= 5) OR NOT (1 <= c.terrain <= 5)
WITH count(c) AS violazioni
RETURN 'difficulty o terrain fuori da 1-5' AS controllo, violazioni;

// Regole tra campi ($expr dell'homework 1)
MATCH (u:OcUser) WHERE u.founds > u.logs_total OR u.first_log > u.last_log
WITH count(u) AS violazioni
RETURN 'OcUser: founds > logs_total o first_log > last_log' AS controllo, violazioni;

// Estremi delle relazioni: Neo4j non vincola le label agli estremi di un tipo di relazione.
// Tutti i tipi, con le sole combinazioni del modello (OWNS ne ha due).
MATCH (x)-[r]->(y)
WITH type(r) + ':' + head(labels(x)) + '->' + head(labels(y)) AS forma, count(*) AS n
WHERE NOT forma IN ['LOGGED:OcUser->Cache', 'OWNS:OcUser->Cache', 'OWNS:GkUser->GeoKret',
                    'HOLDS:GkUser->GeoKret', 'IN_CACHE:GeoKret->Cache', 'OF:Move->GeoKret',
                    'NEXT:Move->Move', 'MADE:GkUser->Move', 'AT:Move->Cache',
                    'GK_HOP:Cache->Cache', 'NEAR:Cache->OsmFeature']
WITH sum(n) AS violazioni
RETURN 'Relazioni con label sbagliate agli estremi (tutti i tipi)' AS controllo, violazioni;

// Cardinalità: una cache ha un solo proprietario, un movimento un solo GeoKret e al più un successivo
MATCH (c:Cache) WHERE COUNT { (c)<-[:OWNS]-() } <> 1
WITH count(c) AS violazioni
RETURN 'Cache senza proprietario o con più proprietari' AS controllo, violazioni;

MATCH (m:Move) WHERE COUNT { (m)-[:OF]->() } <> 1 OR COUNT { (m)-[:NEXT]->() } > 1
WITH count(m) AS violazioni
RETURN 'Move con OF diverso da 1 o più NEXT' AS controllo, violazioni;

// Catena dei movimenti: NEXT resta nello stesso GeoKret e va da seq a seq + 1
MATCH (m1:Move)-[:NEXT]->(m2:Move), (m1)-[:OF]->(g1:GeoKret), (m2)-[:OF]->(g2:GeoKret)
WHERE g1 <> g2 OR m2.seq <> m1.seq + 1
WITH count(*) AS violazioni
RETURN 'NEXT tra GeoKrety diversi o con seq non consecutivi' AS controllo, violazioni;

// Chiave dei movimenti: la coppia (GeoKret, seq) è unica. move_id esiste solo per i movimenti
// registrati, non per i punti del percorso, quindi il vincolo su move_id non basta.
MATCH (g:GeoKret)<-[:OF]-(m:Move)
WITH g, m.seq AS seq, count(*) AS n
WHERE n > 1
WITH count(*) AS violazioni
RETURN 'Coppie (GeoKret, seq) ripetute' AS controllo, violazioni;

// Ogni catena ha un solo inizio, ed è il movimento con seq 1
MATCH (g:GeoKret)<-[:OF]-(m:Move)
WHERE NOT EXISTS { ()-[:NEXT]->(m) }
WITH g, count(m) AS inizi, min(m.seq) AS seq_iniziale
WHERE inizi <> 1 OR seq_iniziale <> 1
WITH count(g) AS violazioni
RETURN 'GeoKrety con catena senza un unico inizio a seq 1' AS controllo, violazioni;

// Contatori derivati: founds della cache = log Found it + Attended (verificato nell'homework 1)
MATCH (c:Cache)
WITH c, COUNT { (c)<-[l:LOGGED]-() WHERE l.type IN ['Found it', 'Attended'] } AS dai_log
WHERE c.founds <> dai_log
WITH count(c) AS violazioni
RETURN 'Cache.founds diverso dai log Found it + Attended' AS controllo, violazioni;
