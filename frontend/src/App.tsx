import { useEffect, useState } from 'react';
import { AppHeader, type ActiveTab } from './components/AppHeader';
import { AuthProvider, useAuth } from './context/AuthContext';
import { AdminPage } from './pages/AdminPage';
import { ChatPage } from './pages/ChatPage';
import { KnowledgeBasePage } from './pages/KnowledgeBasePage';
import { LoginPage } from './pages/LoginPage';

function Workspace() {
  const { user } = useAuth();
  const [activeTab, setActiveTab] = useState<ActiveTab>('chat');

  useEffect(() => {
    if (!user) {
      setActiveTab('chat');
      return;
    }
    if (activeTab === 'admin' && user.role !== 'admin') {
      setActiveTab('chat');
    } else if (activeTab === 'kb' && user.role === 'employee') {
      setActiveTab('chat');
    }
  }, [user, activeTab]);

  if (!user) {
    return <LoginPage />;
  }

  return (
    <div className="app-shell">
      <AppHeader activeTab={activeTab} onSelectTab={setActiveTab} />
      <main className="page-main">
        {activeTab === 'chat' && <ChatPage />}
        {activeTab === 'kb' && (user.role === 'editor' || user.role === 'admin') && (
          <KnowledgeBasePage />
        )}
        {activeTab === 'admin' && user.role === 'admin' && <AdminPage />}
      </main>
    </div>
  );
}

export function App() {
  return (
    <AuthProvider>
      <Workspace />
    </AuthProvider>
  );
}
