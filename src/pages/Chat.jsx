import React, { useState, useRef, useEffect } from 'react';
import { useApp } from '../context/AppContext';
import { apiService } from '../services/api';
import { mockSuggestedQuestions } from '../data/mockData';
import {
  Send,
  Trash2,
  Sparkles,
  User,
  Bot,
  BookOpen,
  FileText,
  CheckSquare,
  Square,
  HelpCircle
} from 'lucide-react';

export function Chat() {
  const { addToast } = useApp();
  const [messages, setMessages] = useState([]);
  const [contextData, setContextData] = useState({
    selectedDocuments: [],
    availableDocuments: [],
    retrievedSectionsCount: 0,
    topics: []
  });
  const [selectedDocIds, setSelectedDocIds] = useState([]);
  const [input, setInput] = useState('');
  const [isTyping, setIsTyping] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const feedEndRef = useRef(null);

  const scrollToBottom = () => {
    feedEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    let active = true;
    apiService
      .getChatHistory()
      .then((res) => {
        if (!active) return;
        setMessages(res.messages || []);
        if (res.context) {
          setContextData(res.context);
          setSelectedDocIds((res.context.availableDocuments || []).map(d => d.id));
        }
      })
      .catch((err) => {
        if (active) addToast(err.message || 'Failed to load chat history.', 'error');
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });

    return () => { active = false; };
  }, [addToast]);

  useEffect(() => {
    scrollToBottom();
  }, [messages, isTyping]);

  const toggleDocSelection = (docId) => {
    setSelectedDocIds(prev =>
      prev.includes(docId) ? prev.filter(id => id !== docId) : [...prev, docId]
    );
  };

  const handleClearChat = async () => {
    try {
      await apiService.clearChatHistory();
      setMessages([]);
      addToast('Chat history cleared.', 'info');
    } catch (err) {
      addToast(err.message || 'Could not clear chat history.', 'error');
    }
  };

  const handleSend = async (textToSend) => {
    const query = (textToSend || input).trim();
    if (!query || isTyping) return;

    const tempId = `temp-${Date.now()}`;
    const optimisticUserMsg = {
      id: tempId,
      sender: 'user',
      text: query,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    };

    setMessages(prev => [...prev, optimisticUserMsg]);
    if (!textToSend) setInput('');
    setIsTyping(true);

    try {
      const docFilter = selectedDocIds.length > 0 ? selectedDocIds : null;
      const res = await apiService.sendChatMessage(query, docFilter);
      setMessages(prev => [
        ...prev.filter(m => m.id !== tempId),
        res.userMessage,
        res.aiMessage
      ]);
      if (res.context) {
        setContextData(res.context);
      }
    } catch (err) {
      setMessages(prev => prev.filter(m => m.id !== tempId));
      addToast(err.message || 'Failed to get AI response.', 'error');
    } finally {
      setIsTyping(false);
    }
  };

  return (
    <div className="animate-fade-in">
      <div className="page-header" style={{ marginBottom: '1.25rem', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem' }}>
        <div>
          <h1>AI Study Assistant</h1>
          <p className="page-subtitle">Ask questions about your study materials and get instant, grounded explanations.</p>
        </div>
        {messages.length > 0 && (
          <button onClick={handleClearChat} className="btn btn-secondary btn-sm">
            <Trash2 size={14} /> Clear Chat
          </button>
        )}
      </div>

      <div className="chat-container">
        {/* Main Chat Conversation */}
        <div className="chat-main">
          {/* Messages Feed */}
          <div className="chat-feed">
            {!isLoading && messages.length === 0 && (
              <div style={{ textAlign: 'center', padding: '3rem 1.5rem', color: 'var(--text-secondary)' }}>
                <Bot size={40} style={{ color: 'var(--accent)', marginBottom: '0.75rem' }} />
                <h3 style={{ fontSize: '1.1rem', marginBottom: '0.35rem', color: 'var(--text-primary)' }}>
                  Ask anything about your StudyVault
                </h3>
                <p style={{ fontSize: '0.875rem', maxWidth: '460px', margin: '0 auto' }}>
                  Select a suggested question below or type your own query. Responses are grounded in your uploaded documents with page citations.
                </p>
              </div>
            )}

            {messages.map(msg => (
              <div key={msg.id} className={`message-row ${msg.sender}`}>
                <div
                  className="message-avatar"
                  style={{
                    backgroundColor: msg.sender === 'user' ? 'var(--accent)' : 'var(--accent-light)',
                    color: msg.sender === 'user' ? '#ffffff' : 'var(--accent)'
                  }}
                >
                  {msg.sender === 'user' ? <User size={18} /> : <Bot size={18} />}
                </div>
                <div className="message-bubble">
                  <p style={{ whiteSpace: 'pre-line', color: msg.sender === 'user' ? '#ffffff' : 'var(--text-primary)' }}>
                    {msg.text}
                  </p>

                  {/* Sources pills for AI messages */}
                  {msg.sources && msg.sources.length > 0 && (
                    <div style={{ marginTop: '0.875rem', paddingTop: '0.625rem', borderTop: '1px solid var(--border-color)' }}>
                      <span style={{ fontSize: '0.75rem', fontWeight: 600, color: 'var(--text-muted)', display: 'block', marginBottom: '0.375rem' }}>
                        Sources:
                      </span>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.375rem' }}>
                        {msg.sources.map((src, idx) => (
                          <span key={idx} className="badge badge-neutral" style={{ fontSize: '0.71875rem' }} title={src.snippet || ''}>
                            <FileText size={12} /> {src.docName} — Page {src.page}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  <span style={{ fontSize: '0.6875rem', color: msg.sender === 'user' ? 'rgba(255,255,255,0.7)' : 'var(--text-muted)', display: 'block', marginTop: '0.375rem', textAlign: 'right' }}>
                    {msg.timestamp}
                  </span>
                </div>
              </div>
            ))}

            {isTyping && (
              <div className="message-row ai">
                <div className="message-avatar" style={{ backgroundColor: 'var(--accent-light)', color: 'var(--accent)' }}>
                  <Bot size={18} />
                </div>
                <div className="message-bubble" style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', padding: '0.75rem 1rem' }}>
                  <Sparkles size={16} className="text-accent" style={{ animation: 'spin 2s linear infinite' }} />
                  <span style={{ fontSize: '0.875rem', color: 'var(--text-secondary)' }}>Retrieving context & generating answer...</span>
                </div>
              </div>
            )}
            <div ref={feedEndRef} />
          </div>

          {/* Suggested Questions Chips */}
          <div style={{ padding: '0.75rem 1.25rem', borderTop: '1px solid var(--border-color)', backgroundColor: 'var(--bg-secondary)', display: 'flex', gap: '0.5rem', overflowX: 'auto' }}>
            {mockSuggestedQuestions.map((q, i) => (
              <button
                key={i}
                onClick={() => handleSend(q)}
                className="btn btn-secondary btn-sm"
                style={{ borderRadius: 'var(--radius-full)', whiteSpace: 'nowrap', fontSize: '0.78125rem' }}
                disabled={isTyping}
              >
                <HelpCircle size={13} /> {q}
              </button>
            ))}
          </div>

          {/* Chat Input */}
          <div className="chat-input-area">
            <form onSubmit={(e) => { e.preventDefault(); handleSend(); }} style={{ display: 'flex', gap: '0.5rem' }}>
              <input
                type="text"
                className="input-field"
                placeholder="Ask anything about your study notes..."
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={isTyping}
              />
              <button type="submit" className="btn btn-primary btn-icon" disabled={!input.trim() || isTyping}>
                <Send size={18} />
              </button>
            </form>
          </div>
        </div>

        {/* Right Side Study Context Panel */}
        <div className="context-panel">
          <div>
            <h3 style={{ fontSize: '1.05rem', marginBottom: '0.25rem' }}>Current Study Context</h3>
            <p style={{ fontSize: '0.78125rem', color: 'var(--text-muted)' }}>
              {(contextData.availableDocuments || []).length > 0 ? 'RAG Indexing Active' : 'No documents indexed yet'}
            </p>
          </div>

          <div>
            <h4 style={{ fontSize: '0.84375rem', color: 'var(--text-secondary)', marginBottom: '0.5rem' }}>
              Selected Documents ({selectedDocIds.length})
            </h4>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
              {(contextData.availableDocuments || []).length === 0 ? (
                <span style={{ fontSize: '0.8125rem', color: 'var(--text-muted)' }}>
                  Upload documents to ground AI responses.
                </span>
              ) : (
                contextData.availableDocuments.map((doc) => {
                  const checked = selectedDocIds.includes(doc.id);
                  return (
                    <button
                      key={doc.id}
                      type="button"
                      onClick={() => toggleDocSelection(doc.id)}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '0.5rem',
                        fontSize: '0.8125rem',
                        color: 'var(--text-primary)',
                        background: 'none',
                        border: 'none',
                        padding: 0,
                        textAlign: 'left',
                        cursor: 'pointer'
                      }}
                    >
                      {checked ? (
                        <CheckSquare size={15} style={{ color: 'var(--success)', flexShrink: 0 }} />
                      ) : (
                        <Square size={15} style={{ color: 'var(--text-muted)', flexShrink: 0 }} />
                      )}
                      <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {doc.name}
                      </span>
                    </button>
                  );
                })
              )}
            </div>
          </div>

          <div>
            <h4 style={{ fontSize: '0.84375rem', color: 'var(--text-secondary)', marginBottom: '0.5rem' }}>
              Retrieved / Indexed Sections
            </h4>
            <span className="badge badge-info">{contextData.retrievedSectionsCount} sections available</span>
          </div>

          <div>
            <h4 style={{ fontSize: '0.84375rem', color: 'var(--text-secondary)', marginBottom: '0.5rem' }}>
              Detected Key Topics
            </h4>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.375rem' }}>
              {(contextData.topics || []).length === 0 ? (
                <span style={{ fontSize: '0.8125rem', color: 'var(--text-muted)' }}>None yet</span>
              ) : (
                contextData.topics.map((t, idx) => (
                  <span key={idx} className="badge badge-neutral">
                    <BookOpen size={11} /> {t}
                  </span>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
