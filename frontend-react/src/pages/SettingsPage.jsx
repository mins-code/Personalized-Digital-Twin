import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext';
import NoiseOverlay from '../components/NoiseOverlay';
import LoadingSpinner from '../components/LoadingSpinner';
import {
  deleteUserAccount,
  exportUserData,
  getProfile,
  updateProfile,
} from '../api';

const COMMON_TIMEZONES = [
  'UTC',
  'Asia/Kolkata',
  'America/New_York',
  'America/Chicago',
  'America/Denver',
  'America/Los_Angeles',
  'Europe/London',
  'Europe/Berlin',
  'Europe/Paris',
  'Asia/Singapore',
  'Asia/Tokyo',
  'Australia/Sydney',
];

export default function SettingsPage() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  // Profile fields
  const [studentId, setStudentId] = useState(user?.student_id || '');
  const [timezone, setTimezone] = useState('UTC');
  const [institution, setInstitution] = useState('');
  const [semester, setSemester] = useState('');
  const [commuteOptIn, setCommuteOptIn] = useState(false);
  const [commutePaused, setCommutePaused] = useState(false);
  const [wearableConnected, setWearableConnected] = useState(false);

  // Delete confirmation modal
  const [showDeleteModal, setShowDeleteModal] = useState(false);
  const [deleteConfirmText, setDeleteConfirmText] = useState('');

  const timezoneOptions = useMemo(() => {
    const detected = Intl.DateTimeFormat().resolvedOptions().timeZone;
    const set = new Set(COMMON_TIMEZONES);
    if (detected) set.add(detected);
    if (timezone) set.add(timezone);
    return Array.from(set);
  }, [timezone]);

  useEffect(() => {
    getProfile()
      .then((res) => {
        const p = res.data?.profile || res.data || {};
        setStudentId(p.student_id || user?.student_id || '');
        setTimezone(p.timezone || 'UTC');
        setInstitution(p.institution || '');
        setSemester(p.semester || '');
        setCommuteOptIn(Boolean(p.commute_tracking_opt_in));
        setCommutePaused(Boolean(p.commute_paused));
        setWearableConnected(Boolean(p.google_health_connected));
      })
      .catch((err) => {
        setError(err?.response?.data?.error || 'Could not load profile settings.');
      })
      .finally(() => setLoading(false));
  }, [user?.student_id]);

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError('');
    setSuccess('');
    try {
      await updateProfile({
        timezone,
        institution: institution.trim(),
        semester: semester.trim(),
        commute_tracking_opt_in: commuteOptIn,
        commute_paused: commutePaused,
      });
      setSuccess('Profile and privacy preferences saved.');
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not update settings.');
    } finally {
      setSaving(false);
    }
  };

  const handleExport = async () => {
    setExporting(true);
    setError('');
    setSuccess('');
    try {
      const res = await exportUserData();
      const blob = new Blob([JSON.stringify(res.data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      const stamp = new Date().toISOString().slice(0, 10);
      a.href = url;
      a.download = `cognisync-export-${studentId || 'student'}-${stamp}.json`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      setSuccess('Your data export JSON has been downloaded.');
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not export your data.');
    } finally {
      setExporting(false);
    }
  };

  const handleDeleteAccount = async () => {
    setDeleting(true);
    setError('');
    try {
      await deleteUserAccount();
      await logout();
      navigate('/', { replace: true });
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not delete account.');
      setDeleting(false);
    }
  };

  if (loading) {
    return (
      <div className="page-container ambient-bg">
        <NoiseOverlay />
        <main className="page-main">
          <LoadingSpinner message="Loading settings…" />
        </main>
      </div>
    );
  }

  return (
    <div className="page-container ambient-bg">
      <NoiseOverlay />
      <main className="page-main" style={{ maxWidth: '940px', display: 'grid', gap: '1.75rem' }}>
        <header>
          <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>ACCOUNT, PRIVACY &amp; DATA</p>
          <h1 style={{ marginTop: '0.35rem' }}>Settings</h1>
          <p style={{ marginTop: '0.5rem' }}>
            Manage your academic profile, consent toggles, and full data portability or permanent account deletion.
          </p>
        </header>

        {error && <p className="msg-error" style={{ marginTop: 0 }}>{error}</p>}
        {success && <p className="msg-success" style={{ marginTop: 0 }}>{success}</p>}

        <form onSubmit={handleSave} style={{ display: 'grid', gap: '1.75rem' }}>
          {/* Academic Profile */}
          <section className="glass-panel card" style={{ display: 'grid', gap: '1.15rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
              <div>
                <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>ACADEMIC PROFILE</p>
                <h2 style={{ fontSize: '1.4rem', marginTop: '0.15rem' }}>Student identity &amp; term</h2>
              </div>
              {studentId && (
                <span className="cs-badge cs-badge-muted">Student ID: {studentId}</span>
              )}
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1rem' }}>
              <div>
                <label className="label-sm" htmlFor="settings-timezone" style={{ marginBottom: '0.35rem' }}>Timezone</label>
                <select
                  id="settings-timezone"
                  className="ghost-select"
                  value={timezone}
                  onChange={(e) => setTimezone(e.target.value)}
                >
                  {timezoneOptions.map((tz) => (
                    <option key={tz} value={tz}>{tz}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="label-sm" htmlFor="settings-institution" style={{ marginBottom: '0.35rem' }}>Institution</label>
                <input
                  id="settings-institution"
                  className="ghost-input"
                  value={institution}
                  onChange={(e) => setInstitution(e.target.value)}
                  placeholder="e.g. State University"
                />
              </div>
              <div>
                <label className="label-sm" htmlFor="settings-semester" style={{ marginBottom: '0.35rem' }}>Semester / Term</label>
                <input
                  id="settings-semester"
                  className="ghost-input"
                  value={semester}
                  onChange={(e) => setSemester(e.target.value)}
                  placeholder="e.g. Fall 2026"
                />
              </div>
            </div>
          </section>

          {/* Privacy & Consent */}
          <section className="glass-panel card" style={{ display: 'grid', gap: '1rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.6rem' }}>
              <div>
                <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>PRIVACY &amp; CONSENT</p>
                <h2 style={{ fontSize: '1.4rem', marginTop: '0.15rem' }}>Tracking controls</h2>
              </div>
              <Link to="/commute" className="secondary-button">
                Open commute map &amp; routes
              </Link>
            </div>

            <div className="toggle-row">
              <div>
                <strong style={{ fontSize: '0.9rem', color: 'var(--primary)' }}>Commute tracking opt-in</strong>
                <p className="text-xs text-on-surface-variant">
                  Allow commute route baselines and geofence trip webhooks. Off by default; raw GPS traces are never stored.
                </p>
              </div>
              <label className="toggle-switch">
                <input
                  type="checkbox"
                  checked={commuteOptIn}
                  onChange={(e) => setCommuteOptIn(e.target.checked)}
                />
                <span className="toggle-slider" />
              </label>
            </div>

            <div className="toggle-row">
              <div>
                <strong style={{ fontSize: '0.9rem', color: 'var(--primary)' }}>Pause commute tracking</strong>
                <p className="text-xs text-on-surface-variant">
                  Temporarily stop accepting automatic commute webhooks while keeping your saved Home/College pins.
                </p>
              </div>
              <label className="toggle-switch">
                <input
                  type="checkbox"
                  checked={commutePaused}
                  onChange={(e) => setCommutePaused(e.target.checked)}
                />
                <span className="toggle-slider" />
              </label>
            </div>

            <div className="toggle-row">
              <div>
                <strong style={{ fontSize: '0.9rem', color: 'var(--primary)' }}>Wearable &amp; Health Connect status</strong>
                <p className="text-xs text-on-surface-variant">
                  {wearableConnected
                    ? 'Connected: wearable sleep and readiness signals are synced when available.'
                    : 'Not connected: CogniSync works completely without wearables using your logged sleep, study sessions, and quizzes.'}
                </p>
              </div>
              <span className={wearableConnected ? 'cs-badge cs-badge-supported' : 'cs-badge cs-badge-muted'}>
                {wearableConnected ? 'Connected' : 'Optional / Off'}
              </span>
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <button type="submit" className="glow-button" disabled={saving}>
                {saving ? 'Saving…' : 'Save settings'}
              </button>
            </div>
          </section>
        </form>

        {/* Data Portability & Deletion */}
        <section className="glass-panel card" style={{ display: 'grid', gap: '1.1rem' }}>
          <div>
            <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>DATA PORTABILITY &amp; DELETION</p>
            <h2 style={{ fontSize: '1.4rem', marginTop: '0.15rem' }}>Own your data</h2>
          </div>

          <div className="toggle-row" style={{ flexWrap: 'wrap' }}>
            <div style={{ flex: '1 1 280px' }}>
              <strong style={{ fontSize: '0.92rem', color: 'var(--primary)' }}>Export all personal data (JSON)</strong>
              <p className="text-xs text-on-surface-variant">
                Download your profile, study sessions, quizzes, predictions, schedules, commute records, and summaries in a single JSON file.
              </p>
            </div>
            <button type="button" className="secondary-button" onClick={handleExport} disabled={exporting}>
              {exporting ? 'Preparing export…' : 'Export my data (JSON)'}
            </button>
          </div>

          <div
            className="toggle-row"
            style={{
              flexWrap: 'wrap',
              borderColor: 'rgba(255, 180, 171, 0.25)',
              background: 'rgba(147, 0, 10, 0.12)',
            }}
          >
            <div style={{ flex: '1 1 280px' }}>
              <strong style={{ fontSize: '0.92rem', color: 'var(--error)' }}>Delete account &amp; all data</strong>
              <p className="text-xs text-on-surface-variant">
                Permanently deletes your account, study logs, quiz history, uploaded PDFs, indexed vectors, and commute records. This cannot be undone.
              </p>
            </div>
            <button
              type="button"
              className="danger-button"
              onClick={() => {
                setDeleteConfirmText('');
                setShowDeleteModal(true);
              }}
            >
              Delete account &amp; all data
            </button>
          </div>
        </section>
      </main>

      {/* Account Deletion Confirmation Modal */}
      {showDeleteModal && (
        <div className="modal-backdrop" role="presentation" onClick={() => !deleting && setShowDeleteModal(false)}>
          <div
            className="modal-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-account-title"
            onClick={(e) => e.stopPropagation()}
            style={{ display: 'grid', gap: '1rem' }}
          >
            <h2 id="delete-account-title" style={{ fontSize: '1.5rem', color: 'var(--error)' }}>
              Permanently delete account?
            </h2>
            <p className="text-sm text-on-surface-variant">
              This will permanently erase your CogniSync account ({studentId || 'current user'}), all study logs, quiz attempts, delayed schedules, commute records, timetables, uploaded PDFs, and vector embeddings.
            </p>
            <div>
              <label className="label-sm" htmlFor="confirm-delete-input" style={{ marginBottom: '0.35rem' }}>
                Type DELETE to confirm
              </label>
              <input
                id="confirm-delete-input"
                className="ghost-input"
                value={deleteConfirmText}
                onChange={(e) => setDeleteConfirmText(e.target.value)}
                placeholder="DELETE"
                autoFocus
              />
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.6rem', marginTop: '0.25rem' }}>
              <button
                type="button"
                className="secondary-button"
                onClick={() => setShowDeleteModal(false)}
                disabled={deleting}
              >
                Cancel
              </button>
              <button
                type="button"
                className="danger-button"
                onClick={handleDeleteAccount}
                disabled={deleting || deleteConfirmText.trim() !== 'DELETE'}
              >
                {deleting ? 'Deleting…' : 'Confirm permanent deletion'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
