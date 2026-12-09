import React, { useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import { apiService } from '../services/api';
import {
  BookMarked,
  MessageSquare,
  HelpCircle,
  Layers,
  ArrowLeft,
  CheckCircle,
  Key
} from 'lucide-react';

export function TopicDetails() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { topics, setTopics, addToast } = useApp();

  const existing = topics.find(t => t.id === id);
  const [topic, setTopic] = useState(existing || null);
  const [isLoading, setIsLoading] = useState(!existing);

  useEffect(() => {
    if (existing) {
      setTopic(existing);
      setIsLoading(false);
      return;
    }

    let active = true;
    apiService
      .getTopicById(id)
      .then((fetched) => {
        if (active) setTopic(fetched);
      })
      .catch(() => {
        if (active) setTopic(null);
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => { active = false; };
  }, [id, existing]);

  const handleMarkReviewed = async () => {
    if (!topic) return;
    const nextProgress = Math.min(100, (topic.progress || 0) + 20);
    try {
      const updated = await apiService.updateTopicProgress(topic.id, nextProgress);
      setTopic(updated);
      setTopics(prev => prev.map(t => t.id === updated.id ? updated : t));
      addToast(`Mastery updated to ${updated.progress}%!`, 'success');
    } catch (err) {
      addToast(err.message || 'Failed to update topic progress.', 'error');
    }
  };

  if (isLoading) {
    return (
      <div className="card" style={{ maxWidth: '700px', margin: '2rem auto', textAlign: 'center', padding: '3rem' }}>
        <p style={{ color: 'var(--text-secondary)' }}>Loading topic details...</p>
      </div>
    );
  }

  if (!topic) {
    return (
      <div className="card" style={{ maxWidth: '700px', margin: '2rem auto', textAlign: 'center', padding: '3rem' }}>
        <BookMarked size={44} style={{ color: 'var(--text-muted)', marginBottom: '1rem' }} />
        <h3>Topic not found</h3>
        <p style={{ color: 'var(--text-secondary)', margin: '0.5rem 0 1.25rem 0' }}>
          This topic may have been removed with its source document.
        </p>
        <button onClick={() => navigate('/topics')} className="btn btn-primary">
          <ArrowLeft size={16} /> Back to Topics
        </button>
      </div>
    );
  }

  return (
    <div className="animate-fade-in" style={{ maxWidth: '1000px', margin: '0 auto' }}>
      <button onClick={() => navigate('/topics')} className="btn btn-ghost btn-sm" style={{ marginBottom: '1rem' }}>
        <ArrowLeft size={16} /> Back to Topics
      </button>

      {/* Header Banner */}
      <div className="card glass-card" style={{ marginBottom: '1.75rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '1rem' }}>
          <div style={{ flex: 1, minWidth: '240px' }}>
            <span className="badge badge-info" style={{ marginBottom: '0.5rem' }}>{topic.subject}</span>
            <h1 style={{ fontSize: '1.75rem', marginBottom: '0.25rem' }}>{topic.name}</h1>
            <p className="page-subtitle">{topic.overview}</p>
          </div>

          <div style={{ minWidth: '200px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.875rem', marginBottom: '0.375rem' }}>
              <span>Topic Mastery</span>
              <strong>{topic.progress}%</strong>
            </div>
            <div className="progress-bar-bg">
              <div className="progress-bar-fill" style={{ width: `${topic.progress}%` }} />
            </div>
            {topic.progress < 100 && (
              <button onClick={handleMarkReviewed} className="btn btn-ghost btn-sm" style={{ marginTop: '0.5rem', paddingLeft: 0 }}>
                +20% Mark Section Reviewed
              </button>
            )}
          </div>
        </div>

        {/* Action Shortcut Buttons */}
        <div style={{ display: 'flex', gap: '0.75rem', marginTop: '1.5rem', flexWrap: 'wrap' }}>
          <button onClick={() => navigate('/chat')} className="btn btn-primary">
            <MessageSquare size={16} /> Ask AI
          </button>
          <button onClick={() => navigate('/quiz')} className="btn btn-secondary">
            <HelpCircle size={16} /> Take Quiz
          </button>
          <button onClick={() => navigate('/flashcards')} className="btn btn-secondary">
            <Layers size={16} /> Generate Flashcards
          </button>
        </div>
      </div>

      {/* Detailed Breakdown Grid */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1.5rem' }}>
        {/* Key Concepts */}
        <div className="card">
          <h3 style={{ fontSize: '1.1rem', marginBottom: '1rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <CheckCircle size={18} style={{ color: 'var(--success)' }} /> Key Concepts
          </h3>
          <ul style={{ listStyle: 'none', display: 'flex', flexDirection: 'column', gap: '0.625rem' }}>
            {(topic.keyConcepts || []).map((concept, idx) => (
              <li key={idx} style={{ fontSize: '0.875rem', padding: '0.5rem 0.75rem', backgroundColor: 'var(--bg-secondary)', borderRadius: 'var(--radius-sm)' }}>
                {concept}
              </li>
            ))}
          </ul>
        </div>

        {/* Important Terms */}
        <div className="card">
          <h3 style={{ fontSize: '1.1rem', marginBottom: '1rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <Key size={18} style={{ color: 'var(--accent)' }} /> Important Terms
          </h3>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
            {(topic.importantTerms || []).map((term, idx) => (
              <span key={idx} className="badge badge-neutral" style={{ padding: '0.5rem 0.75rem', fontSize: '0.8125rem' }}>
                {term}
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
