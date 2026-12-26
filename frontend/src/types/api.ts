// Strictly matches work/architecture/openapi.yaml (DocuCite RAG v1.0.0)

export type Role = 'employee' | 'editor' | 'admin';
export type Strategy = 'fixed_size' | 'recursive_sentence' | 'heading_aware' | 'parent_child';
export type RelationKind = 'supplements' | 'restricts' | 'supersedes';
export type RevisionState = 'draft' | 'published' | 'archived' | 'cancelled';
export type ModelKind = 'embedding' | 'generation' | 'reranker';
export type BuildState = 'queued' | 'running' | 'active' | 'retired' | 'failed';
export type SearchMode = 'bm25' | 'dense' | 'hybrid' | 'hybrid_rerank';
export type FeedbackIssue = 'incomplete' | 'incorrect' | 'outdated' | 'citation' | 'other';
export type RefusalReason = 'insufficient' | 'conflict' | 'invalid_citation' | 'context_limit' | 'blocked';
export type FailureReason = 'model_unavailable' | 'index_unavailable' | 'timeout' | 'internal';
export type HitStage = 'bm25' | 'dense' | 'rrf' | 'rerank' | 'top' | 'related' | 'context';
export type ValidityState = 'draft' | 'future' | 'active' | 'expired' | 'cancelled' | 'archived';
export type ReportFormat = 'json' | 'xlsx' | 'csv';
export type ChunkLayer = 'single' | 'parent' | 'child';
export type LocationKind = 'page' | 'paragraph';

export interface ApiErrorBody {
  code: string;
  message: string;
  field?: string;
  filename?: string;
  query_id?: number;
}

export interface Credentials {
  email: string;
  password: string;
}

export interface User {
  id: number;
  email: string;
  role: Role;
  department_id: number;
  enabled: boolean;
}

export interface UserCreate {
  email: string;
  role: Role;
  department_id: number;
  enabled: boolean;
  password: string;
}

export interface UserEdit {
  email: string;
  role: Role;
  department_id: number;
  enabled: boolean;
  password?: string;
}

export interface Session {
  access_token: string;
  token_type: 'Bearer';
  expires_at: string;
  user: User;
}

export interface Named {
  id: number;
  name: string;
}

export interface NamedInput {
  name: string;
}

export interface Collection {
  id: number;
  name: string;
  profile_id: number | null;
  generator_id: number | null;
  active_build_id: number | null;
}

export interface Source {
  id: number;
  collection_id: number;
  name: string;
}

export interface SourceInput {
  collection_id: number;
  name: string;
}

export interface Grant {
  user_id: number;
  collection_id: number;
}

export interface Scope {
  department_id: number;
  version_id: number;
}

export interface Metadata {
  source_id: number;
  number: string;
  valid_from: string;
  valid_to: string | null;
  scopes: Scope[];
}

export interface Draft extends Metadata {
  filename: string;
  original: string;
}

export interface Revision extends Metadata {
  id: number;
  filename: string;
  status: RevisionState;
}

export interface Transition {
  status: RevisionState;
  effective_at: string;
}

export interface Location {
  ordinal: number;
  kind: LocationKind;
  start_pos: number;
  end_pos: number;
}

export interface DocumentText {
  revision: Revision;
  body: string;
  locations: Location[];
  history: Transition[];
}

export interface RelationInput {
  from_id: number;
  to_id: number;
  kind: RelationKind;
}

export interface Relation extends RelationInput {
  id: number;
}

export interface ImportedItem {
  filename: string;
  revision: Revision;
}

export interface RejectedItem {
  filename: string;
  error: ApiErrorBody;
}

export type ImportResult = ImportedItem | RejectedItem;

export interface ProfileInput {
  name: string;
  strategy: Strategy;
  window_size: number;
  overlap: number;
  parent_size: number;
  embedding_model_id: number;
  tokenizer: string;
}

export interface Profile extends ProfileInput {
  id: number;
}

export interface CollectionSettings {
  profile_id: number;
  generator_id: number;
}

export interface Build {
  id: number;
  collection_id: number;
  profile_id: number;
  started_at: string;
  finished_at: string | null;
  status: BuildState;
  progress: number;
  error: string | null;
}

export interface Health {
  database: boolean;
  lm_studio: boolean;
}

export interface ModelInfo {
  id: number;
  name: string;
  kind: ModelKind;
  dimensions: number | null;
  available: boolean;
}
