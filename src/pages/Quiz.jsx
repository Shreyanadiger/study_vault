import React, { useState, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp } from '../context/AppContext';
import { apiService } from '../services/api';
import {
  HelpCircle,
  Play,
  CheckCircle,
  XCircle,
  Clock,
  RotateCcw,
  BookOpen,
  Award
} from 'lucide-react';

const DEFAULT_SUBJECTS = [
  'Database Management Systems',
  'Machine Learning',
  'Computer Networks',
  'Full Stack Development'
];

export function Quiz() {
  const navigate = useNavigate();
  const { topics, setQuizScore, refreshDashboard, addToast } = useApp();

  const subjectOptions = useMemo(() => {
    const userSubjects = topics.map(t => t.subject).filter(Boolean);
    return Array.from(new Set([...userSubjects, ...DEFAULT_SUBJECTS]));
  }, [topics]);

  const topicOptions = useMemo(() => {
    const userTopics = topics.map(t => t.name).filter(Boolean);
    const defaults = [
      'Database Normalization',
      'Functional Dependencies',
      'SQL Queries & Joins',
      'Supervised Learning Models'
    ];
    return Array.from(new Set([...userTopics, ...defaults]));
  }, [topics]);

  const [quizState, setQuizState] = useState('setup'); // 'setup', 'in_progress', 'results'
  const [quizData, setQuizData] = useState(null);
  const [currentQuestionIndex, setCurrentQuestionIndex] = useState(0);
  const [selectedAnswers, setSelectedAnswers] = useState({});
  const [results, setResults] = useState(null);
  const [startedAt, setStartedAt] = useState(null);
  const [isLoading, setIsLoading] = useState(false);

  // Setup form parameters
  const [subject, setSubject] = useState(subjectOptions[0] || 'Database Management Systems');
  const [topic, setTopic] = useState(topicOptions[0] || 'Database Normalization');
  const [difficulty, setDifficulty] = useState('Medium');
  const [questionCount, setQuestionCount] = useState(5);

  React.useEffect(() => {
    if (topics.length > 0) {
      setSubject(topics[0].subject || subjectOptions[0]);
      setTopic(topics[0].name || topicOptions[0]);
    }
  }, [topics]);

  const questions = quizData?.questions || [];
  const currentQ = questions[currentQuestionIndex];
  const totalQuestions = questions.length;

  const handleStartQuiz = async () => {
    setIsLoading(true);
    try {
      const generated = await apiService.generateQuiz({
        subject,
        topic,
        difficulty,
        questionCount
      });
      setQuizData(generated);
      setSelectedAnswers({});
      setCurrentQuestionIndex(0);
      setStartedAt(Date.now());
      setQuizState('in_progress');
    } catch (err) {
      addToast(err.message || 'Failed to generate quiz.', 'error');
    } finally {
      setIsLoading(false);
    }
  };

  const handleSelectOption = (optIndex) => {
    setSelectedAnswers(prev => ({
      ...prev,
      [currentQuestionIndex]: optIndex
    }));
  };

  const handleNext = () => {
    if (currentQuestionIndex < totalQuestions - 1) {
      setCurrentQuestionIndex(prev => prev + 1);
    }
  };

  const handlePrev = () => {
    if (currentQuestionIndex > 0) {
      setCurrentQuestionIndex(prev => prev - 1);
    }
  };

  const handleSubmit = async () => {
    if (!quizData) return;
    setIsLoading(true);
    const elapsedSeconds = startedAt ? Math.max(1, Math.round((Date.now() - startedAt) / 1000)) : 0;

    try {
      const graded = await apiService.submitQuizAnswers(quizData.id, selectedAnswers, elapsedSeconds);
      setResults(graded);
      if (graded.averageQuizScore) {
        setQuizScore(graded.averageQuizScore);
      }
      await refreshDashboard();
      setQuizState('results');
    } catch (err) {
      addToast(err.message || 'Failed to submit quiz.', 'error');
    } finally {
      setIsLoading(false);
    }
  };

  const handleTryAgain = () => {
    setSelectedAnswers({});
    setCurrentQuestionIndex(0);
    setResults(null);
    setQuizState('setup');
  };

  return (
    <div className="animate-fade-in" style={{ maxWidth: '900px', margin: '0 auto' }}>
      <div className="page-header">
        <h1>Quiz Center</h1>
        <p className="page-subtitle">Test your understanding and identify target area improvements.</p>
      </div>

      {/* STEP 1: Quiz Setup Form */}
      {quizState === 'setup' && (
        <div className="card glass-card">
          <h2 style={{ fontSize: '1.25rem', marginBottom: '1.25rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <HelpCircle style={{ color: 'var(--accent)' }} size={22} /> Configure Your Quiz
          </h2>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1.25rem', marginBottom: '1.5rem' }}>
            <div className="input-group">
              <label className="input-label">Select Subject</label>
              <select value={subject} onChange={e => setSubject(e.target.value)} className="select-field">
                {subjectOptions.map(s => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </select>
            </div>

            <div className="input-group">
              <label className="input-label">Select Topic</label>
              <select value={topic} onChange={e => setTopic(e.target.value)} className="select-field">
                {topicOptions.map(t => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </select>
            </div>

            <div className="input-group">
              <label className="input-label">Difficulty</label>
              <select value={difficulty} onChange={e => setDifficulty(e.target.value)} className="select-field">
                <option value="Easy">Easy</option>
                <option value="Medium">Medium</option>
                <option value="Hard">Hard</option>
              </select>
            </div>

            <div className="input-group">
              <label className="input-label">Number of Questions</label>
              <select value={questionCount} onChange={e => setQuestionCount(Number(e.target.value))} className="select-field">
                <option value={5}>5 Questions</option>
                <option value={10}>10 Questions</option>
                <option value={20}>20 Questions</option>
              </select>
            </div>
          </div>

          <button onClick={handleStartQuiz} className="btn btn-primary btn-lg" style={{ width: '100%' }} disabled={isLoading}>
            <Play size={18} /> {isLoading ? 'Generating Quiz...' : 'Start Quiz'}
          </button>
        </div>
      )}

      {/* STEP 2: Interactive Quiz View */}
      {quizState === 'in_progress' && currentQ && (
        <div className="card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
            <span style={{ fontWeight: 600, fontSize: '0.9375rem', color: 'var(--text-secondary)' }}>
              Question {currentQuestionIndex + 1} of {totalQuestions}
            </span>
            <span className="badge badge-info">{difficulty} Difficulty</span>
          </div>

          {/* Progress Bar */}
          <div className="progress-bar-bg" style={{ marginBottom: '1.5rem' }}>
            <div
              className="progress-bar-fill"
              style={{ width: `${((currentQuestionIndex + 1) / totalQuestions) * 100}%` }}
            />
          </div>

          {/* Question text */}
          <h3 style={{ fontSize: '1.2rem', lineHeight: '1.4', marginBottom: '1.5rem', color: 'var(--text-primary)' }}>
            {currentQ.question}
          </h3>

          {/* Options */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem', marginBottom: '2rem' }}>
            {currentQ.options.map((opt, idx) => {
              const isSelected = selectedAnswers[currentQuestionIndex] === idx;
              return (
                <button
                  key={idx}
                  onClick={() => handleSelectOption(idx)}
                  className="card"
                  style={{
                    textAlign: 'left',
                    padding: '1rem 1.25rem',
                    backgroundColor: isSelected ? 'var(--accent-light)' : 'var(--surface)',
                    borderColor: isSelected ? 'var(--accent)' : 'var(--border-color)',
                    color: isSelected ? 'var(--accent)' : 'var(--text-primary)',
                    fontWeight: isSelected ? 600 : 400,
                    cursor: 'pointer'
                  }}
                >
                  {opt}
                </button>
              );
            })}
          </div>

          {/* Controls */}
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <button
              onClick={handlePrev}
              disabled={currentQuestionIndex === 0}
              className="btn btn-secondary"
            >
              Previous
            </button>

            {currentQuestionIndex === totalQuestions - 1 ? (
              <button onClick={handleSubmit} className="btn btn-primary" disabled={isLoading}>
                {isLoading ? 'Grading...' : 'Submit Quiz'}
              </button>
            ) : (
              <button onClick={handleNext} className="btn btn-primary">
                Next Question
              </button>
            )}
          </div>
        </div>
      )}

      {/* STEP 3: Quiz Results Screen */}
      {quizState === 'results' && results && (
        <div className="card glass-card" style={{ textAlign: 'center', padding: '2.5rem 1.5rem' }}>
          <div style={{
            width: '64px',
            height: '64px',
            borderRadius: 'var(--radius-full)',
            backgroundColor: 'rgba(16, 185, 129, 0.15)',
            color: 'var(--success)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            margin: '0 auto 1rem auto'
          }}>
            <Award size={36} />
          </div>

          <h2 style={{ fontSize: '1.75rem', marginBottom: '0.25rem' }}>Quiz Completed!</h2>
          <p className="page-subtitle" style={{ marginBottom: '1.5rem' }}>{quizData?.title}</p>

          <div style={{ fontSize: '3rem', fontFamily: 'var(--font-heading)', fontWeight: 800, color: 'var(--accent)', marginBottom: '0.25rem' }}>
            {results.scorePercentage}%
          </div>
          <p style={{ fontWeight: 600, color: 'var(--text-secondary)', marginBottom: '2rem' }}>
            {results.correctCount} / {results.totalCount} Correct Answers
          </p>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '1rem', marginBottom: '2rem', textAlign: 'left' }}>
            <div className="card">
              <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Correct</span>
              <div style={{ fontSize: '1.25rem', fontWeight: 700, color: 'var(--success)', marginTop: '0.25rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                <CheckCircle size={16} /> {results.correctCount}
              </div>
            </div>
            <div className="card">
              <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Incorrect</span>
              <div style={{ fontSize: '1.25rem', fontWeight: 700, color: 'var(--danger)', marginTop: '0.25rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                <XCircle size={16} /> {results.totalCount - results.correctCount}
              </div>
            </div>
            <div className="card">
              <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Time Elapsed</span>
              <div style={{ fontSize: '1.25rem', fontWeight: 700, color: 'var(--info)', marginTop: '0.25rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                <Clock size={16} /> {results.timeTaken}
              </div>
            </div>
          </div>

          {/* Weak Topics Analysis */}
          <div className="card" style={{ textAlign: 'left', marginBottom: '2rem', backgroundColor: 'var(--bg-secondary)' }}>
            <h4 style={{ fontSize: '0.9375rem', marginBottom: '0.5rem', color: 'var(--warning)' }}>
              {results.weakTopics?.length > 0 ? 'Weak Topics Identified:' : 'Study Recommendation:'}
            </h4>
            {results.weakTopics?.length > 0 && (
              <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '1rem' }}>
                {results.weakTopics.map((t, idx) => (
                  <span key={idx} className="badge badge-warning">{t}</span>
                ))}
              </div>
            )}
            <p style={{ fontSize: '0.84375rem', color: 'var(--text-secondary)' }}>
              <strong>Recommendation:</strong> {results.recommendation}
            </p>
          </div>

          {/* Answer Review */}
          {results.review?.length > 0 && (
            <div style={{ textAlign: 'left', marginBottom: '2rem', display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              <h4 style={{ fontSize: '1rem' }}>Answer Review</h4>
              {results.review.map((item, idx) => (
                <div key={item.id || idx} className="card" style={{ padding: '1rem', borderLeft: `4px solid ${item.isCorrect ? 'var(--success)' : 'var(--danger)'}` }}>
                  <p style={{ fontWeight: 600, fontSize: '0.9375rem', marginBottom: '0.35rem' }}>
                    {idx + 1}. {item.question}
                  </p>
                  <p style={{ fontSize: '0.8125rem', color: item.isCorrect ? 'var(--success)' : 'var(--danger)', marginBottom: '0.25rem' }}>
                    Your answer: {item.selectedAnswer !== null && item.selectedAnswer !== undefined ? item.options[item.selectedAnswer] : 'Not answered'}
                  </p>
                  {!item.isCorrect && (
                    <p style={{ fontSize: '0.8125rem', color: 'var(--success)', marginBottom: '0.25rem' }}>
                      Correct answer: {item.options[item.correctAnswer]}
                    </p>
                  )}
                  <p style={{ fontSize: '0.8125rem', color: 'var(--text-secondary)' }}>
                    {item.explanation}
                  </p>
                </div>
              ))}
            </div>
          )}

          {/* Action Buttons */}
          <div style={{ display: 'flex', justifyContent: 'center', gap: '1rem', flexWrap: 'wrap' }}>
            <button onClick={handleTryAgain} className="btn btn-secondary">
              <RotateCcw size={16} /> Try Again
            </button>
            <button onClick={() => navigate('/documents')} className="btn btn-primary">
              <BookOpen size={16} /> Study Weak Topics
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
