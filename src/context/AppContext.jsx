import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import { mockProfile } from '../data/mockData';
import { apiService, getAuthToken, setAuthToken } from '../services/api';

const AppContext = createContext();

const EMPTY_PLAN = { title: 'Your Study Schedule', totalHours: 0, days: [] };

export function AppProvider({ children }) {
  const [profile, setProfile] = useState(mockProfile);
  const [isAuthenticated, setIsAuthenticated] = useState(() => Boolean(getAuthToken()));
  const [isLoadingSession, setIsLoadingSession] = useState(() => Boolean(getAuthToken()));

  const [documents, setDocuments] = useState([]);
  const [topics, setTopics] = useState([]);
  const [quizScore, setQuizScore] = useState('0%');
  const [studyPlan, setStudyPlan] = useState(EMPTY_PLAN);
  const [notifications, setNotifications] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);

  const [searchQuery, setSearchQuery] = useState('');
  const [toasts, setToasts] = useState([]);

  const removeToast = useCallback((id) => {
    setToasts(prev => prev.filter(t => t.id !== id));
  }, []);

  const addToast = useCallback((message, type = 'info') => {
    const id = Date.now() + Math.random();
    setToasts(prev => [...prev, { id, message, type }]);
    setTimeout(() => {
      removeToast(id);
    }, 4000);
  }, [removeToast]);

  const loadWorkspaceData = useCallback(async () => {
    const [meRes, docsList, dashRes, planRes, notifRes] = await Promise.all([
      apiService.getMe(),
      apiService.getDocuments(),
      apiService.getDashboardData(),
      apiService.getStudyPlan(),
      apiService.getNotifications(),
    ]);

    setProfile(meRes.user);
    setDocuments(docsList);
    setTopics(dashRes.topics || []);
    setQuizScore(dashRes.stats?.quizScore || '0%');
    setStudyPlan(planRes || EMPTY_PLAN);
    setNotifications(notifRes.notifications || []);
    setUnreadCount(notifRes.unreadCount || 0);
  }, []);

  useEffect(() => {
    const token = getAuthToken();
    if (!token) {
      setIsLoadingSession(false);
      return;
    }

    loadWorkspaceData()
      .then(() => {
        setIsAuthenticated(true);
      })
      .catch(() => {
        setAuthToken(null);
        setIsAuthenticated(false);
      })
      .finally(() => {
        setIsLoadingSession(false);
      });
  }, [loadWorkspaceData]);

  const login = async (email, password, customName) => {
    const isRegisterFlow = typeof customName === 'string' && customName.trim().length > 0;
    const authRes = isRegisterFlow
      ? await apiService.register(customName.trim(), email, password)
      : await apiService.login(email, password);

    setAuthToken(authRes.token);
    setProfile(authRes.user);
    setIsAuthenticated(true);

    try {
      await loadWorkspaceData();
    } catch {
      // Keep authenticated even if auxiliary refresh is delayed
    }

    addToast(
      isRegisterFlow
        ? `Account created! Welcome, ${authRes.user.name}!`
        : `Welcome back, ${authRes.user.name}!`,
      'success'
    );
    return authRes.user;
  };

  const loginDemo = async () => {
    const authRes = await apiService.loginDemo();
    setAuthToken(authRes.token);
    setProfile(authRes.user);
    setIsAuthenticated(true);
    try {
      await loadWorkspaceData();
    } catch {
      // ignore delayed refresh
    }
    addToast(`Signed in as ${authRes.user.name}!`, 'success');
    return authRes.user;
  };

  const logout = () => {
    setAuthToken(null);
    setIsAuthenticated(false);
    setProfile(mockProfile);
    setDocuments([]);
    setTopics([]);
    setQuizScore('0%');
    setStudyPlan(EMPTY_PLAN);
    setNotifications([]);
    setUnreadCount(0);
    addToast('Signed out successfully.', 'info');
  };

  const updateProfile = async (updatedData) => {
    const res = await apiService.updateProfile(updatedData);
    setProfile(res.user);
    addToast('Settings preferences saved successfully!', 'success');
    return res.user;
  };

  const uploadDocument = async (file, subject = '') => {
    const res = await apiService.uploadDocument(file, subject);
    setDocuments(prev => [res.document, ...prev]);
    if (res.topic) {
      setTopics(prev => [res.topic, ...prev]);
    }
    try {
      const notifRes = await apiService.getNotifications();
      setNotifications(notifRes.notifications || []);
      setUnreadCount(notifRes.unreadCount || 0);
    } catch {
      // ignore notification refresh errors
    }
    addToast(`"${res.document.name}" uploaded and indexed (${res.chunksIndexed} sections)!`, 'success');
    return res;
  };

  const deleteDocument = async (id) => {
    const doc = documents.find(d => d.id === id);
    await apiService.deleteDocument(id);
    setDocuments(prev => prev.filter(d => d.id !== id));
    setTopics(prev => prev.filter(t => t.documentId !== id));
    addToast(`"${doc?.name || 'Document'}" deleted.`, 'warning');
  };

  const refreshDashboard = useCallback(async () => {
    try {
      const [dashRes, notifRes] = await Promise.all([
        apiService.getDashboardData(),
        apiService.getNotifications(),
      ]);
      setTopics(dashRes.topics || []);
      setQuizScore(dashRes.stats?.quizScore || '0%');
      setNotifications(notifRes.notifications || []);
      setUnreadCount(notifRes.unreadCount || 0);
    } catch {
      // ignore background refresh error
    }
  }, []);

  const markNotificationsRead = async () => {
    await apiService.markNotificationsRead();
    setNotifications(prev => prev.map(n => ({ ...n, isRead: true })));
    setUnreadCount(0);
  };

  return (
    <AppContext.Provider value={{
      isAuthenticated,
      isLoadingSession,
      login,
      loginDemo,
      logout,
      profile,
      setProfile,
      updateProfile,
      documents,
      setDocuments,
      topics,
      setTopics,
      quizScore,
      setQuizScore,
      studyPlan,
      setStudyPlan,
      notifications,
      unreadCount,
      markNotificationsRead,
      uploadDocument,
      deleteDocument,
      refreshDashboard,
      searchQuery,
      setSearchQuery,
      toasts,
      addToast,
      removeToast
    }}>
      {children}
    </AppContext.Provider>
  );
}

export function useApp() {
  const context = useContext(AppContext);
  if (!context) {
    throw new Error('useApp must be used within an AppProvider');
  }
  return context;
}
