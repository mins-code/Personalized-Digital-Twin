import { useCallback, useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import NoiseOverlay from '../components/NoiseOverlay';
import LoadingSpinner from '../components/LoadingSpinner';
import {
  addCommuteRecord,
  deleteCommuteRecord,
  estimateCommuteRoute,
  geocodeLocation,
  getCommuteLocations,
  getCommuteRecords,
  saveCommuteLocations,
  updateCommuteRecord,
} from '../api';

const DEFAULT_CENTER = [20.5937, 78.9629]; // Neutral fallback until pinned
const DEFAULT_ZOOM = 5;

function makePinIcon(letter, variant) {
  return L.divIcon({
    className: '',
    html: `<div class="commute-pin commute-pin-${variant}">${letter}</div>`,
    iconSize: [30, 30],
    iconAnchor: [15, 15],
  });
}

function todayIso() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export default function CommutePage() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  // Location & consent state (opt-in OFF by default per PRD FR-COM-01)
  const [homeLocation, setHomeLocation] = useState('');
  const [homeLat, setHomeLat] = useState(null);
  const [homeLng, setHomeLng] = useState(null);
  const [collegeLocation, setCollegeLocation] = useState('');
  const [collegeLat, setCollegeLat] = useState(null);
  const [collegeLng, setCollegeLng] = useState(null);
  const [optIn, setOptIn] = useState(false);
  const [paused, setPaused] = useState(false);
  const [providerInfo, setProviderInfo] = useState(null);
  const [savingLocations, setSavingLocations] = useState(false);

  // Map pin mode & geocoding search
  const [pinMode, setPinMode] = useState('home'); // 'home' | 'college' | 'pan'
  const pinModeRef = useRef(pinMode);
  pinModeRef.current = pinMode;

  const [homeResults, setHomeResults] = useState([]);
  const [collegeResults, setCollegeResults] = useState([]);
  const [searchingTarget, setSearchingTarget] = useState('');

  // Route estimate
  const [direction, setDirection] = useState('home_to_college');
  const [estimating, setEstimating] = useState(false);
  const [estimate, setEstimate] = useState(null);

  // Manual commute record form
  const [tripDate, setTripDate] = useState(todayIso());
  const [expectedMin, setExpectedMin] = useState('');
  const [actualMin, setActualMin] = useState('');
  const [addingRecord, setAddingRecord] = useState(false);

  // History table & inline edit
  const [records, setRecords] = useState([]);
  const [editingId, setEditingId] = useState(null);
  const [editDraft, setEditDraft] = useState({});
  const [copiedWebhook, setCopiedWebhook] = useState(false);

  // Leaflet refs
  const mapContainerRef = useRef(null);
  const mapInstanceRef = useRef(null);
  const homeMarkerRef = useRef(null);
  const collegeMarkerRef = useRef(null);
  const routeLineRef = useRef(null);

  const loadData = useCallback(async () => {
    try {
      const [locRes, recRes] = await Promise.all([
        getCommuteLocations().catch(() => ({ data: {} })),
        getCommuteRecords().catch(() => ({ data: { records: [] } })),
      ]);
      const loc = locRes.data || {};
      setHomeLocation(loc.home_location || '');
      setHomeLat(loc.home_lat != null ? Number(loc.home_lat) : null);
      setHomeLng(loc.home_lng != null ? Number(loc.home_lng) : null);
      setCollegeLocation(loc.college_location || '');
      setCollegeLat(loc.college_lat != null ? Number(loc.college_lat) : null);
      setCollegeLng(loc.college_lng != null ? Number(loc.college_lng) : null);
      setOptIn(Boolean(loc.commute_tracking_opt_in));
      setPaused(Boolean(loc.commute_paused));
      setProviderInfo(loc.provider_info || null);

      const list = recRes.data?.records || recRes.data?.commute_records || [];
      setRecords(Array.isArray(list) ? list : []);
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not load commute data.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // Initialize Leaflet map once loading finishes
  useEffect(() => {
    if (loading || !mapContainerRef.current || mapInstanceRef.current) return;

    const map = L.map(mapContainerRef.current, {
      center: DEFAULT_CENTER,
      zoom: DEFAULT_ZOOM,
      scrollWheelZoom: true,
    });

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 19,
    }).addTo(map);

    map.on('click', (e) => {
      const mode = pinModeRef.current;
      if (mode === 'pan') return;
      const lat = Number(e.latlng.lat.toFixed(6));
      const lng = Number(e.latlng.lng.toFixed(6));
      if (mode === 'home') {
        setHomeLat(lat);
        setHomeLng(lng);
        setHomeLocation((cur) => cur || `Pinned Home (${lat.toFixed(4)}, ${lng.toFixed(4)})`);
      } else if (mode === 'college') {
        setCollegeLat(lat);
        setCollegeLng(lng);
        setCollegeLocation((cur) => cur || `Pinned College (${lat.toFixed(4)}, ${lng.toFixed(4)})`);
      }
    });

    mapInstanceRef.current = map;

    return () => {
      map.remove();
      mapInstanceRef.current = null;
      homeMarkerRef.current = null;
      collegeMarkerRef.current = null;
      routeLineRef.current = null;
    };
  }, [loading]);

  // Sync markers and polyline with coordinates
  useEffect(() => {
    const map = mapInstanceRef.current;
    if (!map) return;

    if (homeLat != null && homeLng != null) {
      if (!homeMarkerRef.current) {
        homeMarkerRef.current = L.marker([homeLat, homeLng], { icon: makePinIcon('H', 'home') })
          .addTo(map)
          .bindPopup('Home');
      } else {
        homeMarkerRef.current.setLatLng([homeLat, homeLng]);
      }
    } else if (homeMarkerRef.current) {
      map.removeLayer(homeMarkerRef.current);
      homeMarkerRef.current = null;
    }

    if (collegeLat != null && collegeLng != null) {
      if (!collegeMarkerRef.current) {
        collegeMarkerRef.current = L.marker([collegeLat, collegeLng], { icon: makePinIcon('C', 'college') })
          .addTo(map)
          .bindPopup('College');
      } else {
        collegeMarkerRef.current.setLatLng([collegeLat, collegeLng]);
      }
    } else if (collegeMarkerRef.current) {
      map.removeLayer(collegeMarkerRef.current);
      collegeMarkerRef.current = null;
    }

    if (routeLineRef.current) {
      map.removeLayer(routeLineRef.current);
      routeLineRef.current = null;
    }

    if (homeLat != null && homeLng != null && collegeLat != null && collegeLng != null) {
      routeLineRef.current = L.polyline(
        [[homeLat, homeLng], [collegeLat, collegeLng]],
        { color: '#c8d69b', weight: 3, dashArray: '6 6', opacity: 0.85 }
      ).addTo(map);
      map.fitBounds(routeLineRef.current.getBounds(), { padding: [44, 44], maxZoom: 14 });
    } else if (homeLat != null && homeLng != null) {
      map.setView([homeLat, homeLng], 13);
    } else if (collegeLat != null && collegeLng != null) {
      map.setView([collegeLat, collegeLng], 13);
    }
  }, [homeLat, homeLng, collegeLat, collegeLng, loading]);

  const handleGeocode = async (target) => {
    const query = target === 'home' ? homeLocation.trim() : collegeLocation.trim();
    if (!query) return;
    setSearchingTarget(target);
    setError('');
    try {
      const res = await geocodeLocation(query);
      const results = res.data?.results || [];
      if (target === 'home') {
        setHomeResults(results);
      } else {
        setCollegeResults(results);
      }
      if (!results.length) {
        setError(`No map results found for "${query}". Try a broader address or click directly on the map.`);
      }
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not search location right now.');
    } finally {
      setSearchingTarget('');
    }
  };

  const selectCandidate = (target, item) => {
    if (target === 'home') {
      setHomeLocation(item.label);
      setHomeLat(Number(item.lat));
      setHomeLng(Number(item.lng));
      setHomeResults([]);
    } else {
      setCollegeLocation(item.label);
      setCollegeLat(Number(item.lat));
      setCollegeLng(Number(item.lng));
      setCollegeResults([]);
    }
  };

  const handleSaveLocations = async () => {
    setSavingLocations(true);
    setError('');
    setSuccess('');
    try {
      const res = await saveCommuteLocations({
        home_location: homeLocation.trim(),
        home_lat: homeLat,
        home_lng: homeLng,
        college_location: collegeLocation.trim(),
        college_lat: collegeLat,
        college_lng: collegeLng,
        commute_tracking_opt_in: optIn,
        commute_paused: paused,
      });
      if (res.data?.provider_info) setProviderInfo(res.data.provider_info);
      setSuccess('Commute locations and privacy controls saved.');
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not save commute locations.');
    } finally {
      setSavingLocations(false);
    }
  };

  const handleEstimateRoute = async () => {
    if (homeLat == null || homeLng == null || collegeLat == null || collegeLng == null) {
      setError('Pin or search both Home and College locations first.');
      return;
    }
    setEstimating(true);
    setError('');
    setSuccess('');
    try {
      const isToCollege = direction === 'home_to_college';
      const res = await estimateCommuteRoute({
        direction,
        origin_lat: isToCollege ? homeLat : collegeLat,
        origin_lng: isToCollege ? homeLng : collegeLng,
        dest_lat: isToCollege ? collegeLat : homeLat,
        dest_lng: isToCollege ? collegeLng : homeLng,
      });
      setEstimate(res.data);
      if (res.data?.expected_duration_min != null) {
        setExpectedMin(String(Math.round(res.data.expected_duration_min)));
      }
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not estimate route duration.');
    } finally {
      setEstimating(false);
    }
  };

  const handleAddRecord = async (e) => {
    e.preventDefault();
    if (!expectedMin || !actualMin) {
      setError('Enter both expected and actual commute duration in minutes.');
      return;
    }
    setAddingRecord(true);
    setError('');
    setSuccess('');
    try {
      await addCommuteRecord({
        direction,
        trip_date: tripDate || todayIso(),
        expected_duration_min: Number(expectedMin),
        actual_duration_min: Number(actualMin),
      });
      setActualMin('');
      setSuccess('Commute trip logged.');
      const recRes = await getCommuteRecords();
      setRecords(recRes.data?.records || recRes.data?.commute_records || []);
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not add commute record.');
    } finally {
      setAddingRecord(false);
    }
  };

  const startEdit = (rec) => {
    setEditingId(rec.id);
    setEditDraft({
      direction: rec.direction || 'home_to_college',
      trip_date: rec.trip_date || '',
      expected_duration_min: rec.expected_duration_min ?? '',
      actual_duration_min: rec.actual_duration_min ?? '',
    });
  };

  const saveEdit = async (id) => {
    setError('');
    setSuccess('');
    try {
      await updateCommuteRecord(id, {
        direction: editDraft.direction,
        trip_date: editDraft.trip_date,
        expected_duration_min: Number(editDraft.expected_duration_min),
        actual_duration_min: Number(editDraft.actual_duration_min),
      });
      setEditingId(null);
      setSuccess('Commute record updated.');
      const recRes = await getCommuteRecords();
      setRecords(recRes.data?.records || recRes.data?.commute_records || []);
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not update commute record.');
    }
  };

  const handleDeleteRecord = async (id) => {
    setError('');
    setSuccess('');
    try {
      await deleteCommuteRecord(id);
      setRecords((prev) => prev.filter((r) => r.id !== id));
      setSuccess('Commute record deleted.');
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not delete commute record.');
    }
  };

  const webhookPayload = JSON.stringify(
    {
      direction: 'home_to_college',
      departure_time: '2026-04-10T08:05:00Z',
      arrival_time: '2026-04-10T08:47:00Z',
      actual_duration_min: 42,
      confidence: 0.92,
      idempotency_key: 'trip-2026-04-10-am',
    },
    null,
    2
  );

  const handleCopyWebhook = () => {
    if (navigator.clipboard) {
      navigator.clipboard.writeText(webhookPayload).then(() => {
        setCopiedWebhook(true);
        setTimeout(() => setCopiedWebhook(false), 2000);
      }).catch(() => {});
    }
  };

  if (loading) {
    return (
      <div className="page-container ambient-bg">
        <NoiseOverlay />
        <main className="page-main">
          <LoadingSpinner message="Loading commute planner…" />
        </main>
      </div>
    );
  }

  return (
    <div className="page-container ambient-bg">
      <NoiseOverlay />
      <main className="page-main" style={{ display: 'grid', gap: '1.75rem' }}>
        <header>
          <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>
            COMMUTE CONTEXT &amp; ROUTING
          </p>
          <h1 style={{ marginTop: '0.35rem' }}>Commute planner &amp; history</h1>
          <p style={{ marginTop: '0.5rem' }}>
            Pin Home and College on OpenStreetMap to estimate expected travel time, track delays, and optionally accept privacy-preserving geofence events.
          </p>
        </header>

        {error && <p className="msg-error" style={{ marginTop: 0 }}>{error}</p>}
        {success && <p className="msg-success" style={{ marginTop: 0 }}>{success}</p>}

        {/* Map + Location & Consent Controls */}
        <div className="grid-12">
          <section className="glass-panel card col-7" style={{ display: 'grid', gap: '1rem', alignContent: 'start' }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '0.6rem' }}>
              <div>
                <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>OPENSTREETMAP PINBOARD</p>
                <h2 style={{ fontSize: '1.35rem', marginTop: '0.15rem' }}>Interactive route map</h2>
              </div>
              <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
                {[
                  { key: 'home', label: 'Click map → Pin Home' },
                  { key: 'college', label: 'Click map → Pin College' },
                  { key: 'pan', label: 'Pan only' },
                ].map((m) => (
                  <button
                    key={m.key}
                    type="button"
                    className={pinMode === m.key ? 'glow-button' : 'secondary-button'}
                    style={{ minHeight: '34px', padding: '0.35rem 0.7rem', fontSize: '0.78rem' }}
                    onClick={() => setPinMode(m.key)}
                  >
                    {m.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="commute-map-wrap" ref={mapContainerRef} aria-label="Commute OpenStreetMap" />

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', justifyContent: 'space-between', alignItems: 'center' }}>
              <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                <span className="cs-badge cs-badge-supported">
                  H: {homeLat != null && homeLng != null ? `${homeLat.toFixed(4)}, ${homeLng.toFixed(4)}` : 'Not pinned'}
                </span>
                <span className="cs-badge cs-badge-insufficient">
                  C: {collegeLat != null && collegeLng != null ? `${collegeLat.toFixed(4)}, ${collegeLng.toFixed(4)}` : 'Not pinned'}
                </span>
              </div>
              {providerInfo && (
                <span className="cs-badge cs-badge-muted">
                  Routing: {String(providerInfo.provider || 'osrm').toUpperCase()}
                  {providerInfo.traffic_aware ? ' · Live traffic' : ' · Zero-key free-flow'}
                </span>
              )}
            </div>
          </section>

          <section className="glass-panel card col-5" style={{ display: 'grid', gap: '1rem', alignContent: 'start' }}>
            <div>
              <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>LOCATIONS &amp; PRIVACY</p>
              <h2 style={{ fontSize: '1.35rem', marginTop: '0.15rem' }}>Home, college &amp; consent</h2>
            </div>

            {/* Home search */}
            <div style={{ display: 'grid', gap: '0.45rem' }}>
              <label className="label-sm" htmlFor="home-location-input">Home address or landmark</label>
              <div style={{ display: 'flex', gap: '0.5rem' }}>
                <input
                  id="home-location-input"
                  className="ghost-input"
                  value={homeLocation}
                  onChange={(e) => setHomeLocation(e.target.value)}
                  placeholder="Search home address…"
                />
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => handleGeocode('home')}
                  disabled={searchingTarget === 'home'}
                >
                  {searchingTarget === 'home' ? '…' : 'Search'}
                </button>
              </div>
              {homeResults.length > 0 && (
                <div style={{ display: 'grid', gap: '0.3rem', maxHeight: '140px', overflowY: 'auto' }}>
                  {homeResults.map((item, idx) => (
                    <button
                      key={idx}
                      type="button"
                      className="secondary-button"
                      style={{ justifyContent: 'flex-start', textAlign: 'left', fontSize: '0.78rem' }}
                      onClick={() => selectCandidate('home', item)}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* College search */}
            <div style={{ display: 'grid', gap: '0.45rem' }}>
              <label className="label-sm" htmlFor="college-location-input">College / campus address</label>
              <div style={{ display: 'flex', gap: '0.5rem' }}>
                <input
                  id="college-location-input"
                  className="ghost-input"
                  value={collegeLocation}
                  onChange={(e) => setCollegeLocation(e.target.value)}
                  placeholder="Search campus address…"
                />
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => handleGeocode('college')}
                  disabled={searchingTarget === 'college'}
                >
                  {searchingTarget === 'college' ? '…' : 'Search'}
                </button>
              </div>
              {collegeResults.length > 0 && (
                <div style={{ display: 'grid', gap: '0.3rem', maxHeight: '140px', overflowY: 'auto' }}>
                  {collegeResults.map((item, idx) => (
                    <button
                      key={idx}
                      type="button"
                      className="secondary-button"
                      style={{ justifyContent: 'flex-start', textAlign: 'left', fontSize: '0.78rem' }}
                      onClick={() => selectCandidate('college', item)}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Consent toggles */}
            <div className="toggle-row">
              <div>
                <strong style={{ fontSize: '0.88rem', color: 'var(--primary)' }}>Commute tracking opt-in</strong>
                <p className="text-xs text-on-surface-variant">
                  Off by default. Enables route baselines and webhook trip capture (no raw GPS traces stored).
                </p>
              </div>
              <label className="toggle-switch">
                <input
                  type="checkbox"
                  checked={optIn}
                  onChange={(e) => setOptIn(e.target.checked)}
                />
                <span className="toggle-slider" />
              </label>
            </div>

            <div className="toggle-row">
              <div>
                <strong style={{ fontSize: '0.88rem', color: 'var(--primary)' }}>Pause automatic tracking</strong>
                <p className="text-xs text-on-surface-variant">
                  Temporarily reject incoming geofence webhook trips without deleting saved places.
                </p>
              </div>
              <label className="toggle-switch">
                <input
                  type="checkbox"
                  checked={paused}
                  onChange={(e) => setPaused(e.target.checked)}
                />
                <span className="toggle-slider" />
              </label>
            </div>

            <button
              type="button"
              className="glow-button w-full"
              onClick={handleSaveLocations}
              disabled={savingLocations}
            >
              {savingLocations ? 'Saving…' : 'Save locations & privacy settings'}
            </button>
          </section>
        </div>

        {/* Route Estimation + Manual Commute Entry */}
        <div className="grid-12">
          <section className="glass-panel card col-5" style={{ display: 'grid', gap: '1rem', alignContent: 'start' }}>
            <div>
              <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>EXPECTED ROUTE BASELINE</p>
              <h2 style={{ fontSize: '1.35rem', marginTop: '0.15rem' }}>Estimate travel time</h2>
            </div>

            <div>
              <label className="label-sm" htmlFor="estimate-direction" style={{ marginBottom: '0.35rem' }}>Direction</label>
              <select
                id="estimate-direction"
                className="ghost-select"
                value={direction}
                onChange={(e) => setDirection(e.target.value)}
              >
                <option value="home_to_college">Home → College</option>
                <option value="college_to_home">College → Home</option>
              </select>
            </div>

            <button
              type="button"
              className="secondary-button w-full"
              onClick={handleEstimateRoute}
              disabled={estimating}
            >
              {estimating ? 'Calculating route…' : 'Estimate expected route'}
            </button>

            {estimate && (
              <div
                style={{
                  padding: '1rem',
                  borderRadius: '0.9rem',
                  background: 'rgba(13, 17, 13, 0.55)',
                  border: '1px solid rgba(201, 214, 155, 0.18)',
                  display: 'grid',
                  gap: '0.55rem',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: '0.5rem' }}>
                  <span style={{ fontSize: '2rem', fontFamily: 'DM Serif Display, serif', color: 'var(--secondary-fixed)' }}>
                    {Math.round(estimate.expected_duration_min)} min
                  </span>
                  <span className="text-sm text-on-surface-variant">
                    {estimate.distance_km != null ? `${Number(estimate.distance_km).toFixed(1)} km` : ''}
                  </span>
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.45rem' }}>
                  <span className="cs-badge cs-badge-muted">
                    Provider: {String(estimate.provider || 'osrm').toUpperCase()}
                  </span>
                  <span className={estimate.traffic_aware ? 'cs-badge cs-badge-supported' : 'cs-badge cs-badge-insufficient'}>
                    {estimate.traffic_aware ? 'Live traffic' : 'Free-flow ETA'}
                  </span>
                </div>
                {estimate.disclaimer && (
                  <p className="text-xs text-on-surface-variant">{estimate.disclaimer}</p>
                )}
              </div>
            )}
          </section>

          <section className="glass-panel card col-7" style={{ display: 'grid', gap: '1rem', alignContent: 'start' }}>
            <div>
              <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>MANUAL TRIP LOG</p>
              <h2 style={{ fontSize: '1.35rem', marginTop: '0.15rem' }}>Log a commute trip</h2>
            </div>

            <form onSubmit={handleAddRecord} style={{ display: 'grid', gap: '1rem' }}>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: '0.85rem' }}>
                <div>
                  <label className="label-sm" htmlFor="trip-direction" style={{ marginBottom: '0.35rem' }}>Direction</label>
                  <select
                    id="trip-direction"
                    className="ghost-select"
                    value={direction}
                    onChange={(e) => setDirection(e.target.value)}
                  >
                    <option value="home_to_college">Home → College</option>
                    <option value="college_to_home">College → Home</option>
                  </select>
                </div>
                <div>
                  <label className="label-sm" htmlFor="trip-date" style={{ marginBottom: '0.35rem' }}>Trip date</label>
                  <input
                    id="trip-date"
                    type="date"
                    className="ghost-input"
                    value={tripDate}
                    onChange={(e) => setTripDate(e.target.value)}
                  />
                </div>
                <div>
                  <label className="label-sm" htmlFor="trip-expected" style={{ marginBottom: '0.35rem' }}>Expected (min)</label>
                  <input
                    id="trip-expected"
                    type="number"
                    min="1"
                    max="360"
                    className="ghost-input"
                    value={expectedMin}
                    onChange={(e) => setExpectedMin(e.target.value)}
                    placeholder="Auto-filled from estimate"
                  />
                </div>
                <div>
                  <label className="label-sm" htmlFor="trip-actual" style={{ marginBottom: '0.35rem' }}>Actual (min)</label>
                  <input
                    id="trip-actual"
                    type="number"
                    min="1"
                    max="360"
                    className="ghost-input"
                    value={actualMin}
                    onChange={(e) => setActualMin(e.target.value)}
                    placeholder="e.g. 42"
                  />
                </div>
              </div>

              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <button type="submit" className="glow-button" disabled={addingRecord}>
                  {addingRecord ? 'Saving trip…' : 'Log commute record'}
                </button>
              </div>
            </form>
          </section>
        </div>

        {/* Commute History Table */}
        <section className="glass-panel card" style={{ display: 'grid', gap: '1rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
            <div>
              <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>RECORDED TRIPS</p>
              <h2 style={{ fontSize: '1.35rem', marginTop: '0.15rem' }}>Commute history ({records.length})</h2>
            </div>
          </div>

          {records.length === 0 ? (
            <p className="text-sm text-on-surface-variant">
              No commute records logged yet. Estimate your route above and log a trip to feed commute fatigue context into the digital twin.
            </p>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Direction</th>
                    <th>Expected</th>
                    <th>Actual</th>
                    <th>Deviation</th>
                    <th>Source</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {records.map((rec) => {
                    const isEditing = editingId === rec.id;
                    const dev = rec.deviation_min != null
                      ? Number(rec.deviation_min)
                      : Number(rec.actual_duration_min || 0) - Number(rec.expected_duration_min || 0);

                    return (
                      <tr key={rec.id}>
                        <td>
                          {isEditing ? (
                            <input
                              type="date"
                              className="ghost-input"
                              value={editDraft.trip_date}
                              onChange={(e) => setEditDraft((d) => ({ ...d, trip_date: e.target.value }))}
                            />
                          ) : (
                            rec.trip_date || (rec.created_at ? String(rec.created_at).slice(0, 10) : '—')
                          )}
                        </td>
                        <td>
                          {isEditing ? (
                            <select
                              className="ghost-select"
                              value={editDraft.direction}
                              onChange={(e) => setEditDraft((d) => ({ ...d, direction: e.target.value }))}
                            >
                              <option value="home_to_college">Home → College</option>
                              <option value="college_to_home">College → Home</option>
                            </select>
                          ) : (
                            rec.direction === 'college_to_home' ? 'College → Home' : 'Home → College'
                          )}
                        </td>
                        <td>
                          {isEditing ? (
                            <input
                              type="number"
                              min="1"
                              max="360"
                              className="ghost-input"
                              value={editDraft.expected_duration_min}
                              onChange={(e) => setEditDraft((d) => ({ ...d, expected_duration_min: e.target.value }))}
                            />
                          ) : (
                            `${Math.round(rec.expected_duration_min ?? 0)} min`
                          )}
                        </td>
                        <td>
                          {isEditing ? (
                            <input
                              type="number"
                              min="1"
                              max="360"
                              className="ghost-input"
                              value={editDraft.actual_duration_min}
                              onChange={(e) => setEditDraft((d) => ({ ...d, actual_duration_min: e.target.value }))}
                            />
                          ) : (
                            `${Math.round(rec.actual_duration_min ?? 0)} min`
                          )}
                        </td>
                        <td>
                          <span className={dev > 5 ? 'cs-badge cs-badge-contradicted' : 'cs-badge cs-badge-supported'}>
                            {dev >= 0 ? `+${Math.round(dev)}` : Math.round(dev)} min
                          </span>
                        </td>
                        <td>
                          <span className="cs-badge cs-badge-muted">
                            {rec.provider || 'manual'}
                          </span>
                        </td>
                        <td>
                          <div style={{ display: 'flex', gap: '0.4rem' }}>
                            {isEditing ? (
                              <>
                                <button type="button" className="glow-button" onClick={() => saveEdit(rec.id)}>
                                  Save
                                </button>
                                <button type="button" className="secondary-button" onClick={() => setEditingId(null)}>
                                  Cancel
                                </button>
                              </>
                            ) : (
                              <>
                                <button type="button" className="secondary-button" onClick={() => startEdit(rec)}>
                                  Edit
                                </button>
                                <button type="button" className="danger-button" onClick={() => handleDeleteRecord(rec.id)}>
                                  Delete
                                </button>
                              </>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Collapsible Android Geofence Webhook Guide */}
        <section className="glass-panel card">
          <details>
            <summary style={{ fontFamily: 'DM Serif Display, serif', fontSize: '1.25rem', color: 'var(--primary)' }}>
              Automatic Android Geofence Webhook (MacroDroid / OwnTracks / Companion App)
            </summary>
            <div style={{ marginTop: '1rem', display: 'grid', gap: '0.85rem' }}>
              <p className="text-sm text-on-surface-variant">
                Enable <strong>Commute tracking opt-in</strong> above (and keep tracking unpaused) to allow an authenticated Android automation tool (such as MacroDroid or OwnTracks) to post derived trip durations when you leave Home and arrive at College. Raw GPS breadcrumb traces are never sent or stored.
              </p>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
                <span className="cs-badge cs-badge-muted">POST /api/commute/event (Content-Type: application/json)</span>
                <button type="button" className="secondary-button" onClick={handleCopyWebhook}>
                  {copiedWebhook ? 'Copied JSON!' : 'Copy sample JSON'}
                </button>
              </div>
              <pre className="code-block">{webhookPayload}</pre>
              <p className="text-xs text-on-surface-variant">
                Tip: Include a unique <code>idempotency_key</code> per trip so retries never create duplicate commute rows. If <code>expected_duration_min</code> is omitted, CogniSync automatically computes the route baseline from your saved Home and College pins.
              </p>
            </div>
          </details>
        </section>
      </main>
    </div>
  );
}
