import { useState, type ReactNode } from 'react';
import { ChevronDown, ChevronRight, CornerDownRight, FileSearch, Link2 } from 'lucide-react';
import type { Collection, Named } from '../../types/api';
import type { Citation, FeedbackPayload, QueryResult } from '../../types/rag';
import {
  FAILURE_META,
  MODE_LABELS,
  REFUSAL_META,
  RELATION_KIND_LABELS,
} from '../../utils/labels';
import { formatDateShort, formatLocations } from '../../utils/unicode';
import { AlertBanner } from '../AlertBanner';
import { FeedbackForm } from './FeedbackForm';

interface ResultCardProps {
  result: QueryResult;
  collections: Collection[];
  departments: Named[];
  versions: Named[];
  isSelectedFollowup: boolean;
  savedFeedback?: FeedbackPayload | null;
  onFeedbackSaved: (queryId: number, fb: FeedbackPayload) => void;
  onSelectFollowup: (result: QueryResult) => void;
  onOpenCitation: (queryId: number, citation: Citation, index: number) => void;
}

function renderAnswerWithCitations(
  text: string,
  citations: Citation[],
  queryId: number,
  onOpen: (queryId: number, citation: Citation, index: number) => void
): ReactNode {
  const parts = text.split(/(\[\d+\])/g);
  return parts.map((part, i) => {
    const match = part.match(/^\[(\d+)\]$/);
    if (!match) return <span key={i}>{part}</span>;
    const idx = Number(match[1]) - 1;
    const cit = citations[idx];
    if (!cit) return <span key={i}>{part}</span>;
    return (
      <button
        key={i}
        type="button"
        className="cite-btn"
        onClick={() => onOpen(queryId, cit, idx)}
        title={`Открыть источник: ${cit.revision.filename}, ред. ${cit.revision.number}`}
      >
        [{idx + 1}]
      </button>
    );
  });
}

export function ResultCard({
  result,
  collections,
  departments,
  versions,
  isSelectedFollowup,
  savedFeedback,
  onFeedbackSaved,
  onSelectFollowup,
  onOpenCitation,
}: ResultCardProps) {
  const [showHits, setShowHits] = useState(false);

  const colName =
    collections.find((c) => c.id === result.context.collection_id)?.name ||
    `Коллекция #${result.context.collection_id}`;
  const depName =
    departments.find((d) => d.id === result.context.department_id)?.name ||
    `Подразделение #${result.context.department_id}`;
  const verName =
    versions.find((v) => v.id === result.context.version_id)?.name ||
    `Версия #${result.context.version_id}`;

  const revMap = new Map(result.related_revisions.map((r) => [r.id, r]));

  return (
    <article
      className="panel stack-md"
      style={{
        padding: '16px 18px',
        borderColor: isSelectedFollowup ? 'var(--accent-bg)' : undefined,
      }}
    >
      {/* Question & Context Header */}
      <div className="stack-sm">
        <div className="row-between">
          <div style={{ fontWeight: 600, fontSize: 15 }}>{result.question}</div>
          <span className="mono" style={{ fontSize: 12, color: 'var(--text-muted)' }}>
            #{result.id}
            {result.previous_id ? ` ← уточнение #${result.previous_id}` : ''}
          </span>
        </div>
        <div className="row" style={{ gap: 6 }}>
          <span className="badge">{colName}</span>
          <span className="badge">{depName}</span>
          <span className="badge">{verName}</span>
          <span className="badge tabular">на {formatDateShort(result.context.as_of)}</span>
          <span className="badge">{MODE_LABELS[result.mode]}</span>
        </div>
      </div>

      {/* Outcome Body */}
      {result.outcome === 'answered' && (
        <div className="stack-md">
          <div
            style={{
              padding: '12px 14px',
              background: 'var(--bg-canvas)',
              border: '1px solid var(--border-default)',
              borderRadius: 'var(--radius-md)',
              whiteSpace: 'pre-wrap',
              lineHeight: 1.6,
            }}
          >
            {renderAnswerWithCitations(result.answer, result.citations, result.id, onOpenCitation)}
          </div>

          <div className="stack-sm">
            <div className="field-label">
              Проверяемые цитаты ({result.citations.length})
            </div>
            <div className="stack-sm">
              {result.citations.map((cit, idx) => {
                const loc = formatLocations(cit.locations);
                return (
                  <div
                    key={`${cit.chunk.id}-${cit.start_pos}-${idx}`}
                    className="row-between"
                    style={{
                      padding: '8px 12px',
                      border: '1px solid var(--border-default)',
                      borderRadius: 'var(--radius-md)',
                      background: 'var(--bg-surface)',
                    }}
                  >
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div className="row" style={{ gap: 6, marginBottom: 3 }}>
                        <button
                          type="button"
                          className="cite-btn"
                          onClick={() => onOpenCitation(result.id, cit, idx)}
                        >
                          [{idx + 1}]
                        </button>
                        <span style={{ fontWeight: 500, fontSize: 13 }}>
                          {cit.revision.filename} · ред. {cit.revision.number}
                        </span>
                        {loc && <span className="badge">{loc}</span>}
                      </div>
                      <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
                        «{cit.quote}»
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => onOpenCitation(result.id, cit, idx)}
                    >
                      <FileSearch size={13} />
                      Открыть оригинал
                    </button>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}

      {result.outcome === 'refused' && (
        <AlertBanner
          variant="warning"
          title={`Честный отказ — ${REFUSAL_META[result.reason].title}`}
        >
          <div>{REFUSAL_META[result.reason].detail}</div>
          <div style={{ fontSize: 12, marginTop: 4, opacity: 0.85 }}>
            Код причины: <code className="mono">{result.reason}</code> · Ответ без подтверждённых
            цитат не сформирован.
          </div>
        </AlertBanner>
      )}

      {result.outcome === 'error' && (
        <AlertBanner
          variant="danger"
          title={`Техническая ошибка — ${FAILURE_META[result.reason].title}`}
        >
          <div>{FAILURE_META[result.reason].detail}</div>
          <div style={{ fontSize: 12, marginTop: 4, opacity: 0.85 }}>
            Код сбоя: <code className="mono">{result.reason}</code> · Это технический сбой
            инфраструктуры, а не отсутствие сведений в базе знаний.
          </div>
        </AlertBanner>
      )}

      {/* Related revisions expanded via graph */}
      {(result.related.length > 0 || result.related_revisions.length > 0) && (
        <div
          style={{
            padding: '10px 12px',
            borderRadius: 'var(--radius-md)',
            background: 'var(--bg-subtle)',
            border: '1px solid var(--border-default)',
          }}
        >
          <div className="row" style={{ gap: 6, marginBottom: 6, fontSize: 12.5, fontWeight: 600 }}>
            <Link2 size={14} />
            Учтённые связанные редакции ({result.related.length || result.related_revisions.length})
          </div>
          <div className="row" style={{ gap: 6 }}>
            {result.related.length > 0
              ? result.related.map((rel) => {
                  const fromRev = revMap.get(rel.from_id);
                  const toRev = revMap.get(rel.to_id);
                  const cls = rel.kind === 'restricts' ? 'badge-warning' : '';
                  return (
                    <span key={rel.id} className={`badge ${cls}`}>
                      {fromRev ? `${fromRev.filename} (ред. ${fromRev.number})` : `#${rel.from_id}`}{' '}
                      → {RELATION_KIND_LABELS[rel.kind].toLowerCase()} →{' '}
                      {toRev ? `${toRev.filename} (ред. ${toRev.number})` : `#${rel.to_id}`}
                    </span>
                  );
                })
              : result.related_revisions.map((rev) => (
                  <span key={rev.id} className="badge">
                    {rev.filename} (ред. {rev.number})
                  </span>
                ))}
          </div>
        </div>
      )}

      {/* Footer: Feedback, Follow-up, Timing, Hits */}
      <div
        className="row-between"
        style={{ borderTop: '1px solid var(--border-default)', paddingTop: 10 }}
      >
        <div>
          {result.outcome !== 'error' ? (
            <FeedbackForm
              queryId={result.id}
              initial={savedFeedback}
              onSaved={(fb) => onFeedbackSaved(result.id, fb)}
            />
          ) : (
            <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
              Оценка недоступна для технических ошибок
            </span>
          )}
        </div>

        <div className="row">
          <span
            className="mono tabular"
            style={{ fontSize: 11.5, color: 'var(--text-muted)' }}
            title="Время этапов: поиск / генерация / проверка / всего"
          >
            {result.timing.search_ms} + {result.timing.generation_ms} +{' '}
            {result.timing.verification_ms} = {result.timing.total_ms} мс
          </span>

          {result.hits.length > 0 && (
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setShowHits((p) => !p)}
            >
              {showHits ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
              Кандидаты ({result.hits.length})
            </button>
          )}

          <button
            type="button"
            className={`btn btn-sm ${isSelectedFollowup ? 'btn-primary' : ''}`}
            onClick={() => onSelectFollowup(result)}
          >
            <CornerDownRight size={13} />
            Уточнить
          </button>
        </div>
      </div>

      {showHits && result.hits.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Этап</th>
                <th>Ранг</th>
                <th>Фрагмент</th>
                <th>Оценка</th>
                <th>Выдержка</th>
              </tr>
            </thead>
            <tbody>
              {result.hits.slice(0, 15).map((hit, i) => (
                <tr key={`${hit.stage}-${hit.chunk.id}-${i}`}>
                  <td className="mono">{hit.stage}</td>
                  <td className="mono tabular">{hit.rank}</td>
                  <td className="mono">
                    #{hit.chunk.id} (ред. #{hit.chunk.revision_id})
                  </td>
                  <td className="mono tabular">
                    {hit.score !== null ? hit.score.toFixed(4) : '—'}
                  </td>
                  <td style={{ maxWidth: 420 }}>
                    {hit.chunk.content.slice(0, 140)}
                    {hit.chunk.content.length > 140 ? '…' : ''}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </article>
  );
}
