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
export const getDashboardStats = () => api.get('/api/dashboard-stats');
export const getDashboardMeta = () => api.get('/api/dashboard-meta');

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

/* ── Commute Tracking ───────────────────────────────────── */
export const getCommuteRecords = () => api.get('/api/commute');
export const addCommuteRecord = (data) => api.post('/api/commute', data);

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
export const generateQuiz = (topic, subject, selected_files, quantity, difficulty) =>
  api.post('/api/generate-quiz', { topic, subject, selected_files, quantity, difficulty });
export const summarizeMaterial = (selected_files, topic = '', subject = '') =>
  api.post('/api/summarize-material', { selected_files, topic, subject });

export const submitQuizScore = (payload) => api.post('/api/submit-quiz-score', payload);

export default api;
