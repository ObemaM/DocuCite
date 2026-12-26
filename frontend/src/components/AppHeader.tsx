import { FileSearch } from 'lucide-react';
import { BookOpen, LogOut, MessageSquare, RefreshCw, Settings } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { ROLE_LABELS } from '../utils/labels';

export type ActiveTab = 'chat' | 'kb' | 'admin';

interface AppHeaderProps {
  activeTab: ActiveTab;
  onSelectTab: (tab: ActiveTab) => void;
}

export function AppHeader({ activeTab, onSelectTab }: AppHeaderProps) {
  const { user, health, healthError, logout, refreshHealth } = useAuth();
  if (!user) return null;

  const canKb = user.role === 'editor' || user.role === 'admin';
  const canAdmin = user.role === 'admin';

  return (
    <header className="topbar">
      <div className="topbar-left">
        <div className="brand">
          <FileSearch size={24} strokeWidth={1.8} aria-hidden="true" />
          <span>DocuCite RAG</span>
        </div>

        <nav className="nav-tabs" aria-label="Разделы системы">
          <button
            type="button"
            className={`nav-tab ${activeTab === 'chat' ? 'active' : ''}`}
            onClick={() => onSelectTab('chat')}
          >
            <MessageSquare size={15} />
            Поиск и диалог
          </button>

          {canKb && (
            <button
              type="button"
              className={`nav-tab ${activeTab === 'kb' ? 'active' : ''}`}
              onClick={() => onSelectTab('kb')}
            >
              <BookOpen size={15} />
              База знаний
            </button>
          )}

          {canAdmin && (
            <button
              type="button"
              className={`nav-tab ${activeTab === 'admin' ? 'active' : ''}`}
              onClick={() => onSelectTab('admin')}
            >
              <Settings size={15} />
              Администрирование
            </button>
          )}
        </nav>
      </div>

      <div className="topbar-right">
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => void refreshHealth()}
          title="Проверить доступность БД и LM Studio"
        >
          <span
            className={`status-dot ${
              healthError ? 'fail' : health?.database ? 'ok' : 'unknown'
            }`}
          />
          <span>БД</span>
          <span
            className={`status-dot ${
              healthError ? 'fail' : health?.lm_studio ? 'ok' : 'fail'
            }`}
          />
          <span>LM Studio</span>
          <RefreshCw size={12} />
        </button>

        <div className="row" style={{ gap: 6 }}>
          <span style={{ fontSize: 13, color: 'var(--text-secondary)' }}>{user.email}</span>
          <span className="badge">{ROLE_LABELS[user.role]}</span>
        </div>

        <button type="button" className="btn btn-sm" onClick={() => void logout()}>
          <LogOut size={14} />
          Выйти
        </button>
      </div>
    </header>
  );
}
