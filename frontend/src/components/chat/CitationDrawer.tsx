import { useEffect, useState } from 'react';
import { Download, FileText, X } from 'lucide-react';
import { api } from '../../api/endpoints';
import { getErrorMessage } from '../../api/http';
import type { DocumentText } from '../../types/api';
import type { Chunk, Citation } from '../../types/rag';
import { triggerBlobDownload } from '../../utils/files';
import { REVISION_STATE_LABELS } from '../../utils/labels';
import {
  formatDateShort,
  formatDateTime,
  formatLocations,
  splitByCodePointSpan,
} from '../../utils/unicode';
import { AlertBanner } from '../AlertBanner';
import { RevisionStatusBadge } from '../StatusBadge';

interface CitationDrawerProps {
  queryId: number;
  citation: Citation;
  index: number;
  onClose: () => void;
}

export function CitationDrawer({ queryId, citation, index, onClose }: CitationDrawerProps) {
  const [doc, setDoc] = useState<DocumentText | null>(null);
  const [chunk, setChunk] = useState<Chunk | null>(citation.chunk);
  const [viewMode, setViewMode] = useState<'document' | 'chunk'>('document');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    Promise.all([
      api.getDocumentText(citation.revision.id, queryId),
      api.getChunk(citation.chunk.id, queryId).catch(() => citation.chunk),
    ])
      .then(([docData, chunkData]) => {
        if (!active) return;
        setDoc(docData);
        setChunk(chunkData);
      })
      .catch((err) => {
        if (!active) return;
        setError(getErrorMessage(err));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [citation, queryId]);

  const handleDownload = async () => {
    setDownloading(true);
    try {
      const { blob, filename } = await api.downloadOriginal(
        citation.revision.id,
        citation.revision.filename,
        queryId
      );
      triggerBlobDownload(blob, filename);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setDownloading(false);
    }
  };

  const locText = formatLocations(citation.locations);

  const renderHighlighted = () => {
    if (viewMode === 'document' && doc) {
      const parts = splitByCodePointSpan(doc.body, citation.start_pos, citation.end_pos);
      return (
        <div className="doc-viewer">
          {parts.before}
          <mark className="quote-highlight">{parts.highlight || citation.quote}</mark>
          {parts.after}
        </div>
      );
    }
    const activeChunk = chunk || citation.chunk;
    const relStart = Math.max(0, citation.start_pos - activeChunk.start_pos);
    const relEnd = Math.max(relStart, citation.end_pos - activeChunk.start_pos);
    const parts = splitByCodePointSpan(activeChunk.content, relStart, relEnd);
    return (
      <div className="doc-viewer">
        {parts.before}
        <mark className="quote-highlight">{parts.highlight || citation.quote}</mark>
        {parts.after}
      </div>
    );
  };

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside className="drawer" onClick={(e) => e.stopPropagation()} aria-label="Просмотр цитаты">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">
              Цитата [{index + 1}] — ред. {citation.revision.number}
            </h2>
            <p className="panel-subtitle">
              {citation.revision.filename}
              {locText ? ` · ${locText}` : ''}
            </p>
          </div>
          <div className="row">
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => void handleDownload()}
              disabled={downloading}
            >
              <Download size={14} />
              {downloading ? 'Загрузка…' : 'Оригинал'}
            </button>
            <button type="button" className="btn btn-icon" onClick={onClose} aria-label="Закрыть">
              <X size={16} />
            </button>
          </div>
        </div>

        <div className="drawer-body stack-md">
          {error && <AlertBanner variant="danger">{error}</AlertBanner>}

          <div
            className="panel"
            style={{ padding: '10px 14px', background: 'var(--bg-canvas)' }}
          >
            <div className="row-between" style={{ marginBottom: 6 }}>
              <div className="row">
                <RevisionStatusBadge status={citation.revision.status} />
                <span className="badge mono">ID ред. #{citation.revision.id}</span>
                <span className="badge mono">
                  Смещение [{citation.start_pos}, {citation.end_pos})
                </span>
              </div>
              <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                {formatDateShort(citation.revision.valid_from)} —{' '}
                {formatDateShort(citation.revision.valid_to)}
              </span>
            </div>
            <div style={{ fontSize: 13 }}>
              <span style={{ color: 'var(--text-muted)' }}>Подтверждаемое утверждение: </span>
              <span>{citation.claim}</span>
            </div>
            {chunk?.heading && (
              <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginTop: 4 }}>
                Раздел: {chunk.heading}
              </div>
            )}
          </div>

          <div className="row-between">
            <div className="row">
              <button
                type="button"
                className={`btn btn-sm ${viewMode === 'document' ? 'btn-primary' : ''}`}
                onClick={() => setViewMode('document')}
                disabled={!doc}
              >
                <FileText size={13} />
                Текст редакции
              </button>
              <button
                type="button"
                className={`btn btn-sm ${viewMode === 'chunk' ? 'btn-primary' : ''}`}
                onClick={() => setViewMode('chunk')}
              >
                Фрагмент #{citation.chunk.id}
              </button>
            </div>
            {locText && <span className="badge">{locText}</span>}
          </div>

          {loading ? (
            <div className="empty-state">Загрузка текста редакции…</div>
          ) : (
            renderHighlighted()
          )}

          {doc && doc.history.length > 0 && (
            <div className="stack-sm">
              <div className="field-label">История статусов редакции</div>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Статус</th>
                      <th>Время события</th>
                    </tr>
                  </thead>
                  <tbody>
                    {doc.history.map((item, i) => (
                      <tr key={`${item.status}-${item.effective_at}-${i}`}>
                        <td>{REVISION_STATE_LABELS[item.status]}</td>
                        <td className="mono tabular">{formatDateTime(item.effective_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}
