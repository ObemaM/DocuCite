import { useState } from 'react';
import { CatalogsPanel } from '../components/admin/CatalogsPanel';
import { IndexingProfilesPanel } from '../components/admin/IndexingProfilesPanel';
import { ReportsPanel } from '../components/admin/ReportsPanel';
import { UsersPanel } from '../components/admin/UsersPanel';

type AdminTab = 'indexing' | 'users' | 'reports';

export function AdminPage() {
  const [tab, setTab] = useState<AdminTab>('indexing');

  return (
    <div className="stack-lg">
      <div className="subtabs">
        <button
          type="button"
          className={`subtab ${tab === 'indexing' ? 'active' : ''}`}
          onClick={() => setTab('indexing')}
        >
          Профили индексации и модели LM Studio
        </button>
        <button
          type="button"
          className={`subtab ${tab === 'users' ? 'active' : ''}`}
          onClick={() => setTab('users')}
        >
          Пользователи, права и справочники
        </button>
        <button
          type="button"
          className={`subtab ${tab === 'reports' ? 'active' : ''}`}
          onClick={() => setTab('reports')}
        >
          Отчёты и экспорт (XLSX / CSV)
        </button>
      </div>

      {tab === 'indexing' && <IndexingProfilesPanel />}

      {tab === 'users' && (
        <div className="stack-lg">
          <UsersPanel />
          <CatalogsPanel />
        </div>
      )}

      {tab === 'reports' && <ReportsPanel />}
    </div>
  );
}
