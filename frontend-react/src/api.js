import axios from 'axios';

const api = axios.create({
  baseURL: process.env.REACT_APP_API_BASE_URL || '',
  withCredentials: true,
});

/* ── Auth ───────────────────────────────────────────────── */
export const loginUser = (student_id, password) => {
  const fd = new FormData();
  fd.append('student_id', student_id);
  fd.append('password', password);
  return api.post('/login', fd);
};

export const registerUser = (student_id, password, confirm_password) => {
  const fd = new FormData();
  fd.append('student_id', student_id);
  fd.append('password', password);
  fd.append('confirm_password', confirm_password);
  return api.post('/register', fd);
};

export const logoutUser = () => api.get('/logout');
export const getCurrentUser = () => api.get('/api/me');

/* ── Dashboard & Context ────────────────────────────────── */
export const getDashboardStats = (params = {}) => api.get('/api/dashboard-stats', { params });
export const getDashboardMeta = (params = {}) => api.get('/api/dashboard-meta', { params });
export const getQuizHistory = (params = {}) => api.get('/api/quiz-history', { params });
export const getModelStatus = (params = {}) => api.get('/api/model-status', { params });

/* ── Profile, Privacy & Data Portability ────────────────── */
export const getProfile = () => api.get('/api/profile');
export const updateProfile = (data) => api.put('/api/profile', data);
export const exportUserData = () => api.get('/api/export-data');
export const deleteUserAccount = () => api.delete('/api/account');

/* ── In-App Activity Capture & Content Reports ──────────── */
export const logStudyEvent = (event) => api.post('/api/study-events', event);
export const getCandidateSessions = () => api.get('/api/candidate-sessions');
export const confirmCandidateSession = (id, data = {}) => api.post(`/api/candidate-sessions/${id}/confirm`, data);
export const dismissCandidateSession = (id) => api.post(`/api/candidate-sessions/${id}/dismiss`);
export const submitContentReport = (report) => api.post('/api/content-reports', report);
export const listContentReports = () => api.get('/api/content-reports');

/* ── Timetable & Academic Calendar ──────────────────────── */
export const getAcademicEvents = () => api.get('/api/academic-events');
export const addAcademicEvent = (event) => api.post('/api/academic-events', event);
export const updateAcademicEvent = (id, event) => api.put(`/api/academic-events/${id}`, event);
export const deleteAcademicEvent = (id) => api.delete(`/api/academic-events/${id}`);
export const getAcademicSchedules = () => api.get('/api/academic-schedules');
export const updateAcademicSchedule = (id, schedule) => api.put(`/api/academic-schedules/${id}`, schedule);
export const confirmAcademicSchedule = (id, variant) => api.post(`/api/academic-schedules/${id}/confirm`, { variant });
export const deleteAcademicSchedule = (id) => api.delete(`/api/academic-schedules/${id}`);
export const addScheduleEvent = (id, event) => api.post(`/api/academic-schedules/${id}/events`, event);
export const uploadSchedulePDF = (file, category, options = {}) => {
  const fd = new FormData();
  fd.append('file', file);
  fd.append('category', category);
  if (options.effective_from) fd.append('effective_from', options.effective_from);
  if (options.effective_to) fd.append('effective_to', options.effective_to);
  return api.post('/api/upload-schedule', fd, {
    headers: { 'Content-Type': 'multipart/form-data' }
  });
};

/* ── Pending Tasks & Effort Estimates ───────────────────── */
export const getPendingTasks = (params = {}) => api.get('/api/tasks', { params });
export const addPendingTask = (data) => api.post('/api/tasks', data);
export const updatePendingTask = (id, data) => api.put(`/api/tasks/${id}`, data);
export const deletePendingTask = (id) => api.delete(`/api/tasks/${id}`);

/* ── Commute Tracking ───────────────────────────────────── */
export const getCommuteRecords = () => api.get('/api/commute');
export const addCommuteRecord = (data) => api.post('/api/commute', data);
export const updateCommuteRecord = (id, data) => api.put(`/api/commute/${id}`, data);
export const deleteCommuteRecord = (id) => api.delete(`/api/commute/${id}`);
export const geocodeLocation = (query) => api.get('/api/commute/geocode', { params: { q: query } });
export const getCommuteLocations = () => api.get('/api/commute/locations');
export const saveCommuteLocations = (data) => api.post('/api/commute/locations', data);
export const estimateCommuteRoute = (data) => api.post('/api/commute/estimate', data);
export const sendCommuteEvent = (data) => api.post('/api/commute/event', data);
export const getCommuteWeekdaySummary = () => api.get('/api/commute/weekday-summary');

/* ── Wearable Health Sync ───────────────────────────────── */
export const getHealthStatus = () => api.get('/api/health/status');
export const connectHealth = (provider) => api.post('/api/health/connect', { provider });
export const syncHealth = (days = 14) => api.post('/api/health/sync', { days });
export const disconnectHealth = (deleteImported = true) => api.post('/api/health/disconnect', { delete_imported: deleteImported });

/* ── In-App Study Sessions ──────────────────────────────── */
export const getStudySessions = () => api.get('/api/study-sessions');
export const addStudySession = (data) => api.post('/api/study-sessions', data);

/* ── What-If Simulator ──────────────────────────────────── */
export const predictInstant = (data) => api.post('/api/predict-instant', data);
export const getRetentionScenario = (data) => api.post('/api/retention-scenario', data);
export const listScorePredictions = (subject) => api.get('/api/score-predictions', { params: subject ? { subject } : {} });

/* ── Syllabus / RAG ─────────────────────────────────────── */
export const uploadSyllabus = (file) => {
  const fd = new FormData();
  fd.append('file', file);
  return api.post('/api/upload-syllabus', fd, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
};
export const getSyllabusUploadJob = (jobId) => api.get(`/api/upload-jobs/${jobId}`);
export const confirmSyllabusSubject = (jobId, subject, action = 'confirm') =>
  api.post(`/api/upload-jobs/${jobId}/subject`, { subject, action });

export const listSyllabuses = () => api.get('/api/syllabuses');
export const deleteSyllabus = () => api.post('/api/delete-syllabus');
export const deleteSingleSyllabus = (filename) =>
  api.post('/api/delete-single-syllabus', { filename });
export const listSavedSummaries = () => api.get('/api/summaries');
export const saveSummary = (summary) => api.post('/api/summaries', summary);
export const deleteSavedSummary = (id) => api.delete(`/api/summaries/${id}`);

/* ── Quiz ────────────────────────────────────────────────── */
export const generateQuiz = (topic, subject, selected_files, quantity, difficulty, description = '') =>
  api.post('/api/generate-quiz', { topic, subject, selected_files, quantity, difficulty, description });
export const summarizeMaterial = (selected_files, topic = '', subject = '') =>
  api.post('/api/summarize-material', { selected_files, topic, subject });

export const submitQuizScore = (payload) => api.post('/api/submit-quiz-score', payload);

/* ── Delayed Retention Quizzes & Forecasting ────────────── */
export const getDelayedQuizzes = () => api.get('/api/delayed-quizzes');
export const scheduleDelayedQuiz = (data) => api.post('/api/delayed-quizzes', data);
export const dismissDelayedQuiz = (id, data = {}) => api.post(`/api/delayed-quizzes/${id}/dismiss`, data);
export const generateDelayedQuiz = (id, data = {}) => api.post(`/api/delayed-quizzes/${id}/generate`, data);
export const submitDelayedQuiz = (id, payload) => api.post(`/api/delayed-quizzes/${id}/submit`, payload);
export const predictDelayedRetention = (data) => api.post('/api/predict-delayed-retention', data);

/* ── Textbook Meaning-Preservation Checker ──────────────── */
export const checkMeaning = (data) => api.post('/api/check-meaning', data);
export const reviseSimplification = (data) => api.post('/api/revise-simplification', data);

export default api;
