import type {
  ChunkLayer,
  FailureReason,
  FeedbackIssue,
  HitStage,
  Location,
  RefusalReason,
  Relation,
  Revision,
  SearchMode,
  ValidityState,
} from './api';

export interface SearchContext {
  collection_id: number;
  department_id: number;
  version_id: number;
  as_of: string;
}

export interface AskInitial {
  question: string;
  context: SearchContext;
  mode: SearchMode;
}

export interface AskFollowup {
  question: string;
  previous_id: number;
  context?: SearchContext;
  mode?: SearchMode;
}

export type AskPayload = AskInitial | AskFollowup;

export interface Chunk {
  id: number;
  revision_id: number;
  build_id: number;
  layer: ChunkLayer;
  parent_chunk_id: number | null;
  heading: string | null;
  start_pos: number;
  end_pos: number;
  content: string;
}

export interface Hit {
  stage: HitStage;
  rank: number;
  chunk: Chunk;
  score: number | null;
}

export interface Citation {
  claim_start: number;
  claim_end: number;
  claim: string;
  revision: Revision;
  chunk: Chunk;
  start_pos: number;
  end_pos: number;
  quote: string;
  locations: Location[];
}

export interface Timing {
  search_ms: number;
  generation_ms: number;
  verification_ms: number;
  total_ms: number;
}

interface QueryResultBase {
  id: number;
  asked_at: string;
  question: string;
  previous_id: number | null;
  context: SearchContext;
  mode: SearchMode;
  build_id: number | null;
  generator_id: number | null;
  hits: Hit[];
  related: Relation[];
  related_revisions: Revision[];
  timing: Timing;
}

export interface QueryAnswer extends QueryResultBase {
  outcome: 'answered';
  answer: string;
  citations: Citation[];
}

export interface QueryRefused extends QueryResultBase {
  outcome: 'refused';
  reason: RefusalReason;
}

export interface QueryFailed extends QueryResultBase {
  outcome: 'error';
  reason: FailureReason;
}

export type QueryResult = QueryAnswer | QueryRefused | QueryFailed;

export interface FeedbackPayload {
  positive: boolean;
  reason?: FeedbackIssue;
  comment?: string;
}

export interface GapReportRow {
  query_id: number;
  asked_at: string;
  context: SearchContext;
  question: string;
  insufficient: boolean;
  incomplete: boolean;
  comment: string | null;
}

export interface FrequencyReportRow {
  context: SearchContext;
  normalized_question: string;
  frequency: number;
  repeats: number;
  refusals: number;
  errors: number;
  refusal_reasons: RefusalReason[];
  error_reasons: FailureReason[];
}

export interface ValidityReportRow {
  revision_id: number;
  source: string;
  number: string;
  department_id: number | null;
  version_id: number | null;
  state: ValidityState;
  superseded_by: number[];
}

export interface RunInput {
  name: string;
  started_at: string;
  manifest: string;
  results: string;
}

export interface RunInfo {
  id: number;
  name: string;
  started_at: string;
}

export interface RunDetail extends RunInfo {
  manifest: string;
  results: string;
}
