import React, { useState, useEffect, useMemo } from 'react';
import { useApp } from '../context/AppContext';
import { apiService } from '../services/api';
import {
  Layers,
  ChevronLeft,
  ChevronRight,
  RotateCw,
  Sparkles,
  CheckCircle2,
  Trash2
} from 'lucide-react';

export function Flashcards() {
  const { topics, addToast } = useApp();
  const [cards, setCards] = useState([]);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [isFlipped, setIsFlipped] = useState(false);
  const [subjectFilter, setSubjectFilter] = useState('All');
  const [isLoading, setIsLoading] = useState(true);
  const [isGenerating, setIsGenerating] = useState(false);

  useEffect(() => {
    let active = true;
    apiService
      .getFlashcards()
      .then((list) => {
        if (active) setCards(list);
      })
      .catch((err) => {
        if (active) addToast(err.message || 'Failed to load flashcards.', 'error');
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => { active = false; };
  }, [addToast]);

  const subjectOptions = useMemo(() => {
    const fromTopics = topics.map(t => t.subject).filter(Boolean);
    const fromCards = cards.map(c => c.subject).filter(Boolean);
    const defaults = [
      'Artificial Intelligence',
      'Database Management Systems',
      'Computer Networks',
      'Machine Learning'
    ];
    return Array.from(new Set([...fromTopics, ...fromCards, ...defaults]));
  }, [topics, cards]);

  const activeCards = cards.filter(c => subjectFilter === 'All' || c.subject === subjectFilter);
  const safeIndex = activeCards.length > 0 ? Math.min(currentIndex, activeCards.length - 1) : 0;
  const currentCard = activeCards[safeIndex];

  const handleGenerate = async () => {
    setIsGenerating(true);
    try {
      const created = await apiService.generateFlashcards({
        subject: subjectFilter,
        count: 5
      });
      setCards(prev => [...created, ...prev]);
      setCurrentIndex(0);
      setIsFlipped(false);
      addToast(`Generated ${created.length} flashcards!`, 'success');
    } catch (err) {
      addToast(err.message || 'Failed to generate flashcards.', 'error');
    } finally {
      setIsGenerating(false);
    }
  };

  const handleToggleMastered = async (e) => {
    e.stopPropagation();
    if (!currentCard) return;
    try {
      const updated = await apiService.updateFlashcard(currentCard.id, {
        mastered: !currentCard.mastered
      });
      setCards(prev => prev.map(c => c.id === updated.id ? updated : c));
    } catch (err) {
      addToast(err.message || 'Could not update card.', 'error');
    }
  };

  const handleDeleteCard = async () => {
    if (!currentCard) return;
    try {
      await apiService.deleteFlashcard(currentCard.id);
      setCards(prev => prev.filter(c => c.id !== currentCard.id));
      setCurrentIndex(prev => Math.max(0, prev - 1));
      setIsFlipped(false);
      addToast('Flashcard removed.', 'info');
    } catch (err) {
      addToast(err.message || 'Could not delete card.', 'error');
    }
  };

  const handleNext = () => {
    setIsFlipped(false);
    if (safeIndex < activeCards.length - 1) {
      setCurrentIndex(safeIndex + 1);
    }
  };

  const handlePrev = () => {
    setIsFlipped(false);
    if (safeIndex > 0) {
      setCurrentIndex(safeIndex - 1);
    }
  };

  return (
    <div className="animate-fade-in" style={{ maxWidth: '800px', margin: '0 auto' }}>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '1rem' }}>
        <div>
          <h1>Flashcards</h1>
          <p className="page-subtitle">Learn faster with spaced repetition and active recall techniques.</p>
        </div>
        <button onClick={handleGenerate} className="btn btn-primary" disabled={isGenerating}>
          <Sparkles size={16} /> {isGenerating ? 'Generating...' : 'Generate Flashcards'}
        </button>
      </div>

      {/* Top Filter Controls */}
      <div className="card glass-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '2rem', flexWrap: 'wrap', gap: '1rem' }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
          <Layers style={{ color: 'var(--accent)' }} size={20} />
          <span style={{ fontWeight: 600, fontSize: '0.9375rem' }}>Subject:</span>
          <select
            value={subjectFilter}
            onChange={e => { setSubjectFilter(e.target.value); setCurrentIndex(0); setIsFlipped(false); }}
            className="select-field"
            style={{ width: 'auto', padding: '0.375rem 0.75rem' }}
          >
            <option value="All">All Subjects</option>
            {subjectOptions.map(s => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        </div>

        <span className="badge badge-info">
          {activeCards.length > 0 ? `Card ${safeIndex + 1} of ${activeCards.length}` : '0 Cards'}
        </span>
      </div>

      {!isLoading && activeCards.length === 0 && (
        <div className="card" style={{ padding: '3rem 1.5rem', textAlign: 'center' }}>
          <Layers size={48} style={{ color: 'var(--text-muted)', marginBottom: '1rem' }} />
          <h3>No flashcards yet</h3>
          <p style={{ marginTop: '0.25rem', marginBottom: '1.5rem', color: 'var(--text-secondary)' }}>
            Generate active-recall flashcards from your uploaded study notes or starter topics.
          </p>
          <button onClick={handleGenerate} className="btn btn-primary" disabled={isGenerating}>
            <Sparkles size={16} /> {isGenerating ? 'Generating...' : 'Generate Flashcards'}
          </button>
        </div>
      )}

      {/* 3D Flip Flashcard */}
      {currentCard && (
        <>
          <div style={{ perspective: '1000px', marginBottom: '1.5rem' }}>
            <div
              onClick={() => setIsFlipped(prev => !prev)}
              style={{
                width: '100%',
                minHeight: '280px',
                position: 'relative',
                transformStyle: 'preserve-3d',
                transition: 'transform 0.6s cubic-bezier(0.4, 0, 0.2, 1)',
                transform: isFlipped ? 'rotateY(180deg)' : 'rotateY(0deg)',
                cursor: 'pointer'
              }}
            >
              {/* Front Side */}
              <div
                className="card glass-card"
                style={{
                  position: 'absolute',
                  inset: 0,
                  backfaceVisibility: 'hidden',
                  WebkitBackfaceVisibility: 'hidden',
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                  padding: '2.5rem 2rem',
                  textAlign: 'center',
                  boxShadow: 'var(--shadow-lg)'
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span className="badge badge-neutral">{currentCard.subject}</span>
                  <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Click card to flip</span>
                </div>

                <h2 style={{ fontSize: '1.35rem', lineHeight: '1.4', margin: '1.5rem 0' }}>
                  {currentCard.front}
                </h2>

                <div>
                  <span className="btn btn-secondary btn-sm">
                    <RotateCw size={14} /> Reveal Answer
                  </span>
                </div>
              </div>

              {/* Back Side */}
              <div
                className="card"
                style={{
                  position: 'absolute',
                  inset: 0,
                  backfaceVisibility: 'hidden',
                  WebkitBackfaceVisibility: 'hidden',
                  transform: 'rotateY(180deg)',
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                  padding: '2.5rem 2rem',
                  textAlign: 'center',
                  backgroundColor: 'var(--surface)',
                  border: '1px solid var(--accent-light)',
                  boxShadow: 'var(--shadow-glow)'
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span className="badge badge-success">Answer</span>
                  <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Click to see question</span>
                </div>

                <p style={{ fontSize: '1.05rem', lineHeight: '1.6', color: 'var(--text-primary)', margin: '1.5rem 0' }}>
                  {currentCard.back}
                </p>

                <div>
                  <button
                    type="button"
                    onClick={handleToggleMastered}
                    className={`btn btn-sm ${currentCard.mastered ? 'btn-primary' : 'btn-secondary'}`}
                  >
                    <CheckCircle2 size={14} /> {currentCard.mastered ? 'Mastered' : 'Mark as Mastered'}
                  </button>
                </div>
              </div>
            </div>
          </div>

          {/* Navigation Controls */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem' }}>
            <button onClick={handlePrev} disabled={safeIndex === 0} className="btn btn-secondary">
              <ChevronLeft size={18} /> Previous Card
            </button>

            <button onClick={handleDeleteCard} className="btn btn-ghost btn-sm" style={{ color: 'var(--danger)' }}>
              <Trash2 size={15} /> Remove Card
            </button>

            <button onClick={handleNext} disabled={safeIndex >= activeCards.length - 1} className="btn btn-primary">
              Next Card <ChevronRight size={18} />
            </button>
          </div>
        </>
      )}
    </div>
  );
}
