BEGIN;

CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE departments (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name varchar(150) NOT NULL,
    CHECK (name=btrim(name) AND name<>''),
    UNIQUE (name)
);

CREATE TABLE software_versions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name varchar(150) NOT NULL,
    CHECK (name=btrim(name) AND name<>''),
    UNIQUE (name)
);

CREATE TABLE users (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email varchar(254) NOT NULL,
    CHECK (email=btrim(email) AND email<>''),
    password_hash varchar(255) NOT NULL,
    CHECK (password_hash=btrim(password_hash) AND password_hash<>''),
    role varchar(8) NOT NULL,
    CHECK (role=btrim(role) AND role<>''),
    department_id bigint NOT NULL REFERENCES departments(id),
    enabled boolean NOT NULL,
    UNIQUE (email),
    CHECK (role IN ('employee','editor','admin')),
    CHECK (email = lower(email) AND email ~ '^[a-z0-9_+%-]+([.][a-z0-9_+%-]+)*@[a-z0-9-]+([.][a-z0-9-]+)+$'),
    CHECK (password_hash LIKE '$argon2id$%')
);

CREATE TABLE models (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name varchar(256) NOT NULL,
    CHECK (name=btrim(name) AND name<>''),
    kind varchar(10) NOT NULL,
    CHECK (kind=btrim(kind) AND kind<>''),
    dimensions integer,
    UNIQUE (name),
    CHECK (kind IN ('embedding','generation','reranker')),
    CHECK ((kind='embedding') = (dimensions IS NOT NULL)),
    CHECK (dimensions BETWEEN 1 AND 16000)
);

CREATE TABLE indexing_profiles (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name varchar(150) NOT NULL,
    CHECK (name=btrim(name) AND name<>''),
    strategy varchar(18) NOT NULL,
    CHECK (strategy=btrim(strategy) AND strategy<>''),
    window_size integer NOT NULL,
    overlap integer NOT NULL,
    parent_size integer NOT NULL,
    embedding_model_id bigint NOT NULL REFERENCES models(id),
    tokenizer varchar(256) NOT NULL,
    CHECK (tokenizer=btrim(tokenizer) AND tokenizer<>''),
    UNIQUE (name),
    CHECK (strategy IN ('fixed_size','recursive_sentence','heading_aware','parent_child')),
    CHECK (overlap >= 0 AND overlap < window_size AND window_size <= parent_size AND parent_size <= 8192)
);

CREATE TABLE collections (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name varchar(150) NOT NULL,
    CHECK (name=btrim(name) AND name<>''),
    profile_id bigint REFERENCES indexing_profiles(id),
    generator_id bigint REFERENCES models(id),
    UNIQUE (name)
);

CREATE TABLE access_grants (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users(id),
    collection_id bigint NOT NULL REFERENCES collections(id),
    UNIQUE (user_id, collection_id)
);

CREATE TABLE sources (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    collection_id bigint NOT NULL REFERENCES collections(id),
    name varchar(150) NOT NULL,
    CHECK (name=btrim(name) AND name<>''),
    UNIQUE (collection_id, name)
);

CREATE TABLE revisions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id bigint NOT NULL REFERENCES sources(id),
    number varchar(32) NOT NULL,
    CHECK (number=btrim(number) AND number<>''),
    valid_from date NOT NULL,
    valid_to date,
    filename varchar(255) NOT NULL,
    CHECK (filename=btrim(filename) AND filename<>''),
    original bytea NOT NULL,
    body text NOT NULL,
    CHECK (btrim(body)<>''),
    extractor varchar(256) NOT NULL,
    CHECK (extractor=btrim(extractor) AND extractor<>''),
    UNIQUE (source_id, number),
    CHECK (valid_to > valid_from),
    CHECK (octet_length(original) BETWEEN 1 AND 20971520),
    CHECK (filename ~* '[.](pdf|docx|md|txt)$'),
    CHECK (char_length(body) BETWEEN 1 AND 20000000)
);

CREATE TABLE revision_scopes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    revision_id bigint NOT NULL REFERENCES revisions(id),
    department_id bigint NOT NULL REFERENCES departments(id),
    version_id bigint NOT NULL REFERENCES software_versions(id),
    UNIQUE (revision_id, department_id, version_id)
);

CREATE TABLE revision_states (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    revision_id bigint NOT NULL REFERENCES revisions(id),
    effective_at timestamptz NOT NULL,
    status varchar(9) NOT NULL,
    CHECK (status=btrim(status) AND status<>''),
    UNIQUE (revision_id, effective_at),
    CHECK (status IN ('draft','published','archived','cancelled'))
);

CREATE TABLE relations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    from_id bigint NOT NULL REFERENCES revisions(id),
    to_id bigint NOT NULL REFERENCES revisions(id),
    kind varchar(16) NOT NULL,
    CHECK (kind=btrim(kind) AND kind<>''),
    UNIQUE (from_id, to_id),
    CHECK (from_id <> to_id),
    CHECK (kind IN ('supplements','restricts','supersedes'))
);

CREATE TABLE locations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    revision_id bigint NOT NULL REFERENCES revisions(id),
    ordinal integer NOT NULL,
    start_pos integer NOT NULL,
    end_pos integer NOT NULL,
    UNIQUE (revision_id, ordinal),
    CHECK (ordinal > 0 AND start_pos >= 0 AND end_pos >= start_pos)
);

CREATE TABLE builds (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    collection_id bigint NOT NULL REFERENCES collections(id),
    started_at timestamptz NOT NULL,
    profile_id bigint NOT NULL REFERENCES indexing_profiles(id),
    status varchar(9) NOT NULL,
    CHECK (status=btrim(status) AND status<>''),
    progress integer NOT NULL,
    error text,
    CHECK (btrim(error)<>''),
    finished_at timestamptz,
    UNIQUE (collection_id, started_at),
    CHECK (status IN ('queued','running','active','retired','failed')),
    CHECK (progress BETWEEN 0 AND 100),
    CHECK (finished_at >= started_at),
    CHECK ((status='failed') = (error IS NOT NULL)),
    CHECK (status NOT IN ('active','retired') OR (progress=100 AND finished_at IS NOT NULL))
);

CREATE TABLE chunks (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    build_id bigint NOT NULL REFERENCES builds(id),
    revision_id bigint NOT NULL REFERENCES revisions(id),
    layer varchar(6) NOT NULL,
    CHECK (layer=btrim(layer) AND layer<>''),
    start_pos integer NOT NULL,
    end_pos integer NOT NULL,
    parent_chunk_id bigint REFERENCES chunks(id),
    heading text,
    CHECK (btrim(heading)<>''),
    content text NOT NULL,
    CHECK (btrim(content)<>''),
    fts tsvector GENERATED ALWAYS AS (to_tsvector('pg_catalog.russian'::regconfig, content)) STORED NOT NULL,
    UNIQUE (build_id, revision_id, layer, start_pos),
    CHECK (layer IN ('single','parent','child')),
    CHECK ((layer='child') = (parent_chunk_id IS NOT NULL)),
    CHECK (parent_chunk_id <> id),
    CHECK (start_pos >= 0 AND end_pos > start_pos AND char_length(content)=end_pos-start_pos)
);

CREATE TABLE terms (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    chunk_id bigint NOT NULL REFERENCES chunks(id),
    position integer NOT NULL,
    lexeme text NOT NULL,
    CHECK (btrim(lexeme)<>''),
    UNIQUE (chunk_id, position),
    CHECK (position > 0)
);

CREATE TABLE chunk_embeddings (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    chunk_id bigint NOT NULL REFERENCES chunks(id),
    embedding_model_id bigint NOT NULL REFERENCES models(id),
    embedding vector NOT NULL,
    UNIQUE (chunk_id, embedding_model_id),
    CHECK (vector_norm(embedding)>0)
);

CREATE TABLE queries (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users(id),
    asked_at timestamptz NOT NULL,
    previous_id bigint REFERENCES queries(id),
    collection_id bigint NOT NULL REFERENCES collections(id),
    department_id bigint NOT NULL REFERENCES departments(id),
    version_id bigint NOT NULL REFERENCES software_versions(id),
    as_of date NOT NULL,
    build_id bigint REFERENCES builds(id),
    generator_id bigint REFERENCES models(id),
    question varchar(2000) NOT NULL,
    CHECK (question=btrim(question) AND question<>''),
    mode varchar(15) NOT NULL,
    CHECK (mode=btrim(mode) AND mode<>''),
    outcome varchar(8) NOT NULL,
    CHECK (outcome=btrim(outcome) AND outcome<>''),
    reason varchar(20),
    CHECK (reason=btrim(reason) AND reason<>''),
    answer text,
    CHECK (btrim(answer)<>''),
    search_ms integer NOT NULL,
    generation_ms integer NOT NULL,
    verification_ms integer NOT NULL,
    total_ms integer NOT NULL,
    UNIQUE (user_id, asked_at),
    CHECK (mode IN ('bm25','dense','hybrid','hybrid_rerank')),
    CHECK (outcome IN ('answered','refused','error')),
    CHECK ((outcome='answered' AND answer IS NOT NULL AND reason IS NULL) OR (outcome='refused' AND answer IS NULL AND reason IS NOT NULL AND reason IN ('insufficient','conflict','invalid_citation','context_limit','blocked')) OR (outcome='error' AND answer IS NULL AND reason IS NOT NULL AND reason IN ('model_unavailable','index_unavailable','timeout','internal'))),
    CHECK (generation_ms >= 0 AND verification_ms >= 0 AND search_ms >= 0 AND total_ms >= search_ms),
    CHECK (previous_id <> id)
);

CREATE TABLE hits (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    query_id bigint NOT NULL REFERENCES queries(id),
    stage varchar(8) NOT NULL,
    CHECK (stage=btrim(stage) AND stage<>''),
    rank integer NOT NULL,
    chunk_id bigint NOT NULL REFERENCES chunks(id),
    score float8,
    UNIQUE (query_id, stage, rank),
    CHECK (stage IN ('bm25','dense','rrf','rerank','top','related','context')),
    CHECK (rank > 0)
);

CREATE TABLE citations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    query_id bigint NOT NULL REFERENCES queries(id),
    claim_start integer NOT NULL,
    claim_end integer NOT NULL,
    chunk_id bigint NOT NULL REFERENCES chunks(id),
    start_pos integer NOT NULL,
    end_pos integer NOT NULL,
    UNIQUE (query_id, claim_start, claim_end, chunk_id, start_pos, end_pos),
    CHECK (claim_start >= 0 AND claim_end > claim_start AND start_pos >= 0 AND end_pos > start_pos)
);

CREATE TABLE feedback (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    query_id bigint NOT NULL REFERENCES queries(id),
    positive boolean NOT NULL,
    reason varchar(10),
    CHECK (reason=btrim(reason) AND reason<>''),
    comment varchar(2000),
    CHECK (comment=btrim(comment) AND comment<>''),
    updated_at timestamptz NOT NULL,
    UNIQUE (query_id),
    CHECK (positive OR reason IS NOT NULL),
    CHECK (reason IN ('incomplete','incorrect','outdated','citation','other'))
);

CREATE TABLE runs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name varchar(150) NOT NULL,
    CHECK (name=btrim(name) AND name<>''),
    started_at timestamptz NOT NULL,
    manifest bytea NOT NULL,
    results bytea NOT NULL,
    UNIQUE (name),
    CHECK (octet_length(manifest)>0 AND octet_length(results)>0)
);

CREATE INDEX chunks_fts ON chunks USING gin(fts);
CREATE INDEX relations_target ON relations(to_id);
CREATE INDEX queries_period ON queries(department_id,asked_at);
CREATE UNIQUE INDEX one_active ON builds(collection_id) WHERE status='active';
CREATE UNIQUE INDEX one_pending ON builds(collection_id) WHERE status IN ('queued','running');

CREATE FUNCTION guard_embedding() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS (SELECT FROM models WHERE id=NEW.embedding_model_id
   AND kind='embedding' AND dimensions=vector_dims(NEW.embedding)) THEN
   RAISE EXCEPTION 'Embedding model or dimension mismatch' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER check_embedding BEFORE INSERT OR UPDATE ON chunk_embeddings
FOR EACH ROW EXECUTE FUNCTION guard_embedding();

CREATE FUNCTION fixed_definition() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 RAISE EXCEPTION 'Create a new definition' USING ERRCODE='23514';
END $$;
CREATE TRIGGER fixed_model BEFORE UPDATE ON models FOR EACH ROW EXECUTE FUNCTION fixed_definition();
CREATE TRIGGER fixed_profile BEFORE UPDATE ON indexing_profiles FOR EACH ROW EXECUTE FUNCTION fixed_definition();

CREATE FUNCTION guard_relation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS (SELECT FROM revisions a JOIN sources sa ON sa.id=a.source_id
   JOIN sources sb ON sb.collection_id=sa.collection_id JOIN revisions b ON b.source_id=sb.id
   WHERE a.id=NEW.from_id AND b.id=NEW.to_id) THEN
   RAISE EXCEPTION 'Different collections' USING ERRCODE='23514';
 END IF;
 IF NEW.kind='supersedes' AND EXISTS (
   WITH RECURSIVE reach(v) AS (
    SELECT NEW.to_id UNION
    SELECT r.to_id FROM relations r JOIN reach ON r.from_id=reach.v
    WHERE r.kind='supersedes' AND r.id<>NEW.id
   ) SELECT FROM reach WHERE v=NEW.from_id
 ) THEN RAISE EXCEPTION 'Supersession cycle' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER check_relation BEFORE INSERT OR UPDATE ON relations FOR EACH ROW EXECUTE FUNCTION guard_relation();

CREATE FUNCTION guard_chunk() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS (SELECT FROM revisions r JOIN sources s ON s.id=r.source_id
 JOIN builds b ON b.collection_id=s.collection_id WHERE r.id=NEW.revision_id AND b.id=NEW.build_id
 AND substring(r.body FROM NEW.start_pos+1 FOR NEW.end_pos-NEW.start_pos)=NEW.content)
 OR (NEW.parent_chunk_id IS NOT NULL AND NOT EXISTS (SELECT FROM chunks p
 WHERE p.id=NEW.parent_chunk_id AND p.layer='parent' AND p.build_id=NEW.build_id
 AND p.revision_id=NEW.revision_id AND p.start_pos<=NEW.start_pos AND p.end_pos>=NEW.end_pos))
 THEN RAISE EXCEPTION 'Invalid interval or parent' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER check_chunk BEFORE INSERT OR UPDATE ON chunks FOR EACH ROW EXECUTE FUNCTION guard_chunk();

CREATE FUNCTION guard_citation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS (SELECT FROM queries q JOIN hits h ON h.query_id=q.id AND h.stage='context'
 JOIN chunks c ON c.id=h.chunk_id AND c.build_id=q.build_id
 WHERE q.id=NEW.query_id AND q.outcome='answered' AND c.id=NEW.chunk_id
 AND NEW.claim_end<=char_length(q.answer) AND NEW.start_pos>=c.start_pos AND NEW.end_pos<=c.end_pos)
 THEN RAISE EXCEPTION 'Unsupported citation' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER check_citation BEFORE INSERT OR UPDATE ON citations FOR EACH ROW EXECUTE FUNCTION guard_citation();
COMMIT;
