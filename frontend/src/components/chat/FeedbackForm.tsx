import { useState, type FormEvent } from 'react';
import { Check, ThumbsDown, ThumbsUp } from 'lucide-react';
import { api } from '../../api/endpoints';
import { getErrorMessage } from '../../api/http';
import type { FeedbackIssue } from '../../types/api';
import type { FeedbackPayload } from '../../types/rag';
import { ISSUE_LABELS } from '../../utils/labels';
import { AlertBanner } from '../AlertBanner';

interface FeedbackFormProps {
  queryId: number;
  initial?: FeedbackPayload | null;
  onSaved?: (saved: FeedbackPayload) => void;
}

const ISSUES: FeedbackIssue[] = ['incomplete', 'incorrect', 'outdated', 'citation', 'other'];

export function FeedbackForm({ queryId, initial = null, onSaved }: FeedbackFormProps) {
  const [open, setOpen] = useState(false);
  const [positive, setPositive] = useState<boolean | null>(initial ? initial.positive : null);
  const [reason, setReason] = useState<FeedbackIssue>(initial?.reason || 'incomplete');
  const [comment, setComment] = useState(initial?.comment || '');
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState<FeedbackPayload | null>(initial);
  const [error, setError] = useState<string | null>(null);

  const submitPayload = async (payload: FeedbackPayload) => {
    setSaving(true);
    setError(null);
    try {
      const res = await api.sendFeedback(queryId, payload);
      setSaved(res);
      setOpen(false);
      onSaved?.(res);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const handleQuickPositive = () => {
    setPositive(true);
    setOpen(false);
    void submitPayload({ positive: true });
  };

  const handleOpenNegative = () => {
    setPositive(false);
    setOpen(true);
    setError(null);
  };

  const handleNegativeSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!reason) {
      setError('Для отрицательной оценки укажите причину проблемы.');
      return;
    }
    const trimmed = comment.trim();
    const payload: FeedbackPayload = {
      positive: false,
      reason,
      ...(trimmed ? { comment: trimmed } : {}),
    };
    void submitPayload(payload);
  };

  return (
    <div className="stack-sm">
      <div className="row">
        <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>Оценка ответа:</span>
        <button
          type="button"
          className={`btn btn-sm ${positive === true ? 'btn-primary' : ''}`}
          onClick={handleQuickPositive}
          disabled={saving}
        >
          <ThumbsUp size={13} />
          Полезно
        </button>
        <button
          type="button"
          className={`btn btn-sm ${positive === false ? 'btn-danger' : ''}`}
          onClick={handleOpenNegative}
          disabled={saving}
        >
          <ThumbsDown size={13} />
          Есть проблема
        </button>
        {saved && !open && (
          <span className="badge badge-success">
            <Check size={12} />
            {saved.positive
              ? 'Оценка сохранена'
              : `Сохранено: ${saved.reason ? ISSUE_LABELS[saved.reason] : 'проблема'}`}
          </span>
        )}
      </div>

      {error && <AlertBanner variant="danger">{error}</AlertBanner>}

      {open && (
        <form
          onSubmit={handleNegativeSubmit}
          className="panel stack-sm"
          style={{ padding: 12, background: 'var(--bg-canvas)' }}
        >
          <div className="field">
            <label htmlFor={`fb-reason-${queryId}`} className="field-label">
              Причина проблемы (обязательно)
            </label>
            <select
              id={`fb-reason-${queryId}`}
              className="select"
              value={reason}
              onChange={(e) => setReason(e.target.value as FeedbackIssue)}
              disabled={saving}
            >
              {ISSUES.map((item) => (
                <option key={item} value={item}>
                  {ISSUE_LABELS[item]}
                </option>
              ))}
            </select>
          </div>

          <div className="field">
            <label htmlFor={`fb-comment-${queryId}`} className="field-label">
              Комментарий (необязательно)
            </label>
            <textarea
              id={`fb-comment-${queryId}`}
              className="textarea"
              style={{ minHeight: 58 }}
              maxLength={2000}
              placeholder="Уточните, каких сведений не хватило или какая цитата некорректна…"
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              disabled={saving}
            />
          </div>

          <div className="row" style={{ justifyContent: 'flex-end' }}>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setOpen(false)}
              disabled={saving}
            >
              Отмена
            </button>
            <button type="submit" className="btn btn-sm btn-primary" disabled={saving}>
              {saving ? 'Сохранение…' : 'Отправить оценку'}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
