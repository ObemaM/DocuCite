import type {
  Build,
  Collection,
  CollectionSettings,
  Credentials,
  DocumentText,
  Draft,
  Grant,
  Health,
  ImportResult,
  Metadata,
  ModelInfo,
  Named,
  NamedInput,
  Profile,
  ProfileInput,
  Relation,
  RelationInput,
  Revision,
  Session,
  Source,
  SourceInput,
  Transition,
  User,
  UserCreate,
  UserEdit,
} from '../types/api';
import type {
  AskPayload,
  Chunk,
  FeedbackPayload,
  FrequencyReportRow,
  GapReportRow,
  QueryResult,
  RunDetail,
  RunInfo,
  RunInput,
  ValidityReportRow,
} from '../types/rag';
import { requestBlob, requestJson, requestNoContent } from './http';

const V1 = '/api/v1';

export const api = {
  // Auth & health
  login: (body: Credentials) =>
    requestJson<Session>(
      `${V1}/auth/login`,
      { method: 'POST', body: JSON.stringify(body) },
      { auth: false }
    ),
  me: () => requestJson<User>(`${V1}/auth/me`),
  logout: () => requestNoContent(`${V1}/auth/logout`, { method: 'POST' }),
  health: () => requestJson<Health>(`${V1}/health`, { method: 'GET' }, { auth: false }),

  // Models
  listModels: () => requestJson<ModelInfo[]>(`${V1}/models`),

  // Users
  listUsers: () => requestJson<User[]>(`${V1}/users`),
  getUser: (id: number) => requestJson<User>(`${V1}/users/${id}`),
  createUser: (body: UserCreate) =>
    requestJson<User>(`${V1}/users`, { method: 'POST', body: JSON.stringify(body) }),
  updateUser: (id: number, body: UserEdit) =>
    requestJson<User>(`${V1}/users/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
  deleteUser: (id: number) => requestNoContent(`${V1}/users/${id}`, { method: 'DELETE' }),

  // Departments
  listDepartments: () => requestJson<Named[]>(`${V1}/departments`),
  createDepartment: (body: NamedInput) =>
    requestJson<Named>(`${V1}/departments`, { method: 'POST', body: JSON.stringify(body) }),
  updateDepartment: (id: number, body: NamedInput) =>
    requestJson<Named>(`${V1}/departments/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
  deleteDepartment: (id: number) =>
    requestNoContent(`${V1}/departments/${id}`, { method: 'DELETE' }),

  // Software versions
  listVersions: () => requestJson<Named[]>(`${V1}/software-versions`),
  createVersion: (body: NamedInput) =>
    requestJson<Named>(`${V1}/software-versions`, { method: 'POST', body: JSON.stringify(body) }),
  updateVersion: (id: number, body: NamedInput) =>
    requestJson<Named>(`${V1}/software-versions/${id}`, {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
  deleteVersion: (id: number) =>
    requestNoContent(`${V1}/software-versions/${id}`, { method: 'DELETE' }),

  // Collections & settings & builds
  listCollections: () => requestJson<Collection[]>(`${V1}/collections`),
  getCollection: (id: number) => requestJson<Collection>(`${V1}/collections/${id}`),
  createCollection: (body: NamedInput) =>
    requestJson<Collection>(`${V1}/collections`, { method: 'POST', body: JSON.stringify(body) }),
  updateCollection: (id: number, body: NamedInput) =>
    requestJson<Collection>(`${V1}/collections/${id}`, {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
  deleteCollection: (id: number) =>
    requestNoContent(`${V1}/collections/${id}`, { method: 'DELETE' }),
  updateCollectionSettings: (id: number, body: CollectionSettings) =>
    requestJson<Collection>(`${V1}/collections/${id}/settings`, {
      method: 'PUT',
      body: JSON.stringify(body),
    }),
  listBuilds: (collectionId: number) =>
    requestJson<Build[]>(`${V1}/collections/${collectionId}/builds`),
  startReindex: (collectionId: number) =>
    requestJson<Build>(`${V1}/collections/${collectionId}/builds`, { method: 'POST' }),
  getBuild: (buildId: number) => requestJson<Build>(`${V1}/builds/${buildId}`),

  // Grants
  listGrants: (userId: number) =>
    requestJson<Grant[]>(`${V1}/grants?user_id=${encodeURIComponent(userId)}`),
  grantCollection: (userId: number, collectionId: number) =>
    requestNoContent(`${V1}/grants/${userId}/${collectionId}`, { method: 'PUT' }),
  revokeCollection: (userId: number, collectionId: number) =>
    requestNoContent(`${V1}/grants/${userId}/${collectionId}`, { method: 'DELETE' }),

  // Sources
  listSources: (collectionId: number) =>
    requestJson<Source[]>(`${V1}/sources?collection_id=${encodeURIComponent(collectionId)}`),
  createSource: (body: SourceInput) =>
    requestJson<Source>(`${V1}/sources`, { method: 'POST', body: JSON.stringify(body) }),
  updateSource: (id: number, body: SourceInput) =>
    requestJson<Source>(`${V1}/sources/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
  deleteSource: (id: number) => requestNoContent(`${V1}/sources/${id}`, { method: 'DELETE' }),

  // Revisions, states, text, original, batch import
  listRevisions: (sourceId: number) =>
    requestJson<Revision[]>(`${V1}/revisions?source_id=${encodeURIComponent(sourceId)}`),
  getRevision: (id: number) => requestJson<Revision>(`${V1}/revisions/${id}`),
  createRevision: (body: Draft) =>
    requestJson<Revision>(`${V1}/revisions`, { method: 'POST', body: JSON.stringify(body) }),
  updateRevision: (id: number, body: Metadata) =>
    requestJson<Revision>(`${V1}/revisions/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
  deleteRevision: (id: number) => requestNoContent(`${V1}/revisions/${id}`, { method: 'DELETE' }),
  transitionRevision: (id: number, body: Transition) =>
    requestJson<Revision>(`${V1}/revisions/${id}/states`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  getDocumentText: (revisionId: number, queryId?: number) => {
    const qs = queryId ? `?query_id=${encodeURIComponent(queryId)}` : '';
    return requestJson<DocumentText>(`${V1}/revisions/${revisionId}/text${qs}`);
  },
  downloadOriginal: (revisionId: number, fallbackName: string, queryId?: number) => {
    const qs = queryId ? `?query_id=${encodeURIComponent(queryId)}` : '';
    return requestBlob(`${V1}/revisions/${revisionId}/original${qs}`, fallbackName);
  },
  batchImport: (files: File[], manifest: Metadata[]) => {
    const form = new FormData();
    for (const file of files) {
      form.append('files', file, file.name);
    }
    form.append('manifest', JSON.stringify(manifest));
    return requestJson<ImportResult[]>(`${V1}/imports`, { method: 'POST', body: form });
  },

  // Relations
  listRelations: (revisionId: number) =>
    requestJson<Relation[]>(`${V1}/relations?revision_id=${encodeURIComponent(revisionId)}`),
  createRelation: (body: RelationInput) =>
    requestJson<Relation>(`${V1}/relations`, { method: 'POST', body: JSON.stringify(body) }),
  updateRelation: (id: number, body: RelationInput) =>
    requestJson<Relation>(`${V1}/relations/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
  deleteRelation: (id: number) => requestNoContent(`${V1}/relations/${id}`, { method: 'DELETE' }),

  // Indexing profiles
  listProfiles: () => requestJson<Profile[]>(`${V1}/profiles`),
  createProfile: (body: ProfileInput) =>
    requestJson<Profile>(`${V1}/profiles`, { method: 'POST', body: JSON.stringify(body) }),

  // Queries, chunks, feedback
  ask: (body: AskPayload) =>
    requestJson<QueryResult>(`${V1}/queries`, { method: 'POST', body: JSON.stringify(body) }),
  getQuery: (id: number) => requestJson<QueryResult>(`${V1}/queries/${id}`),
  getChunk: (chunkId: number, queryId?: number) => {
    const qs = queryId ? `?query_id=${encodeURIComponent(queryId)}` : '';
    return requestJson<Chunk>(`${V1}/chunks/${chunkId}${qs}`);
  },
  sendFeedback: (queryId: number, body: FeedbackPayload) =>
    requestJson<FeedbackPayload>(`${V1}/queries/${queryId}/feedback`, {
      method: 'PUT',
      body: JSON.stringify(body),
    }),

  // Reports (JSON + XLSX/CSV download)
  getGapsReport: (start: string, end: string, departmentId: number) =>
    requestJson<GapReportRow[]>(
      `${V1}/reports/gaps?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}&department_id=${departmentId}&format=json`
    ),
  downloadGapsReport: (start: string, end: string, departmentId: number, format: 'xlsx' | 'csv') =>
    requestBlob(
      `${V1}/reports/gaps?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}&department_id=${departmentId}&format=${format}`,
      `gaps_${start}_${end}.${format}`
    ),
  getRequestsReport: (start: string, end: string, departmentId: number) =>
    requestJson<FrequencyReportRow[]>(
      `${V1}/reports/requests?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}&department_id=${departmentId}&format=json`
    ),
  downloadRequestsReport: (
    start: string,
    end: string,
    departmentId: number,
    format: 'xlsx' | 'csv'
  ) =>
    requestBlob(
      `${V1}/reports/requests?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}&department_id=${departmentId}&format=${format}`,
      `requests_${start}_${end}.${format}`
    ),
  getValidityReport: (collectionId: number, asOf: string) =>
    requestJson<ValidityReportRow[]>(
      `${V1}/reports/validity?collection_id=${collectionId}&as_of=${encodeURIComponent(asOf)}&format=json`
    ),
  downloadValidityReport: (collectionId: number, asOf: string, format: 'xlsx' | 'csv') =>
    requestBlob(
      `${V1}/reports/validity?collection_id=${collectionId}&as_of=${encodeURIComponent(asOf)}&format=${format}`,
      `validity_${collectionId}_${asOf}.${format}`
    ),

  // Experiment runs
  listRuns: () => requestJson<RunInfo[]>(`${V1}/runs`),
  getRun: (id: number) => requestJson<RunDetail>(`${V1}/runs/${id}`),
  saveRun: (body: RunInput) =>
    requestJson<RunInfo>(`${V1}/runs`, { method: 'POST', body: JSON.stringify(body) }),
};
