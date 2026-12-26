import { useEffect, useState } from 'react';
import { Download, X } from 'lucide-react';
import { api } from '../../api/endpoints';
import { getErrorMessage } from '../../api/http';
import type { DocumentText, Revision } from '../../types/api';
import { triggerBlobDownload } from '../../utils/files';
import { REVISION_STATE_LABELS } from '../../utils/labels';
import { formatDateShort, formatDateTime } from '../../utils/unicode';
import { AlertBanner } from '../AlertBanner';
import { RevisionStatusBadge } from '../StatusBadge';

interface RevisionTextModalProps {
  revision: Revision;
  onClose: () => void;
}

export function RevisionTextModal({ revision, onClose }: RevisionTextModalProps) {
  const [doc, setDoc] = useState<DocumentText | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);

  useEffect(() => {
    let active = true;
    setLoading(true);
    api
      .getDocumentText(revision.id)
      .then((res) => {
        if (active) setDoc(res);
      })
      .catch((err) => {
        if (active) setError(getErrorMessage(err));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [revision.id]);

  const handleDownload = async () => {
    setDownloading(true);
    try {
      const { blob, filename } = await api.downloadOriginal(revision.id, revision.filename);
      triggerBlobDownload(blob, filename);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside className="drawer" onClick={(e) => e.stopPropagation()} aria-label="Текст редакции">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">
              Редакция {revision.number} (#{revision.id})
            </h2>
            <p className="panel-subtitle">
              {revision.filename} · {formatDateShort(revision.valid_from)} —{' '}
              {formatDateShort(revision.valid_to)}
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
              {downloading ? 'Загрузка…' : 'Скачать оригинал'}
            </button>
            <button type="button" className="btn btn-icon" onClick={onClose} aria-label="Закрыть">
              <X size={16} />
            </button>
          </div>
        </div>

        <div className="drawer-body stack-md">
          {error && <AlertBanner variant="danger">{error}</AlertBanner>}

          <div className="row">
            <RevisionStatusBadge status={revision.status} />
            {doc && <span className="badge">Мест разметки: {doc.locations.length}</span>}
          </div>

          {loading ? (
            <div className="empty-state">Загрузка извлечённого текста…</div>
          ) : doc ? (
            <>
              <div className="doc-viewer">{doc.body}</div>
              {doc.history.length > 0 && (
                <div className="stack-sm">
                  <div className="field-label">История статусов</div>
                  <div className="table-wrap">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>Статус</th>
                          <th>Время</th>
                        </tr>
                      </thead>
                      <tbody>
                        {doc.history.map((h, i) => (
                          <tr key={`${h.status}-${h.effective_at}-${i}`}>
                            <td>{REVISION_STATE_LABELS[h.status]}</td>
                            <td className="mono tabular">{formatDateTime(h.effective_at)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          ) : null}
        </div>
      </aside>
    </div>
  );
}
