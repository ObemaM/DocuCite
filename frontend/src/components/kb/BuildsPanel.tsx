import { useEffect, useState } from 'react';
import { Play, RefreshCw } from 'lucide-react';
import { api } from '../../api/endpoints';
import { getErrorMessage } from '../../api/http';
import type { Build, Collection, Profile } from '../../types/api';
import { formatDateTime } from '../../utils/unicode';
import { AlertBanner } from '../AlertBanner';
import { BuildStatusBadge } from '../StatusBadge';

interface BuildsPanelProps {
  collection: Collection;
  profiles: Profile[];
  onBuildFinished?: () => void;
}

export function BuildsPanel({ collection, profiles, onBuildFinished }: BuildsPanelProps) {
  const [builds, setBuilds] = useState<Build[]>([]);
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const profileMap = new Map(profiles.map((p) => [p.id, p]));
  const activeProfile = collection.profile_id ? profileMap.get(collection.profile_id) : null;

  const loadBuilds = async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const list = await api.listBuilds(collection.id);
      setBuilds(list);
      setError(null);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      if (!silent) setLoading(false);
    }
  };

  useEffect(() => {
    void loadBuilds();
  }, [collection.id]);

  const hasRunning = builds.some((b) => b.status === 'queued' || b.status === 'running');

  useEffect(() => {
    if (!hasRunning) return;
    const timer = window.setInterval(() => {
      void loadBuilds(true).then(() => onBuildFinished?.());
    }, 2500);
    return () => window.clearInterval(timer);
  }, [hasRunning, collection.id]);

  const handleStartReindex = async () => {
    setError(null);
    setNotice(null);
    setStarting(true);
    try {
      const created = await api.startReindex(collection.id);
      setNotice(`Задача построения индекса #${created.id} поставлена в очередь.`);
      await loadBuilds(true);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setStarting(false);
    }
  };

  return (
    <div className="panel">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Сборки индекса коллекции «{collection.name}»</h2>
          <p className="panel-subtitle">
            Профиль коллекции:{' '}
            {activeProfile
              ? `${activeProfile.name} (${activeProfile.strategy}, окно ${activeProfile.window_size}, перекрытие ${activeProfile.overlap})`
              : 'не назначен (задайте профиль в разделе «Администрирование»)'}
          </p>
        </div>
        <div className="row">
          <button type="button" className="btn btn-sm" onClick={() => void loadBuilds()}>
            <RefreshCw size={14} />
            Обновить
          </button>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            onClick={() => void handleStartReindex()}
            disabled={starting || !collection.profile_id}
            title={
              !collection.profile_id
                ? 'Сначала назначьте профиль индексации коллекции в Администрировании'
                : 'Запустить построение новой сборки индекса'
            }
          >
            <Play size={14} />
            {starting ? 'Запуск…' : 'Переиндексировать'}
          </button>
        </div>
      </div>

      <div className="panel-body stack-md">
        {error && <AlertBanner variant="danger">{error}</AlertBanner>}
        {notice && <AlertBanner variant="success">{notice}</AlertBanner>}

        {loading ? (
          <div className="field-hint">Загрузка истории сборок…</div>
        ) : builds.length === 0 ? (
          <div className="empty-state">
            Для этой коллекции ещё не выполнялась индексация. Опубликуйте редакции и нажмите
            «Переиндексировать».
          </div>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Сборка</th>
                  <th>Профиль</th>
                  <th>Статус</th>
                  <th>Прогресс</th>
                  <th>Запуск</th>
                  <th>Завершение</th>
                  <th>Ошибка</th>
                </tr>
              </thead>
              <tbody>
                {builds.map((b) => {
                  const prof = profileMap.get(b.profile_id);
                  return (
                    <tr key={b.id}>
                      <td className="mono">
                        #{b.id}
                        {collection.active_build_id === b.id && (
                          <span className="badge badge-success" style={{ marginLeft: 6 }}>
                            действует
                          </span>
                        )}
                      </td>
                      <td>
                        {prof ? `${prof.name} (${prof.strategy})` : `Профиль #${b.profile_id}`}
                      </td>
                      <td>
                        <BuildStatusBadge status={b.status} />
                      </td>
                      <td className="mono tabular">{b.progress}%</td>
                      <td className="mono tabular">{formatDateTime(b.started_at)}</td>
                      <td className="mono tabular">{formatDateTime(b.finished_at)}</td>
                      <td style={{ color: 'var(--status-danger-text)' }}>{b.error || '—'}</td>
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
