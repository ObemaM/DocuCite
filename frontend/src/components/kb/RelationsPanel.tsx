import { useEffect, useState, type FormEvent } from 'react';
import { Link2, Plus, Trash2 } from 'lucide-react';
import { api } from '../../api/endpoints';
import { getErrorMessage } from '../../api/http';
import type { Relation, RelationKind, Revision, Source } from '../../types/api';
import { RELATION_KIND_LABELS } from '../../utils/labels';
import { AlertBanner } from '../AlertBanner';

interface RelationsPanelProps {
  revision: Revision;
  allRevisions: Revision[];
  sources: Source[];
}

const KINDS: RelationKind[] = ['supplements', 'restricts', 'supersedes'];

export function RelationsPanel({ revision, allRevisions, sources }: RelationsPanelProps) {
  const [relations, setRelations] = useState<Relation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const candidates = allRevisions.filter((r) => r.id !== revision.id);
  const [toId, setToId] = useState<number | ''>(candidates[0]?.id ?? '');
  const [kind, setKind] = useState<RelationKind>('supplements');

  const sourceMap = new Map(sources.map((s) => [s.id, s.name]));
  const revLabel = (id: number) => {
    const r = allRevisions.find((x) => x.id === id);
    if (!r) return `Редакция #${id}`;
    const srcName = sourceMap.get(r.source_id) || `Источник #${r.source_id}`;
    return `${srcName} — ред. ${r.number} (#${r.id})`;
  };

  const loadRelations = async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.listRelations(revision.id);
      setRelations(list);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadRelations();
    setToId(candidates[0]?.id ?? '');
  }, [revision.id]);

  const isDraft = revision.status === 'draft';

  const handleAdd = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    const targetId = toId || candidates[0]?.id;
    if (!targetId) {
      setError('Выберите целевую редакцию из этой же коллекции.');
      return;
    }
    setBusy(true);
    try {
      await api.createRelation({
        from_id: revision.id,
        to_id: Number(targetId),
        kind,
      });
      await loadRelations();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleChangeKind = async (rel: Relation, nextKind: RelationKind) => {
    setError(null);
    setBusy(true);
    try {
      await api.updateRelation(rel.id, {
        from_id: rel.from_id,
        to_id: rel.to_id,
        kind: nextKind,
      });
      await loadRelations();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleDelete = async (relId: number) => {
    setError(null);
    setBusy(true);
    try {
      await api.deleteRelation(relId);
      await loadRelations();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="panel">
      <div className="panel-header">
        <div className="row">
          <Link2 size={15} />
          <div>
            <h3 className="panel-title">Связи редакции #{revision.id}</h3>
            <p className="panel-subtitle">
              {isDraft
                ? 'Исходящие связи черновика можно добавлять, изменять и удалять до публикации'
                : 'Связи опубликованной/архивной редакции доступны только для просмотра'}
            </p>
          </div>
        </div>
      </div>

      <div className="panel-body stack-md">
        {error && <AlertBanner variant="danger">{error}</AlertBanner>}

        {isDraft && (
          <form className="row" onSubmit={handleAdd}>
            <select
              className="select"
              style={{ width: 200 }}
              value={kind}
              onChange={(e) => setKind(e.target.value as RelationKind)}
              disabled={busy}
            >
              {KINDS.map((k) => (
                <option key={k} value={k}>
                  {RELATION_KIND_LABELS[k]} ({k})
                </option>
              ))}
            </select>

            <select
              className="select"
              style={{ flex: 1, minWidth: 220 }}
              value={toId}
              onChange={(e) => setToId(e.target.value ? Number(e.target.value) : '')}
              disabled={busy || candidates.length === 0}
            >
              {candidates.length === 0 && <option value="">Нет других редакций в коллекции</option>}
              {candidates.map((c) => (
                <option key={c.id} value={c.id}>
                  {revLabel(c.id)}
                </option>
              ))}
            </select>

            <button
              type="submit"
              className="btn btn-primary btn-sm"
              disabled={busy || candidates.length === 0}
            >
              <Plus size={14} />
              Добавить связь
            </button>
          </form>
        )}

        {loading ? (
          <div className="field-hint">Загрузка связей…</div>
        ) : relations.length === 0 ? (
          <div className="empty-state" style={{ padding: 18 }}>
            Связи с другими редакциями отсутствуют.
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Направление</th>
                  <th>Тип связи</th>
                  <th>Связанная редакция</th>
                  <th style={{ width: 90 }}>Действия</th>
                </tr>
              </thead>
              <tbody>
                {relations.map((rel) => {
                  const outgoing = rel.from_id === revision.id;
                  const canEdit = outgoing && isDraft;
                  return (
                    <tr key={rel.id}>
                      <td>
                        <span className="badge">{outgoing ? 'Исходящая' : 'Входящая'}</span>
                      </td>
                      <td>
                        {canEdit ? (
                          <select
                            className="select"
                            style={{ width: 'auto', padding: '4px 8px', fontSize: 12.5 }}
                            value={rel.kind}
                            onChange={(e) =>
                              void handleChangeKind(rel, e.target.value as RelationKind)
                            }
                            disabled={busy}
                          >
                            {KINDS.map((k) => (
                              <option key={k} value={k}>
                                {RELATION_KIND_LABELS[k]}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <span className={`badge ${rel.kind === 'restricts' ? 'badge-warning' : ''}`}>
                            {RELATION_KIND_LABELS[rel.kind]}
                          </span>
                        )}
                      </td>
                      <td>{revLabel(outgoing ? rel.to_id : rel.from_id)}</td>
                      <td>
                        {canEdit ? (
                          <button
                            type="button"
                            className="btn btn-sm btn-danger"
                            onClick={() => void handleDelete(rel.id)}
                            disabled={busy}
                          >
                            <Trash2 size={13} />
                          </button>
                        ) : (
                          <span style={{ color: 'var(--text-muted)', fontSize: 12 }}>—</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
