// Vincoli e indici del grafo Indiana Json (homework 2).
// Si creano DOPO le misure "prima" di PROFILE: l'import con neo4j-admin non crea indici.
// Neo4j crea da solo solo i due indici LOOKUP sulle label e sui tipi di relazione.

// ---------- vincoli di unicità (ognuno crea anche un indice RANGE sulla proprietà) ----------
// Chiavi delle entità: corrispondono agli _id e alle chiavi uniche di MongoDB.
CREATE CONSTRAINT cache_code IF NOT EXISTS FOR (c:Cache) REQUIRE c.code IS UNIQUE;          // A-OP2, A-OP3, G1, G3
CREATE CONSTRAINT ocuser_user_id IF NOT EXISTS FOR (u:OcUser) REQUIRE u.user_id IS UNIQUE;  // A-OP4, A-OP3
CREATE CONSTRAINT gkuser_user_id IF NOT EXISTS FOR (u:GkUser) REQUIRE u.user_id IS UNIQUE;  // AGG2, G4
CREATE CONSTRAINT geokret_gk_id IF NOT EXISTS FOR (g:GeoKret) REQUIRE g.gk_id IS UNIQUE;    // B-OP1, G2
CREATE CONSTRAINT geokret_gk_code IF NOT EXISTS FOR (g:GeoKret) REQUIRE g.gk_code IS UNIQUE;// B-OP4
CREATE CONSTRAINT osm_ref IF NOT EXISTS FOR (o:OsmFeature) REQUIRE o.osm_ref IS UNIQUE;
CREATE CONSTRAINT move_move_id IF NOT EXISTS FOR (m:Move) REQUIRE m.move_id IS UNIQUE;
CREATE CONSTRAINT logged_log_id IF NOT EXISTS FOR ()-[l:LOGGED]-() REQUIRE l.log_id IS UNIQUE;

// ---------- vincoli di esistenza e di tipo (solo Enterprise Edition) ----------
// Riprendono una parte dei validatori $jsonSchema dell'homework 1.
CREATE CONSTRAINT cache_code_esiste IF NOT EXISTS FOR (c:Cache) REQUIRE c.code IS NOT NULL;
CREATE CONSTRAINT cache_status_esiste IF NOT EXISTS FOR (c:Cache) REQUIRE c.status IS NOT NULL;
CREATE CONSTRAINT cache_status_tipo IF NOT EXISTS FOR (c:Cache) REQUIRE c.status IS :: STRING;
CREATE CONSTRAINT cache_difficulty_tipo IF NOT EXISTS FOR (c:Cache) REQUIRE c.difficulty IS :: FLOAT;
CREATE CONSTRAINT cache_terrain_tipo IF NOT EXISTS FOR (c:Cache) REQUIRE c.terrain IS :: FLOAT;
CREATE CONSTRAINT cache_location_tipo IF NOT EXISTS FOR (c:Cache) REQUIRE c.location IS :: POINT;
CREATE CONSTRAINT ocuser_user_id_esiste IF NOT EXISTS FOR (u:OcUser) REQUIRE u.user_id IS NOT NULL;
CREATE CONSTRAINT logged_type_esiste IF NOT EXISTS FOR ()-[l:LOGGED]-() REQUIRE l.type IS NOT NULL;
CREATE CONSTRAINT logged_date_esiste IF NOT EXISTS FOR ()-[l:LOGGED]-() REQUIRE l.date IS NOT NULL;
CREATE CONSTRAINT logged_date_tipo IF NOT EXISTS FOR ()-[l:LOGGED]-() REQUIRE l.date IS :: ZONED DATETIME;
CREATE CONSTRAINT logged_recommended_tipo IF NOT EXISTS FOR ()-[l:LOGGED]-() REQUIRE l.recommended IS :: BOOLEAN;
CREATE CONSTRAINT geokret_gk_id_esiste IF NOT EXISTS FOR (g:GeoKret) REQUIRE g.gk_id IS NOT NULL;
CREATE CONSTRAINT move_seq_esiste IF NOT EXISTS FOR (m:Move) REQUIRE m.seq IS NOT NULL;
CREATE CONSTRAINT move_date_esiste IF NOT EXISTS FOR (m:Move) REQUIRE m.date IS NOT NULL;
CREATE CONSTRAINT move_date_tipo IF NOT EXISTS FOR (m:Move) REQUIRE m.date IS :: ZONED DATETIME;

// ---------- indici motivati dalle operazioni ----------
CREATE POINT INDEX cache_location IF NOT EXISTS FOR (c:Cache) ON (c.location);                         // A-OP1
CREATE INDEX logged_type_date IF NOT EXISTS FOR ()-[l:LOGGED]-() ON (l.type, l.date);                  // A2
CREATE POINT INDEX move_location IF NOT EXISTS FOR (m:Move) ON (m.location);                           // B-OP2
