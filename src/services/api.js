const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api';

const TOKEN_KEY = 'studyvault_token';

export function getAuthToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function setAuthToken(token) {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function request(path, options = {}) {
  const token = getAuthToken();
  const headers = new Headers(options.headers || {});

  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  }).catch(() => {
    throw new Error('Cannot reach backend server. Make sure the backend is running on port 8000.');
  });

  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    const message =
      data?.detail ||
      data?.message ||
      (response.status >= 500
        ? 'Backend server error or unavailable (port 8000). Please check that the backend is running.'
        : `Request failed (${response.status})`);
    const err = new Error(message);
    err.status = response.status;
    throw err;
  }

  return data;
}

export const apiService = {
  // Authentication & Profile
  async register(name, email, password) {
    return request('/auth/register', {
      method: 'POST',
      body: JSON.stringify({ name, email, password }),
    });
  },

  async login(email, password) {
    return request('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });
  },

  async loginDemo() {
    return request('/auth/demo', {
      method: 'POST',
    });
  },

  async getMe() {
    return request('/auth/me');
  },

  async updateProfile(profileData) {
    return request('/auth/profile', {
      method: 'PUT',
      body: JSON.stringify(profileData),
    });
  },

  // Dashboard, Search & Notifications
  async getDashboardData() {
    return request('/dashboard');
  },

  async getNotifications() {
    return request('/notifications');
  },

  async markNotificationsRead() {
    return request('/notifications/read', { method: 'POST' });
  },

  async search(query) {
    return request(`/search?q=${encodeURIComponent(query)}`);
  },

  // Document services
  async getDocuments() {
    const data = await request('/documents');
    return data.documents || [];
  },

  async uploadDocument(file, subject = '') {
    const formData = new FormData();
    formData.append('file', file);
    if (subject) {
      formData.append('subject', subject);
    }
    return request('/documents/upload', {
      method: 'POST',
      body: formData,
    });
  },

  async getDocumentById(id) {
    const data = await request(`/documents/${encodeURIComponent(id)}`);
    return data.document;
  },

  async deleteDocument(id) {
    return request(`/documents/${encodeURIComponent(id)}`, { method: 'DELETE' });
  },

  // Topics services
  async getTopics() {
    const data = await request('/topics');
    return data.topics || [];
  },

  async getTopicById(id) {
    const data = await request(`/topics/${encodeURIComponent(id)}`);
    return data.topic;
  },

  async updateTopicProgress(id, progress) {
    const data = await request(`/topics/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ progress }),
    });
    return data.topic;
  },

  // AI Chat services
  async getChatHistory() {
    return request('/chat/history');
  },

  async clearChatHistory() {
    return request('/chat/history', { method: 'DELETE' });
  },

  async getChatContext() {
    return request('/chat/context');
  },

  async sendChatMessage(message, documentIds = null) {
    return request('/chat/message', {
      method: 'POST',
      body: JSON.stringify({ message, documentIds }),
    });
  },

  // Quiz services
  async generateQuiz(params) {
    return request('/quiz/generate', {
      method: 'POST',
      body: JSON.stringify(params),
    });
  },

  async submitQuizAnswers(quizId, answers, timeTakenSeconds = 0) {
    return request('/quiz/submit', {
      method: 'POST',
      body: JSON.stringify({ quizId, answers, timeTakenSeconds }),
    });
  },

  async getQuizHistory() {
    return request('/quiz/history');
  },

  // Flashcards services
  async getFlashcards(subject = 'All') {
    const query = subject && subject !== 'All' ? `?subject=${encodeURIComponent(subject)}` : '';
    const data = await request(`/flashcards${query}`);
    return data.flashcards || [];
  },

  async generateFlashcards(params) {
    const data = await request('/flashcards/generate', {
      method: 'POST',
      body: JSON.stringify(params),
    });
    return data.flashcards || [];
  },

  async createFlashcard(payload) {
    const data = await request('/flashcards', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    return data.flashcard;
  },

  async updateFlashcard(id, payload) {
    const data = await request(`/flashcards/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
    return data.flashcard;
  },

  async deleteFlashcard(id) {
    return request(`/flashcards/${encodeURIComponent(id)}`, { method: 'DELETE' });
  },

  // Study Planner services
  async getStudyPlan() {
    const data = await request('/planner');
    return data.studyPlan;
  },

  async createStudyPlan(preferences) {
    const data = await request('/planner/generate', {
      method: 'POST',
      body: JSON.stringify(preferences),
    });
    return data.studyPlan;
  },

  async toggleStudyDay(dayNumber, completed) {
    const data = await request(`/planner/days/${dayNumber}`, {
      method: 'PATCH',
      body: JSON.stringify({ completed }),
    });
    return data.studyPlan;
  },
};
