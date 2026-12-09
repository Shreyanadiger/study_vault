import React, { useState, useEffect } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useTheme } from '../../context/ThemeContext';
import { useApp } from '../../context/AppContext';
import { apiService } from '../../services/api';
import { Search, Bell, Sun, Moon, Menu, User, FileText, BookMarked } from 'lucide-react';

export function Topbar({ setMobileOpen }) {
  const location = useLocation();
  const navigate = useNavigate();
  const { theme, toggleTheme } = useTheme();
  const { searchQuery, setSearchQuery, notifications, unreadCount, markNotificationsRead } = useApp();

  const [searchResults, setSearchResults] = useState(null);
  const [showNotifs, setShowNotifs] = useState(false);

  useEffect(() => {
    const q = searchQuery.trim();
    if (!q) {
      setSearchResults(null);
      return;
    }

    const timer = setTimeout(() => {
      apiService
        .search(q)
        .then(res => setSearchResults(res))
        .catch(() => setSearchResults(null));
    }, 250);

    return () => clearTimeout(timer);
  }, [searchQuery]);

  const getPageTitle = () => {
    const path = location.pathname;
    if (path === '/') return 'Dashboard';
    if (path.startsWith('/documents')) return 'Documents';
    if (path.startsWith('/chat')) return 'AI Study Assistant';
    if (path.startsWith('/quiz')) return 'Quiz Center';
    if (path.startsWith('/flashcards')) return 'Flashcards';
    if (path.startsWith('/planner')) return 'Study Planner';
    if (path.startsWith('/topics')) return 'Topics';
    if (path.startsWith('/settings')) return 'Settings';
    return 'StudyVault AI';
  };

  const hasSearchHits = searchResults && (
    (searchResults.documents?.length || 0) > 0 ||
    (searchResults.topics?.length || 0) > 0
  );

  return (
    <header className="topbar">
      <div className="topbar-left">
        <button
          className="btn btn-ghost btn-icon mobile-menu-btn"
          onClick={() => setMobileOpen(true)}
          aria-label="Open Navigation Menu"
        >
          <Menu size={22} />
        </button>
        <div className="topbar-title-group">
          <h1 className="topbar-title">{getPageTitle()}</h1>
        </div>
      </div>

      <div className="topbar-right" style={{ position: 'relative' }}>
        <div className="topbar-search" style={{ position: 'relative' }}>
          <Search size={16} className="search-icon" />
          <input
            type="text"
            placeholder="Search documents, topics..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="search-input"
          />

          {searchQuery.trim() && searchResults && (
            <div
              className="card"
              style={{
                position: 'absolute',
                top: '110%',
                right: 0,
                width: '300px',
                zIndex: 1000,
                padding: '0.75rem',
                boxShadow: 'var(--shadow-lg)'
              }}
            >
              {!hasSearchHits ? (
                <p style={{ fontSize: '0.8125rem', color: 'var(--text-muted)', margin: 0 }}>
                  No matching documents or topics.
                </p>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                  {searchResults.documents.slice(0, 4).map(doc => (
                    <button
                      key={doc.id}
                      type="button"
                      onClick={() => { setSearchQuery(''); navigate('/documents'); }}
                      className="btn btn-ghost btn-sm"
                      style={{ justifyContent: 'flex-start', textAlign: 'left' }}
                    >
                      <FileText size={14} style={{ color: 'var(--accent)' }} />
                      <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{doc.name}</span>
                    </button>
                  ))}
                  {searchResults.topics.slice(0, 4).map(topic => (
                    <button
                      key={topic.id}
                      type="button"
                      onClick={() => { setSearchQuery(''); navigate(`/topics/${topic.id}`); }}
                      className="btn btn-ghost btn-sm"
                      style={{ justifyContent: 'flex-start', textAlign: 'left' }}
                    >
                      <BookMarked size={14} style={{ color: 'var(--success)' }} />
                      <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{topic.name}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        <button onClick={toggleTheme} className="btn btn-ghost btn-icon" title="Toggle Theme">
          {theme === 'dark' ? <Sun size={19} /> : <Moon size={19} />}
        </button>

        <div style={{ position: 'relative' }}>
          <button
            className="btn btn-ghost btn-icon topbar-notification-btn"
            title="Notifications"
            onClick={() => setShowNotifs(prev => !prev)}
          >
            <Bell size={19} />
            {unreadCount > 0 && <span className="notification-badge" />}
          </button>

          {showNotifs && (
            <div
              className="card"
              style={{
                position: 'absolute',
                top: '120%',
                right: 0,
                width: '320px',
                zIndex: 1000,
                padding: '0.875rem',
                boxShadow: 'var(--shadow-lg)'
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem' }}>
                <strong style={{ fontSize: '0.875rem' }}>Notifications</strong>
                {unreadCount > 0 && (
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{ fontSize: '0.75rem', padding: '0.2rem 0.5rem' }}
                    onClick={markNotificationsRead}
                  >
                    Mark all read
                  </button>
                )}
              </div>
              {notifications.length === 0 ? (
                <p style={{ fontSize: '0.8125rem', color: 'var(--text-muted)', margin: 0 }}>
                  You're all caught up.
                </p>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem', maxHeight: '260px', overflowY: 'auto' }}>
                  {notifications.slice(0, 6).map(n => (
                    <div
                      key={n.id}
                      style={{
                        padding: '0.5rem 0.625rem',
                        borderRadius: 'var(--radius-sm)',
                        backgroundColor: n.isRead ? 'var(--bg-secondary)' : 'var(--accent-light)',
                        fontSize: '0.8125rem'
                      }}
                    >
                      <div style={{ fontWeight: 600 }}>{n.title}</div>
                      <div style={{ color: 'var(--text-secondary)', fontSize: '0.75rem' }}>{n.message}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Shadow person avatar badge */}
        <div className="topbar-profile">
          <div style={{
            width: '34px',
            height: '34px',
            borderRadius: 'var(--radius-full)',
            backgroundColor: 'var(--surface-hover)',
            border: '1px solid var(--accent-light)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            color: 'var(--accent)'
          }}>
            <User size={18} />
          </div>
        </div>
      </div>
    </header>
  );
}
