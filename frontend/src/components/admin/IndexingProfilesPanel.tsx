import { useEffect, useState, type FormEvent } from 'react';
import { Check, Cpu, RefreshCw, Save } from 'lucide-react';
import { api } from '../../api/endpoints';
import { getErrorMessage } from '../../api/http';
import type { Collection, ModelInfo, Profile, Strategy } from '../../types/api';
import { MODEL_KIND_LABELS, STRATEGY_META } from '../../utils/labels';
import { AlertBanner } from '../AlertBanner';
import { BuildsPanel } from '../kb/BuildsPanel';

const STRATEGIES: Strategy[] = [
  'fixed_size',
  'recursive_sentence',
  'heading_aware',
  'parent_child',
];

export function IndexingProfilesPanel() {
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [profiles, setProfiles] = useState<Profile[]>([]);
  const [collections, setCollections] = useState<Collection[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create profile form
  const [profName, setProfName] = useState('');
  const [strategy, setStrategy] = useState<Strategy>('fixed_size');
  const [windowSize, setWindowSize] = useState('256');
  const [overlap, setOverlap] = useState('32');
  const [parentSize, setParentSize] = useState('768');
  const [embeddingModelId, setEmbeddingModelId] = useState('');
  const [tokenizer, setTokenizer] = useState('text-embedding-qwen3-embedding-0.6b');
  const [creatingProfile, setCreatingProfile] = useState(false);

  // Collection settings form
  const [selectedColId, setSelectedColId] = useState<number | ''>('');
  const [colProfileId, setColProfileId] = useState('');
  const [colGeneratorId, setColGeneratorId] = useState('');
  const [savingSettings, setSavingSettings] = useState(false);

  const loadAll = async () => {
    setLoading(true);
    setError(null);
    try {
      const [mods, profs, cols] = await Promise.all([
        api.listModels(),
        api.listProfiles(),
        api.listCollections(),
      ]);
      setModels(mods);
      setProfiles(profs);
      setCollections(cols);

      const emb = mods.find((m) => m.kind === 'embedding' && m.available) || mods.find((m) => m.kind === 'embedding');
      if (emb && !embeddingModelId) {
        setEmbeddingModelId(String(emb.id));
        setTokenizer(emb.name);
      }

      if (cols.length > 0) {
        const target = cols.find((c) => c.id === selectedColId) || cols[0];
        setSelectedColId(target.id);
        setColProfileId(target.profile_id ? String(target.profile_id) : (profs[0] ? String(profs[0].id) : ''));
        const gen = mods.find((m) => m.kind === 'generation' && m.available) || mods.find((m) => m.kind === 'generation');
        setColGeneratorId(
          target.generator_id ? String(target.generator_id) : (gen ? String(gen.id) : '')
        );
      }
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadAll();
  }, []);

  const handleSelectCollection = (id: number) => {
    setSelectedColId(id);
    const col = collections.find((c) => c.id === id);
    if (!col) return;
    setColProfileId(col.profile_id ? String(col.profile_id) : '');
    setColGeneratorId(col.generator_id ? String(col.generator_id) : '');
  };

  const embeddingModels = models.filter((m) => m.kind === 'embedding');
  const generationModels = models.filter((m) => m.kind === 'generation');
  const selectedCol = collections.find((c) => c.id === selectedColId) || null;

  const handleCreateProfile = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);

    const trimmedName = profName.trim();
    const w = Number(windowSize);
    const o = Number(overlap);
    const p = Number(parentSize);
    const embId = Number(embeddingModelId);
    const tok = tokenizer.trim();

    if (!trimmedName) return setError('Введите название профиля индексации.');
    if (!Number.isInteger(w) || w < 1 || w > 8192) return setError('Размер окна должен быть от 1 до 8192 токенов.');
    if (!Number.isInteger(o) || o < 0) return setError('Перекрытие должно быть неотрицательным целым числом.');
    if (!Number.isInteger(p) || p < 1 || p > 8192) return setError('Размер родителя должен быть от 1 до 8192 токенов.');
    if (!(o < w && w <= p)) {
      return setError('Нарушено ограничение параметров: требуется overlap < window_size <= parent_size.');
    }
    if (!Number.isInteger(embId) || embId < 1) {
      return setError('Выберите модель эмбеддингов или укажите корректный числовой ID модели.');
    }
    if (!tok) return setError('Укажите идентификатор токенизатора.');

    setCreatingProfile(true);
    try {
      const created = await api.createProfile({
        name: trimmedName,
        strategy,
        window_size: w,
        overlap: o,
        parent_size: p,
        embedding_model_id: embId,
        tokenizer: tok,
      });
      setProfName('');
      setColProfileId(String(created.id));
      setNotice(`Профиль «${created.name}» (#${created.id}) сохранён.`);
      await loadAll();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setCreatingProfile(false);
    }
  };

  const handleSaveSettings = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedCol) return;
    setError(null);
    setNotice(null);

    const pid = Number(colProfileId);
    const gid = Number(colGeneratorId);
    if (!Number.isInteger(pid) || pid < 1) return setError('Выберите профиль индексации.');
    if (!Number.isInteger(gid) || gid < 1) return setError('Выберите модель генерации или введите её ID.');

    setSavingSettings(true);
    try {
      await api.updateCollectionSettings(selectedCol.id, { profile_id: pid, generator_id: gid });
      setNotice(
        `Настройки коллекции «${selectedCol.name}» обновлены. Генератор применён сразу, новый профиль вступит в силу после переиндексации.`
      );
      await loadAll();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSavingSettings(false);
    }
  };

  return (
    <div className="stack-lg">
      {error && <AlertBanner variant="danger">{error}</AlertBanner>}
      {notice && <AlertBanner variant="success">{notice}</AlertBanner>}

      {/* LM Studio Models */}
      <section className="panel">
        <div className="panel-header">
          <div className="row">
            <Cpu size={16} />
            <div>
              <h2 className="panel-title">Модели локального LM Studio</h2>
              <p className="panel-subtitle">
                Список моделей и проверка доступности на сервере (/api/v1/models)
              </p>
            </div>
          </div>
          <button type="button" className="btn btn-sm" onClick={() => void loadAll()} disabled={loading}>
            <RefreshCw size={13} />
            Проверить модели
          </button>
        </div>
        <div className="panel-body">
          {loading ? (
            <div className="field-hint">Опрос LM Studio…</div>
          ) : models.length === 0 ? (
            <div className="empty-state">Модели не обнаружены. Убедитесь, что LM Studio запущен.</div>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Идентификатор модели</th>
                    <th>Назначение</th>
                    <th>Размерность</th>
                    <th>Доступность</th>
                  </tr>
                </thead>
                <tbody>
                  {models.map((m) => (
                    <tr key={m.id}>
                      <td className="mono">#{m.id}</td>
                      <td className="mono">{m.name}</td>
                      <td>{MODEL_KIND_LABELS[m.kind]}</td>
                      <td className="mono tabular">{m.dimensions ?? '—'}</td>
                      <td>
                        <span className={`badge ${m.available ? 'badge-success' : 'badge-danger'}`}>
                          {m.available ? 'Доступна' : 'Недоступна'}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

      {/* Two columns: Create Profile + Assign to Collection */}
      <div className="grid-2">
        <section className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Создать профиль индексации</h2>
              <p className="panel-subtitle">Неизменяемый набор стратегии, окна и модели эмбеддингов</p>
            </div>
          </div>
          <form className="panel-body stack-md" onSubmit={handleCreateProfile}>
            <div className="field">
              <label htmlFor="prof-name" className="field-label">Название профиля</label>
              <input
                id="prof-name"
                type="text"
                className="input"
                maxLength={150}
                placeholder="Например: Штатный parent_child 256/32"
                value={profName}
                onChange={(e) => setProfName(e.target.value)}
                disabled={creatingProfile}
              />
            </div>

            <div className="field">
              <span className="field-label">Стратегия фрагментации (4 варианта)</span>
              <div className="strategy-grid">
                {STRATEGIES.map((st) => (
                  <button
                    key={st}
                    type="button"
                    className={`strategy-card ${strategy === st ? 'selected' : ''}`}
                    onClick={() => setStrategy(st)}
                  >
                    <div className="row-between">
                      <span className="mono" style={{ fontWeight: 600, fontSize: 13 }}>
                        {STRATEGY_META[st].label}
                      </span>
                      {strategy === st && <Check size={14} />}
                    </div>
                    <div className="field-hint" style={{ marginTop: 3 }}>
                      {STRATEGY_META[st].desc}
                    </div>
                  </button>
                ))}
              </div>
            </div>

            <div className="grid-3">
              <div className="field">
                <label htmlFor="prof-win" className="field-label">Окно (токенов)</label>
                <input
                  id="prof-win"
                  type="number"
                  min={1}
                  max={8192}
                  className="input tabular"
                  value={windowSize}
                  onChange={(e) => setWindowSize(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="prof-ov" className="field-label">Перекрытие</label>
                <input
                  id="prof-ov"
                  type="number"
                  min={0}
                  max={8191}
                  className="input tabular"
                  value={overlap}
                  onChange={(e) => setOverlap(e.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor="prof-par" className="field-label">Родитель</label>
                <input
                  id="prof-par"
                  type="number"
                  min={1}
                  max={8192}
                  className="input tabular"
                  value={parentSize}
                  onChange={(e) => setParentSize(e.target.value)}
                />
              </div>
            </div>

            <div className="grid-2">
              <div className="field">
                <label htmlFor="prof-emb-sel" className="field-label">Модель эмбеддингов (список)</label>
                <select
                  id="prof-emb-sel"
                  className="select"
                  value={embeddingModels.some((m) => String(m.id) === embeddingModelId) ? embeddingModelId : ''}
                  onChange={(e) => {
                    setEmbeddingModelId(e.target.value);
                    const found = embeddingModels.find((m) => String(m.id) === e.target.value);
                    if (found) setTokenizer(found.name);
                  }}
                >
                  <option value="">— выбрать или ввести ID вручную —</option>
                  {embeddingModels.map((m) => (
                    <option key={m.id} value={m.id}>
                      #{m.id} {m.name} {m.available ? '' : '(недоступна)'}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="prof-emb-id" className="field-label">ID модели эмбеддингов (ручной ввод)</label>
                <input
                  id="prof-emb-id"
                  type="number"
                  min={1}
                  className="input mono"
                  value={embeddingModelId}
                  onChange={(e) => setEmbeddingModelId(e.target.value)}
                />
              </div>
            </div>

            <div className="field">
              <label htmlFor="prof-tok" className="field-label">Токенизатор (ModelName)</label>
              <input
                id="prof-tok"
                type="text"
                className="input mono"
                maxLength={256}
                value={tokenizer}
                onChange={(e) => setTokenizer(e.target.value)}
              />
            </div>

            <button type="submit" className="btn btn-primary" disabled={creatingProfile}>
              <Save size={14} />
              {creatingProfile ? 'Сохранение…' : 'Сохранить профиль'}
            </button>
          </form>
        </section>

        {/* Assign Profile & Generator to Collection */}
        <section className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Настройки коллекции и модели</h2>
              <p className="panel-subtitle">Выбор профиля индексации и модели генерации LM Studio</p>
            </div>
          </div>
          <form className="panel-body stack-md" onSubmit={handleSaveSettings}>
            <div className="field">
              <label htmlFor="set-col" className="field-label">Коллекция</label>
              <select
                id="set-col"
                className="select"
                value={selectedColId}
                onChange={(e) => handleSelectCollection(Number(e.target.value))}
                disabled={collections.length === 0}
              >
                {collections.length === 0 && <option value="">Нет коллекций</option>}
                {collections.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} (#{c.id})
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="set-prof" className="field-label">Профиль индексации</label>
              <select
                id="set-prof"
                className="select"
                value={colProfileId}
                onChange={(e) => setColProfileId(e.target.value)}
              >
                <option value="">Выберите профиль…</option>
                {profiles.map((p) => (
                  <option key={p.id} value={p.id}>
                    #{p.id} {p.name} — {p.strategy} ({p.window_size}/{p.overlap}/{p.parent_size})
                  </option>
                ))}
              </select>
            </div>

            <div className="grid-2">
              <div className="field">
                <label htmlFor="set-gen-sel" className="field-label">Генератор (список LM Studio)</label>
                <select
                  id="set-gen-sel"
                  className="select"
                  value={generationModels.some((m) => String(m.id) === colGeneratorId) ? colGeneratorId : ''}
                  onChange={(e) => setColGeneratorId(e.target.value)}
                >
                  <option value="">— выбрать или ввести ID —</option>
                  {generationModels.map((m) => (
                    <option key={m.id} value={m.id}>
                      #{m.id} {m.name} {m.available ? '' : '(недоступна)'}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="set-gen-id" className="field-label">ID модели генерации (ручной ввод)</label>
                <input
                  id="set-gen-id"
                  type="number"
                  min={1}
                  className="input mono"
                  value={colGeneratorId}
                  onChange={(e) => setColGeneratorId(e.target.value)}
                />
              </div>
            </div>

            <button
              type="submit"
              className="btn btn-primary"
              disabled={savingSettings || !selectedCol}
            >
              <Save size={14} />
              {savingSettings ? 'Сохранение…' : 'Сохранить настройки коллекции'}
            </button>

            {profiles.length > 0 && (
              <div className="stack-sm" style={{ paddingTop: 8, borderTop: '1px solid var(--border-default)' }}>
                <div className="field-label">Сохранённые профили ({profiles.length})</div>
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>ID</th>
                        <th>Профиль</th>
                        <th>Стратегия</th>
                        <th>Окно / Пер. / Род.</th>
                      </tr>
                    </thead>
                    <tbody>
                      {profiles.map((p) => (
                        <tr key={p.id}>
                          <td className="mono">#{p.id}</td>
                          <td>{p.name}</td>
                          <td className="mono">{p.strategy}</td>
                          <td className="mono tabular">
                            {p.window_size} / {p.overlap} / {p.parent_size}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </form>
        </section>
      </div>

      {selectedCol && (
        <BuildsPanel
          collection={selectedCol}
          profiles={profiles}
          onBuildFinished={() => void loadAll()}
        />
      )}
    </div>
  );
}
