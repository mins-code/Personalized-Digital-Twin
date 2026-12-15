import { useEffect, useState } from 'react';
import { connectHealth, disconnectHealth, getHealthStatus, syncHealth } from '../api';

const errorText = (err) => err?.response?.data?.error || 'Request failed. Is the backend running?';

export default function HealthConnectionPanel() {
  const [status, setStatus] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');

  useEffect(() => {
    getHealthStatus().then((r) => setStatus(r.data)).catch((err) => setMessage(errorText(err)));
  }, []);

  const run = async (call, done) => {
    setBusy(true);
    setMessage('');
    try {
      const { data } = await call();
      setStatus(data);
      setMessage(done(data));
    } catch (err) {
      setMessage(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const onDisconnect = () => {
    if (!window.confirm('Disconnect and delete all health records imported from this source? Manually logged sleep is kept.')) return;
    run(() => disconnectHealth(true), (d) => `Disconnected. ${d.deleted_records} imported records deleted.`);
  };

  if (!status) {
    return <p className="text-xs text-on-surface-variant" role="status">{message || 'Loading wearable status…'}</p>;
  }

  const mock = status.providers?.mock;
  const google = status.providers?.google;
  const healthConnect = status.providers?.health_connect;
  const isPush = Boolean(status.providers?.[status.provider]?.push);
  const coverage = status.latest_features_available?.length ?? 0;
  const total = coverage + (status.latest_features_missing?.length ?? 0);

  return (
    <div className="toggle-row" style={{ alignItems: 'flex-start' }}>
      <div style={{ display: 'grid', gap: '0.35rem' }}>
        <strong style={{ fontSize: '0.9rem', color: 'var(--primary)' }}>Wearable &amp; health data</strong>
        {status.connected ? (
          <p className="text-xs text-on-surface-variant">
            {status.is_mock ? 'Demo wearable (generated sample data, not real measurements). ' : ''}
            {isPush ? 'Data arrives from the CogniSync phone app via Health Connect. ' : ''}
            {status.record_count} daily records
            {status.latest_record_date ? `, latest ${status.latest_record_date} (${coverage}/${total} fatigue inputs present)` : ''}.
            {' '}{isPush ? 'Last received' : 'Last sync'}: {status.last_sync_at ? new Date(status.last_sync_at).toLocaleString() : 'never'}
            {status.last_sync_status && status.last_sync_status !== 'ok' ? ` (${status.last_sync_status})` : ''}.
          </p>
        ) : (
          <p className="text-xs text-on-surface-variant">
            Not connected. CogniSync works without wearables using your logged sleep, study sessions and quizzes.
            {google ? ` ${google.label}: ${google.note}` : ''}
          </p>
        )}
        {message && <p className="text-xs" role="status">{message}</p>}
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
          {status.connected ? (
            <>
              {!isPush && (
                <button type="button" className="secondary-button" disabled={busy}
                  onClick={() => run(() => syncHealth(14), (d) => `Synced ${d.records_returned} days (${d.inserted} new, ${d.updated} updated).`)}>
                  {busy ? 'Working…' : 'Sync last 14 days'}
                </button>
              )}
              <button type="button" className="secondary-button" disabled={busy} onClick={onDisconnect}>
                Disconnect &amp; delete imported data
              </button>
            </>
          ) : (
            <>
              {healthConnect?.available && (
                <button type="button" className="secondary-button" disabled={busy}
                  onClick={() => run(() => connectHealth('health_connect'), () => 'Health Connect enabled. Data will appear once the phone app sends it.')}>
                  Use Health Connect (Android)
                </button>
              )}
              {mock?.available && (
                <button type="button" className="secondary-button" disabled={busy}
                  onClick={() => run(() => connectHealth('mock'), () => 'Demo wearable connected. Run a sync to import data.')}>
                  Connect demo wearable
                </button>
              )}
            </>
          )}
        </div>
      </div>
      <span className={status.connected ? 'cs-badge cs-badge-supported' : 'cs-badge cs-badge-muted'}>
        {status.connected ? (status.is_mock ? 'Demo data' : 'Connected') : 'Optional / Off'}
      </span>
    </div>
  );
}
