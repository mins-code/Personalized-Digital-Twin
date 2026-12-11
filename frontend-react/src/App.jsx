import React from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider } from './contexts/AuthContext';
import AuthGuard from './components/AuthGuard';
import Navbar from './components/Navbar';
import StudyActivityTracker from './components/StudyActivityTracker';

import LandingPage    from './pages/LandingPage';
import LoginPage      from './pages/LoginPage';
import RegisterPage   from './pages/RegisterPage';
import DashboardPage  from './pages/DashboardPage';
import StudyLogPage   from './pages/StudyLogPage';
import QuizSetupPage  from './pages/QuizSetupPage';
import QuizPage       from './pages/QuizPage';
import SimulatorPage  from './pages/SimulatorPage';
import AnalyticsPage  from './pages/AnalyticsPage';
import TimetablePage  from './pages/TimetablePage';
import CommutePage    from './pages/CommutePage';
import SettingsPage   from './pages/SettingsPage';

export default function App() {
  return (
    <AuthProvider>
      <Navbar />
      <Routes>
        {/* Public */}
        <Route path="/"         element={<LandingPage />} />
        <Route path="/login"    element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />

        {/* Protected */}
        <Route path="/dashboard"  element={<AuthGuard><DashboardPage /></AuthGuard>} />
        <Route path="/log"        element={<AuthGuard><StudyLogPage /></AuthGuard>} />
        <Route path="/quiz-setup" element={<AuthGuard><QuizSetupPage /></AuthGuard>} />
        <Route path="/quiz"       element={<AuthGuard><QuizPage /></AuthGuard>} />
        <Route path="/simulator"  element={<AuthGuard><SimulatorPage /></AuthGuard>} />
        <Route path="/analytics"  element={<AuthGuard><AnalyticsPage /></AuthGuard>} />
        <Route path="/timetable"  element={<AuthGuard><TimetablePage /></AuthGuard>} />
        <Route path="/commute"    element={<AuthGuard><CommutePage /></AuthGuard>} />
        <Route path="/settings"   element={<AuthGuard><SettingsPage /></AuthGuard>} />

        {/* Fallback */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      <StudyActivityTracker />
    </AuthProvider>
  );
}

