import type { BuildState, RevisionState, ValidityState } from '../types/api';
import {
  BUILD_STATE_LABELS,
  REVISION_STATE_LABELS,
  VALIDITY_LABELS,
} from '../utils/labels';

export function RevisionStatusBadge({ status }: { status: RevisionState }) {
  const variant =
    status === 'published'
      ? 'badge-success'
      : status === 'draft'
        ? 'badge-warning'
        : status === 'cancelled'
          ? 'badge-danger'
          : '';
  return <span className={`badge ${variant}`}>{REVISION_STATE_LABELS[status]}</span>;
}

export function BuildStatusBadge({ status }: { status: BuildState }) {
  const variant =
    status === 'active'
      ? 'badge-success'
      : status === 'queued' || status === 'running'
        ? 'badge-warning'
        : status === 'failed'
          ? 'badge-danger'
          : '';
  return <span className={`badge ${variant}`}>{BUILD_STATE_LABELS[status]}</span>;
}

export function ValidityStatusBadge({ state }: { state: ValidityState }) {
  const variant =
    state === 'active'
      ? 'badge-success'
      : state === 'draft' || state === 'future'
        ? 'badge-warning'
        : state === 'cancelled' || state === 'expired'
          ? 'badge-danger'
          : '';
  return <span className={`badge ${variant}`}>{VALIDITY_LABELS[state]}</span>;
}
