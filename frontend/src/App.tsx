import { useCallback, useEffect, useState } from 'react';
import { api } from './api';
import { AppHeader, type NavTab } from './components/AppHeader';
import { ManualIngestModal } from './components/ManualIngestModal';
import { SourceStatusBar } from './components/SourceStatusBar';
import { DashboardPage } from './pages/DashboardPage';
import { HelpPage } from './pages/HelpPage';
import { SettingsPage } from './pages/SettingsPage';
import { SourcesPage } from './pages/SourcesPage';
import type { CardStats, SourceCategory, SourceChannel } from './types';

export function App() {
  const [navTab, setNavTab] = useState<NavTab>('dashboard');
  const [categories, setCategories] = useState<SourceCategory[]>([]);
  const [sources, setSources] = useState<SourceChannel[]>([]);
  const [groupPending, setGroupPending] = useState(0);
  const [stats, setStats] = useState<CardStats | null>(null);
  const [syncingAll, setSyncingAll] = useState(false);

  const [manualModalOpen, setManualModalOpen] = useState(false);

  const [revision, setRevision] = useState(0);

  const loadSourcesAndStats = useCallback(async () => {
    try {
      const [srcData, stData] = await Promise.all([api.listSources(), api.getStats()]);
      setCategories(srcData.categories);
      setSources(srcData.items);
      setGroupPending(srcData.group_buffer_pending);
      setStats(stData);
    } catch (err) {
      console.error(err);
    }
  }, []);

  const refreshEverything = () => {
    void loadSourcesAndStats();
    setRevision((value) => value + 1);
  };

  useEffect(() => {
    loadSourcesAndStats();
    const timer = window.setInterval(loadSourcesAndStats, 30000);
    return () => window.clearInterval(timer);
  }, [loadSourcesAndStats]);

  const handleSyncAll = async () => {
    setSyncingAll(true);
    try {
      await api.syncAllSources();
      refreshEverything();
    } finally {
      setSyncingAll(false);
    }
  };

  const hasChannelIssue = sources.some(
    (s) => s.enabled && (s.status === 'auth_expired' || s.status === 'error'),
  );

  return (
    <div className="min-h-screen flex flex-col bg-slate-50/70">
      <AppHeader
        active={navTab}
        onNavigate={setNavTab}
        hasChannelIssue={hasChannelIssue}
        syncing={syncingAll}
        onSync={handleSyncAll}
        onManual={() => setManualModalOpen(true)}
      />

      <SourceStatusBar sources={sources} onClickSource={() => setNavTab('sources')} />

      <main className="flex-1">
        {navTab === 'sources' && (
          <SourcesPage
            categories={categories}
            sources={sources}
            groupBufferPending={groupPending}
            onRefresh={refreshEverything}
          />
        )}

        {navTab === 'settings' && <SettingsPage />}
        {navTab === 'help' && <HelpPage />}

        <DashboardPage
          active={navTab === 'dashboard'}
          categories={categories}
          sources={sources}
          stats={stats}
          revision={revision}
          onRefresh={refreshEverything}
          onRead={loadSourcesAndStats}
        />
      </main>

      <ManualIngestModal
        open={manualModalOpen}
        categories={categories}
        onClose={() => setManualModalOpen(false)}
        onCreated={refreshEverything}
      />
    </div>
  );
}

export default App;
