import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Archive, Ban, CheckCircle2, Eye, Pencil, Plus, Trash2 } from 'lucide-react';
import { api } from '../api/endpoints';
import { getErrorMessage } from '../api/http';
import { AlertBanner } from '../components/AlertBanner';
import { BatchImportPanel } from '../components/kb/BatchImportPanel';
import { BuildsPanel } from '../components/kb/BuildsPanel';
import { CollectionBar } from '../components/kb/CollectionBar';
import { RelationsPanel } from '../components/kb/RelationsPanel';
import { RevisionModal } from '../components/kb/RevisionModal';
import { RevisionTextModal } from '../components/kb/RevisionTextModal';
import { RevisionStatusBadge } from '../components/StatusBadge';
import type { Collection, Named, Profile, Revision, RevisionState, Source } from '../types/api';
import { formatDateShort, nowRfc3339 } from '../utils/unicode';

type KbTab = 'registry' | 'import' | 'builds';

export function KnowledgeBasePage() {
  const [subTab, setSubTab] = useState<KbTab>('registry');
  const [collections, setCollections] = useState<Collection[]>([]);
  const [departments, setDepartments] = useState<Named[]>([]);
  const [versions, setVersions] = useState<Named[]>([]);
  const [profiles, setProfiles] = useState<Profile[]>([]);

  const [selectedColId, setSelectedColId] = useState<number | null>(null);
  const [sources, setSources] = useState<Source[]>([]);
  const [selectedSourceId, setSelectedSourceId] = useState<number | null>(null);
  const [revisionsBySource, setRevisionsBySource] = useState<Record<number, Revision[]>>({});
  const [selectedRevisionId, setSelectedRevisionId] = useState<number | null>(null);

  const [newSourceName, setNewSourceName] = useState('');
  const [renamingSource, setRenamingSource] = useState<Source | null>(null);
  const [renameSourceVal, setRenameSourceVal] = useState('');

  const [revModal, setRevModal] = useState<{ open: boolean; editing: Revision | null }>({
    open: false,
    editing: null,
  });
  const [viewingTextRev, setViewingTextRev] = useState<Revision | null>(null);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadBase = useCallback(async (preferColId?: number) => {
    try {
      const [cols, deps, vers, profs] = await Promise.all([
        api.listCollections(),
        api.listDepartments(),
        api.listVersions(),
        api.listProfiles().catch(() => [] as Profile[]),
      ]);
      setCollections(cols);
      setDepartments(deps);
      setVersions(vers);
      setProfiles(profs);
      setSelectedColId((prev) => {
        if (preferColId && cols.some((c) => c.id === preferColId)) return preferColId;
        if (prev && cols.some((c) => c.id === prev)) return prev;
        return cols[0]?.id ?? null;
      });
    } catch (err) {
      setError(getErrorMessage(err));
    }
  }, []);

  useEffect(() => {
    void loadBase();
  }, [loadBase]);

  const loadCollectionContent = useCallback(async (colId: number) => {
    setError(null);
    try {
      const srcList = await api.listSources(colId);
      setSources(srcList);
      setSelectedSourceId((prev) =>
        prev && srcList.some((s) => s.id === prev) ? prev : (srcList[0]?.id ?? null)
      );

      const revEntries = await Promise.all(
        srcList.map(async (s) => [s.id, await api.listRevisions(s.id)] as const)
      );
      const map: Record<number, Revision[]> = {};
      for (const [sid, revs] of revEntries) map[sid] = revs;
      setRevisionsBySource(map);
    } catch (err) {
      setError(getErrorMessage(err));
    }
  }, []);

  useEffect(() => {
    if (selectedColId) {
      void loadCollectionContent(selectedColId);
    } else {
      setSources([]);
      setRevisionsBySource({});
      setSelectedSourceId(null);
      setSelectedRevisionId(null);
    }
  }, [selectedColId, loadCollectionContent]);

  const selectedCol = collections.find((c) => c.id === selectedColId) || null;
  const selectedSource = sources.find((s) => s.id === selectedSourceId) || null;
  const allCollectionRevisions = Object.values(revisionsBySource).flat();
  const currentRevisions = selectedSourceId ? revisionsBySource[selectedSourceId] || [] : [];
  const selectedRevision =
    allCollectionRevisions.find((r) => r.id === selectedRevisionId) || null;

  const depMap = new Map(departments.map((d) => [d.id, d.name]));
  const verMap = new Map(versions.map((v) => [v.id, v.name]));

  const handleCreateSource = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedColId) return;
    const trimmed = newSourceName.trim();
    if (!trimmed) {
      setError('Введите название текстового источника.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const created = await api.createSource({ collection_id: selectedColId, name: trimmed });
      setNewSourceName('');
      await loadCollectionContent(selectedColId);
      setSelectedSourceId(created.id);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleRenameSource = async (e: FormEvent) => {
    e.preventDefault();
    if (!renamingSource || !selectedColId) return;
    const trimmed = renameSourceVal.trim();
    if (!trimmed) return;
    setBusy(true);
    setError(null);
    try {
      await api.updateSource(renamingSource.id, {
        collection_id: renamingSource.collection_id,
        name: trimmed,
      });
      setRenamingSource(null);
      await loadCollectionContent(selectedColId);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteSource = async (src: Source) => {
    if (!selectedColId) return;
    if (!window.confirm(`Удалить источник «${src.name}»? (Допустимо только без редакций.)`)) return;
    setBusy(true);
    setError(null);
    try {
      await api.deleteSource(src.id);
      await loadCollectionContent(selectedColId);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleTransition = async (rev: Revision, nextStatus: RevisionState) => {
    if (!selectedColId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api.transitionRevision(rev.id, { status: nextStatus, effective_at: nowRfc3339() });
      setNotice(`Статус редакции № ${rev.number} (#${rev.id}) обновлён.`);
      await loadCollectionContent(selectedColId);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteRevision = async (rev: Revision) => {
    if (!selectedColId) return;
    if (!window.confirm(`Удалить черновик редакции № ${rev.number} (#${rev.id})?`)) return;
    setBusy(true);
    setError(null);
    try {
      await api.deleteRevision(rev.id);
      if (selectedRevisionId === rev.id) setSelectedRevisionId(null);
      await loadCollectionContent(selectedColId);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack-lg">
      <CollectionBar
        collections={collections}
        selectedId={selectedColId}
        onSelect={setSelectedColId}
        onReload={loadBase}
      />

      {selectedCol && (
        <>
          <div className="subtabs">
            <button
              type="button"
              className={`subtab ${subTab === 'registry' ? 'active' : ''}`}
              onClick={() => setSubTab('registry')}
            >
              Источники, редакции и связи
            </button>
            <button
              type="button"
              className={`subtab ${subTab === 'import' ? 'active' : ''}`}
              onClick={() => setSubTab('import')}
            >
              Пакетный импорт (PDF, DOCX, MD, TXT)
            </button>
            <button
              type="button"
              className={`subtab ${subTab === 'builds' ? 'active' : ''}`}
              onClick={() => setSubTab('builds')}
            >
              Индексация и сборки
            </button>
          </div>

          {error && <AlertBanner variant="danger">{error}</AlertBanner>}
          {notice && <AlertBanner variant="success">{notice}</AlertBanner>}

          {subTab === 'registry' && (
            <div className="stack-lg">
              <div style={{ display: 'grid', gridTemplateColumns: '320px minmax(0, 1fr)', gap: 16, alignItems: 'start' }}>
                {/* Sources column */}
                <section className="panel stack-sm" style={{ padding: 14, alignSelf: 'start' }}>
                  <h2 className="panel-title">Текстовые источники</h2>
                  <form className="row" onSubmit={handleCreateSource}>
                    <input
                      type="text"
                      className="input"
                      style={{ flex: 1 }}
                      maxLength={150}
                      placeholder="Новый источник (напр. И-1)"
                      value={newSourceName}
                      onChange={(e) => setNewSourceName(e.target.value)}
                      disabled={busy}
                    />
                    <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
                      <Plus size={14} />
                    </button>
                  </form>

                  {renamingSource && (
                    <form className="row" onSubmit={handleRenameSource}>
                      <input
                        type="text"
                        className="input"
                        style={{ flex: 1 }}
                        maxLength={150}
                        value={renameSourceVal}
                        onChange={(e) => setRenameSourceVal(e.target.value)}
                        disabled={busy}
                      />
                      <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
                        Ок
                      </button>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => setRenamingSource(null)}
                      >
                        ×
                      </button>
                    </form>
                  )}

                  {sources.length === 0 ? (
                    <div className="empty-state" style={{ padding: 16 }}>
                      Источники ещё не добавлены.
                    </div>
                  ) : (
                    <div className="stack-sm">
                      {sources.map((src) => {
                        const count = (revisionsBySource[src.id] || []).length;
                        const active = src.id === selectedSourceId;
                        return (
                          <div
                            key={src.id}
                            className="row-between"
                            style={{
                              padding: '8px 10px',
                              borderRadius: 'var(--radius-md)',
                              border: `1px solid ${active ? 'var(--accent-bg)' : 'var(--border-default)'}`,
                              background: active ? 'var(--bg-subtle)' : 'var(--bg-surface)',
                              cursor: 'pointer',
                            }}
                            onClick={() => setSelectedSourceId(src.id)}
                          >
                            <div style={{ minWidth: 0 }}>
                              <div style={{ fontWeight: 500 }}>{src.name}</div>
                              <div className="field-hint">Редакций: {count}</div>
                            </div>
                            <div className="row" style={{ gap: 4 }} onClick={(e) => e.stopPropagation()}>
                              <button
                                type="button"
                                className="btn btn-sm btn-icon"
                                title="Переименовать"
                                onClick={() => {
                                  setRenamingSource(src);
                                  setRenameSourceVal(src.name);
                                }}
                              >
                                <Pencil size={12} />
                              </button>
                              <button
                                type="button"
                                className="btn btn-sm btn-icon btn-danger"
                                title="Удалить источник"
                                onClick={() => void handleDeleteSource(src)}
                              >
                                <Trash2 size={12} />
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </section>

                {/* Revisions & Relations column */}
                <div className="stack-md">
                <section className="panel">
                  <div className="panel-header">
                    <div>
                      <h2 className="panel-title">
                        {selectedSource ? `Редакции: ${selectedSource.name}` : 'Редакции документа'}
                      </h2>
                      <p className="panel-subtitle">
                        Выберите строку редакции, чтобы просмотреть или настроить её связи
                      </p>
                    </div>
                    {selectedSource && (
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        onClick={() => setRevModal({ open: true, editing: null })}
                      >
                        <Plus size={14} />
                        Добавить редакцию
                      </button>
                    )}
                  </div>

                  <div className="panel-body">
                    {!selectedSource ? (
                      <div className="empty-state">Выберите или создайте текстовый источник слева.</div>
                    ) : currentRevisions.length === 0 ? (
                      <div className="empty-state">
                        У источника «{selectedSource.name}» пока нет редакций.
                      </div>
                    ) : (
                      <div className="table-wrap">
                        <table className="table">
                          <thead>
                            <tr>
                              <th>Ред. №</th>
                              <th>Статус</th>
                              <th>Период действия</th>
                              <th>Область действия</th>
                              <th>Файл</th>
                              <th>Действия</th>
                            </tr>
                          </thead>
                          <tbody>
                            {currentRevisions.map((rev) => (
                              <tr
                                key={rev.id}
                                className={selectedRevisionId === rev.id ? 'row-selected' : ''}
                                onClick={() => setSelectedRevisionId(rev.id)}
                                style={{ cursor: 'pointer' }}
                              >
                                <td className="mono">
                                  <strong>{rev.number}</strong> (#{rev.id})
                                </td>
                                <td>
                                  <RevisionStatusBadge status={rev.status} />
                                </td>
                                <td className="tabular" style={{ whiteSpace: 'nowrap' }}>
                                  {formatDateShort(rev.valid_from)} — {formatDateShort(rev.valid_to)}
                                </td>
                                <td>
                                  {rev.scopes.length === 0 ? (
                                    <span className="field-hint">не задана</span>
                                  ) : (
                                    <div className="row" style={{ gap: 4 }}>
                                      {rev.scopes.map((s) => (
                                        <span
                                          key={`${s.department_id}-${s.version_id}`}
                                          className="badge"
                                        >
                                          {depMap.get(s.department_id) || `#${s.department_id}`} /{' '}
                                          {verMap.get(s.version_id) || `#${s.version_id}`}
                                        </span>
                                      ))}
                                    </div>
                                  )}
                                </td>
                                <td style={{ fontSize: 12.5 }}>{rev.filename}</td>
                                <td onClick={(e) => e.stopPropagation()}>
                                  <div className="row" style={{ gap: 4 }}>
                                    <button
                                      type="button"
                                      className="btn btn-sm btn-icon"
                                      title="Просмотр текста и оригинала"
                                      onClick={() => setViewingTextRev(rev)}
                                    >
                                      <Eye size={13} />
                                    </button>
                                    {rev.status === 'draft' && (
                                      <>
                                        <button
                                          type="button"
                                          className="btn btn-sm btn-icon"
                                          title="Изменить область и даты"
                                          onClick={() => setRevModal({ open: true, editing: rev })}
                                        >
                                          <Pencil size={13} />
                                        </button>
                                        <button
                                          type="button"
                                          className="btn btn-sm"
                                          title="Опубликовать редакцию"
                                          disabled={busy}
                                          onClick={() => void handleTransition(rev, 'published')}
                                        >
                                          <CheckCircle2 size={13} />
                                          Опубликовать
                                        </button>
                                        <button
                                          type="button"
                                          className="btn btn-sm btn-icon btn-danger"
                                          title="Удалить черновик"
                                          disabled={busy}
                                          onClick={() => void handleDeleteRevision(rev)}
                                        >
                                          <Trash2 size={13} />
                                        </button>
                                      </>
                                    )}
                                    {rev.status === 'published' && (
                                      <>
                                        <button
                                          type="button"
                                          className="btn btn-sm"
                                          title="Перевести в архив"
                                          disabled={busy}
                                          onClick={() => void handleTransition(rev, 'archived')}
                                        >
                                          <Archive size={13} />
                                          Архив
                                        </button>
                                        <button
                                          type="button"
                                          className="btn btn-sm btn-danger"
                                          title="Отменить редакцию"
                                          disabled={busy}
                                          onClick={() => void handleTransition(rev, 'cancelled')}
                                        >
                                          <Ban size={13} />
                                          Отменить
                                        </button>
                                      </>
                                    )}
                                    {rev.status === 'archived' && (
                                      <button
                                        type="button"
                                        className="btn btn-sm btn-danger"
                                        title="Отменить архивную редакцию"
                                        disabled={busy}
                                        onClick={() => void handleTransition(rev, 'cancelled')}
                                      >
                                        <Ban size={13} />
                                        Отменить
                                      </button>
                                    )}
                                  </div>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                </section>

                {selectedRevision && (
                  <RelationsPanel
                    revision={selectedRevision}
                    allRevisions={allCollectionRevisions}
                    sources={sources}
                  />
                )}
                </div>
              </div>
            </div>
          )}

          {subTab === 'import' && (
            <BatchImportPanel
              sources={sources}
              departments={departments}
              versions={versions}
              onImported={() => void loadCollectionContent(selectedCol.id)}
            />
          )}

          {subTab === 'builds' && (
            <BuildsPanel
              collection={selectedCol}
              profiles={profiles}
              onBuildFinished={() => void loadBase(selectedCol.id)}
            />
          )}
        </>
      )}

      {revModal.open && selectedSource && selectedColId && (
        <RevisionModal
          source={selectedSource}
          departments={departments}
          versions={versions}
          editingRevision={revModal.editing}
          onClose={() => setRevModal({ open: false, editing: null })}
          onSaved={(saved) => {
            setRevModal({ open: false, editing: null });
            setSelectedRevisionId(saved.id);
            void loadCollectionContent(selectedColId);
          }}
        />
      )}

      {viewingTextRev && (
        <RevisionTextModal revision={viewingTextRev} onClose={() => setViewingTextRev(null)} />
      )}
    </div>
  );
}
