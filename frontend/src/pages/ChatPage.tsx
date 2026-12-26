import { useEffect, useState, type FormEvent } from 'react';
import { Loader2, Plus, Send, ShieldCheck, X } from 'lucide-react';
import { api } from '../api/endpoints';
import { getErrorMessage } from '../api/http';
import { AlertBanner } from '../components/AlertBanner';
import { CitationDrawer } from '../components/chat/CitationDrawer';
import { ResultCard } from '../components/chat/ResultCard';
import { useAuth } from '../context/AuthContext';
import type { Collection, Named, SearchMode } from '../types/api';
import type { AskPayload, Citation, FeedbackPayload, QueryResult, SearchContext } from '../types/rag';
import { MODE_LABELS } from '../utils/labels';
import { todayIsoDate } from '../utils/unicode';

const MODES: SearchMode[] = ['hybrid', 'bm25', 'dense', 'hybrid_rerank'];

export function ChatPage() {
  const { user } = useAuth();
  const [collections, setCollections] = useState<Collection[]>([]);
  const [departments, setDepartments] = useState<Named[]>([]);
  const [versions, setVersions] = useState<Named[]>([]);
  const [loadingRefs, setLoadingRefs] = useState(true);
  const [refsError, setRefsError] = useState<string | null>(null);

  const [collectionId, setCollectionId] = useState<number | ''>('');
  const [departmentId, setDepartmentId] = useState<number | ''>('');
  const [versionId, setVersionId] = useState<number | ''>('');
  const [asOf, setAsOf] = useState<string>(todayIsoDate());
  const [mode, setMode] = useState<SearchMode>('hybrid');

  const [question, setQuestion] = useState('');
  const [sending, setSending] = useState(false);
  const [askError, setAskError] = useState<string | null>(null);

  const [history, setHistory] = useState<QueryResult[]>([]);
  const [followupParent, setFollowupParent] = useState<QueryResult | null>(null);
  const [feedbackMap, setFeedbackMap] = useState<Record<number, FeedbackPayload>>({});
  const [activeCitation, setActiveCitation] = useState<{
    queryId: number;
    citation: Citation;
    index: number;
  } | null>(null);

  useEffect(() => {
    let active = true;
    setLoadingRefs(true);
    setRefsError(null);
    Promise.all([api.listCollections(), api.listDepartments(), api.listVersions()])
      .then(([cols, deps, vers]) => {
        if (!active) return;
        setCollections(cols);
        setDepartments(deps);
        setVersions(vers);
        if (cols.length > 0) setCollectionId((prev) => (prev === '' ? cols[0].id : prev));
        if (deps.length > 0) {
          const own = deps.find((d) => d.id === user?.department_id) || deps[0];
          setDepartmentId((prev) => (prev === '' ? own.id : prev));
        }
        if (vers.length > 0) setVersionId((prev) => (prev === '' ? vers[0].id : prev));
      })
      .catch((err) => {
        if (!active) return;
        setRefsError(getErrorMessage(err));
      })
      .finally(() => {
        if (active) setLoadingRefs(false);
      });
    return () => {
      active = false;
    };
  }, [user?.department_id]);

  const contextChangedFromParent = (parent: QueryResult, ctx: SearchContext): boolean =>
    parent.context.collection_id !== ctx.collection_id ||
    parent.context.department_id !== ctx.department_id ||
    parent.context.version_id !== ctx.version_id ||
    parent.context.as_of !== ctx.as_of;

  const handleAsk = async (e: FormEvent) => {
    e.preventDefault();
    setAskError(null);

    const trimmed = question.trim();
    if (!trimmed) {
      setAskError('Введите текст вопроса.');
      return;
    }
    if (trimmed.length > 2000) {
      setAskError('Длина вопроса не должна превышать 2000 символов.');
      return;
    }
    if (!collectionId || !departmentId || !versionId || !asOf) {
      setAskError('Выберите коллекцию, подразделение, версию ПО и дату актуальности.');
      return;
    }

    const currentContext: SearchContext = {
      collection_id: Number(collectionId),
      department_id: Number(departmentId),
      version_id: Number(versionId),
      as_of: asOf,
    };

    let payload: AskPayload;
    if (followupParent) {
      const changedCtx = contextChangedFromParent(followupParent, currentContext);
      const changedMode = followupParent.mode !== mode;
      payload = {
        question: trimmed,
        previous_id: followupParent.id,
        ...(changedCtx ? { context: currentContext } : {}),
        ...(changedMode ? { mode } : {}),
      };
    } else {
      payload = {
        question: trimmed,
        context: currentContext,
        mode,
      };
    }

    setSending(true);
    try {
      const result = await api.ask(payload);
      setHistory((prev) => [...prev, result]);
      setFollowupParent(result);
      setQuestion('');
    } catch (err) {
      setAskError(getErrorMessage(err));
    } finally {
      setSending(false);
    }
  };

  const handleResetDialog = () => {
    setHistory([]);
    setFollowupParent(null);
    setAskError(null);
  };

  return (
    <div className="stack-lg">
      {/* Context Filter Bar */}
      <section className="panel">
        <div className="panel-header">
          <div>
            <h1 className="panel-title">Поиск и диалог по базе знаний</h1>
            <p className="panel-subtitle">
              Контекстные фильтры ограничивают допустимые редакции до ранжирования кандидатов
            </p>
          </div>
          <div className="row">
            <span className="badge" title="Режим проверки опор на стороне сервера">
              <ShieldCheck size={13} />
              Строгий режим (проверяемые цитаты)
            </span>
            {history.length > 0 && (
              <button type="button" className="btn btn-sm" onClick={handleResetDialog}>
                <Plus size={14} />
                Новый диалог
              </button>
            )}
          </div>
        </div>

        <div className="panel-body stack-md">
          {refsError && <AlertBanner variant="danger">{refsError}</AlertBanner>}

          {!loadingRefs && collections.length === 0 && (
            <AlertBanner variant="warning">
              Для вашей учётной записи не назначено ни одной коллекции. Обратитесь к администратору
              или создайте коллекцию в разделе «База знаний».
            </AlertBanner>
          )}

          <div className="grid-4">
            <div className="field">
              <label htmlFor="ctx-collection" className="field-label">
                Коллекция
              </label>
              <select
                id="ctx-collection"
                className="select"
                value={collectionId}
                onChange={(e) => setCollectionId(e.target.value ? Number(e.target.value) : '')}
                disabled={loadingRefs || collections.length === 0}
              >
                {collections.length === 0 && <option value="">Нет доступных коллекций</option>}
                {collections.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="ctx-department" className="field-label">
                Подразделение
              </label>
              <select
                id="ctx-department"
                className="select"
                value={departmentId}
                onChange={(e) => setDepartmentId(e.target.value ? Number(e.target.value) : '')}
                disabled={loadingRefs || departments.length === 0}
              >
                {departments.length === 0 && <option value="">Нет подразделений</option>}
                {departments.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="ctx-version" className="field-label">
                Версия ПО
              </label>
              <select
                id="ctx-version"
                className="select"
                value={versionId}
                onChange={(e) => setVersionId(e.target.value ? Number(e.target.value) : '')}
                disabled={loadingRefs || versions.length === 0}
              >
                {versions.length === 0 && <option value="">Нет версий ПО</option>}
                {versions.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="ctx-asof" className="field-label">
                Дата актуальности
              </label>
              <input
                id="ctx-asof"
                type="date"
                className="input tabular"
                value={asOf}
                onChange={(e) => setAsOf(e.target.value)}
              />
            </div>
          </div>

          <div className="row-between">
            <div className="row">
              <label htmlFor="ctx-mode" className="field-label">
                Режим поиска:
              </label>
              <select
                id="ctx-mode"
                className="select"
                style={{ width: 'auto', minWidth: 230 }}
                value={mode}
                onChange={(e) => setMode(e.target.value as SearchMode)}
              >
                {MODES.map((m) => (
                  <option key={m} value={m}>
                    {MODE_LABELS[m]}
                  </option>
                ))}
              </select>
            </div>
            <span className="field-hint">
              Смена любого параметра контекста при уточнении запускает новый отбор без старых опор.
            </span>
          </div>
        </div>
      </section>

      {/* Dialog Feed */}
      <section className="stack-md">
        {history.length === 0 && !sending && (
          <div className="empty-state">
            Задайте вопрос по регламентам и инструкциям выбранной коллекции. Система выполнит
            предварительный отбор по контексту, подтянет связанные поправки и ограничения и
            сформирует ответ с проверяемыми цитатами.
          </div>
        )}

        {history.map((item) => (
          <ResultCard
            key={item.id}
            result={item}
            collections={collections}
            departments={departments}
            versions={versions}
            isSelectedFollowup={followupParent?.id === item.id}
            savedFeedback={feedbackMap[item.id] || null}
            onFeedbackSaved={(qid, fb) =>
              setFeedbackMap((prev) => ({
                ...prev,
                [qid]: fb,
              }))
            }
            onSelectFollowup={(res) => {
              setFollowupParent(res);
              setCollectionId(res.context.collection_id);
              setDepartmentId(res.context.department_id);
              setVersionId(res.context.version_id);
              setAsOf(res.context.as_of);
              setMode(res.mode);
            }}
            onOpenCitation={(queryId, citation, index) =>
              setActiveCitation({ queryId, citation, index })
            }
          />
        ))}

        {sending && (
          <div className="panel" style={{ padding: '18px 20px' }}>
            <div className="row" style={{ gap: 10 }}>
              <Loader2 size={18} className="spin" />
              <div>
                <div style={{ fontWeight: 500 }}>Выполняется поиск и генерация ответа…</div>
                <div className="panel-subtitle">
                  Отбор действующих редакций, обход связей, обращение к локальной LLM и сверка цитат
                </div>
              </div>
            </div>
          </div>
        )}
      </section>

      {/* Question Composer */}
      <section className="panel" style={{ position: 'sticky', bottom: 12 }}>
        <form className="panel-body stack-sm" onSubmit={handleAsk}>
          {followupParent && (
            <div className="row-between" style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>
              <span>
                Уточняющий вопрос к обращению{' '}
                <strong className="mono">#{followupParent.id}</strong> («
                {followupParent.question.slice(0, 70)}
                {followupParent.question.length > 70 ? '…' : ''}»)
              </span>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setFollowupParent(null)}
              >
                <X size={13} />
                Сбросить связь
              </button>
            </div>
          )}

          {askError && <AlertBanner variant="danger">{askError}</AlertBanner>}

          <div className="row" style={{ alignItems: 'stretch' }}>
            <input
              type="text"
              className="input"
              style={{ flex: 1 }}
              maxLength={2000}
              placeholder={
                followupParent
                  ? 'Уточните вопрос в выбранном контексте…'
                  : 'Например: Как повторно отправить заявку?'
              }
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              disabled={sending || collections.length === 0}
            />
            <button
              type="submit"
              className="btn btn-primary"
              disabled={sending || collections.length === 0}
            >
              <Send size={14} />
              {sending ? 'Обработка…' : 'Отправить'}
            </button>
          </div>
        </form>
      </section>

      {activeCitation && (
        <CitationDrawer
          queryId={activeCitation.queryId}
          citation={activeCitation.citation}
          index={activeCitation.index}
          onClose={() => setActiveCitation(null)}
        />
      )}
    </div>
  );
}
