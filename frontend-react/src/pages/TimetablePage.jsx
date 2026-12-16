import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  addAcademicEvent, addScheduleEvent, confirmAcademicSchedule, deleteAcademicEvent,
  deleteAcademicSchedule, getAcademicSchedules, updateAcademicEvent,
  updateAcademicSchedule, uploadSchedulePDF,
} from '../api';
import NoiseOverlay from '../components/NoiseOverlay';
import PendingTasksPanel from '../components/PendingTasksPanel';

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const EVENT_TYPES = [
  ['class', 'Class'], ['internal_assessment', 'Internal assessment'], ['semester_exam', 'Semester exam'],
  ['assignment_deadline', 'Assignment deadline'], ['project_deadline', 'Project deadline'],
  ['holiday', 'Holiday'], ['other', 'Other academic event'],
];
const emptyEvent = { title: '', subject: '', event_type: 'class', day_of_week: '0', event_date: '', start_time: '', end_time: '' };

function PeriodEditor({ event, onChange, onSave, onDelete, saving }) {
  return <tr>
    <td><input className="ghost-input" value={event.title || ''} onChange={e => onChange('title', e.target.value)} aria-label="Event or course name" /></td>
    <td><input className="ghost-input" value={event.subject || ''} onChange={e => onChange('subject', e.target.value)} aria-label="Subject" /></td>
    <td>{event.event_type === 'class'
      ? <select className="ghost-select" aria-label="Day of week" value={event.day_of_week ?? ''} onChange={e => onChange('day_of_week', e.target.value)}><option value="">Choose day</option>{DAYS.map((day, index) => <option key={day} value={index}>{day}</option>)}</select>
      : <input className="ghost-input" type="date" value={event.event_date || ''} onChange={e => onChange('event_date', e.target.value)} aria-label="Event date" />}</td>
    <td><select className="ghost-select" aria-label="Event type" value={event.event_type || 'class'} onChange={e => onChange('event_type', e.target.value)}>{EVENT_TYPES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></td>
    <td><input className="ghost-input" type="time" value={event.start_time || ''} onChange={e => onChange('start_time', e.target.value)} aria-label="Start time" /></td>
    <td><input className="ghost-input" type="time" value={event.end_time || ''} onChange={e => onChange('end_time', e.target.value)} aria-label="End time" /></td>
    <td><span title={event.extraction_notes || ''} style={{ color: (event.extraction_confidence ?? 1) < .65 ? '#fbbf24' : 'var(--text-muted)', fontSize: '.72rem' }}>
      {event.extraction_confidence == null ? 'Manual' : `${Math.round(event.extraction_confidence * 100)}%`}
    </span></td>
    <td style={{ whiteSpace: 'nowrap' }}>
      <button type="button" className="secondary-button" disabled={saving} onClick={onSave}>{saving ? 'Saving…' : 'Save'}</button>{' '}
      <button type="button" className="secondary-button" disabled={saving} onClick={onDelete} aria-label={`Delete ${event.title || 'event'}`}>Delete</button>
    </td>
  </tr>;
}

export default function TimetablePage() {
  const [data, setData] = useState({ schedules: [], events: [] });
  const [selectedId, setSelectedId] = useState('');
  const [variant, setVariant] = useState('');
  const [file, setFile] = useState(null);
  const [category, setCategory] = useState('timetable');
  const [effectiveFrom, setEffectiveFrom] = useState('');
  const [effectiveTo, setEffectiveTo] = useState('');
  const [uploading, setUploading] = useState(false);
  const [draggingFile, setDraggingFile] = useState(false);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState({ type: '', text: '' });
  const [rowEdits, setRowEdits] = useState({});
  const [newEvent, setNewEvent] = useState(emptyEvent);

  const refresh = async (preferredId = selectedId) => {
    const response = await getAcademicSchedules();
    const next = response.data;
    setData(next);
    if (preferredId === '') {
      setSelectedId('');
      setVariant('default');
      setEffectiveFrom('');
      setEffectiveTo('');
      return next;
    }
    const current = preferredId != null
      ? next.schedules.find(item => String(item.id) === String(preferredId))
      : null;
    const chosen = current || next.schedules.find(item => item.is_active) || next.schedules[0];
    setSelectedId(chosen ? String(chosen.id) : '');
    if (chosen) {
      setVariant(chosen.active_variant || variant || chosen.variants?.[0] || 'default');
      setEffectiveFrom(chosen.effective_from || '');
      setEffectiveTo(chosen.effective_to || '');
    }
    return next;
  };

  useEffect(() => { refresh(null).catch(() => setMessage({ type: 'error', text: 'Could not load timetable records.' })); }, []);

  const selected = data.schedules.find(item => String(item.id) === String(selectedId));
  const selectedRows = (selected?.events || []).filter(row => (row.schedule_variant || 'default') === variant);
  const manualRows = (data.events || []).filter(row => row.schedule_id == null);
  const activeRows = selected ? selectedRows : manualRows;
  const weeklyRows = activeRows.filter(row => row.event_type === 'class' && row.day_of_week != null);
  const datedRows = activeRows.filter(row => row.event_type !== 'class' || row.event_date);
  const timeSlots = [...new Set(weeklyRows.filter(row => row.start_time && row.end_time).map(row => `${row.start_time}–${row.end_time}`))].sort();
  const needsActivation = Boolean(selected && (!selected.is_active || variant !== selected.active_variant));

  const reportError = error => error?.response?.data?.error || error?.message || 'The timetable change could not be saved.';
  const handleUpload = async event => {
    event.preventDefault();
    if (!file) { setMessage({ type: 'error', text: 'Choose a PDF or timetable image first.' }); return; }
    setUploading(true); setMessage({ type: '', text: '' });
    try {
      const response = await uploadSchedulePDF(file, category, { effective_from: effectiveFrom, effective_to: effectiveTo });
      await refresh(String(response.data.schedule_id));
      setMessage({ type: 'success', text: `${response.data.message}${response.data.warnings?.length ? ` Review notes: ${response.data.warnings.join(' ')}` : ''}` });
      setFile(null);
      event.target.reset();
    } catch (error) { setMessage({ type: 'error', text: reportError(error) }); }
    finally { setUploading(false); }
  };

  const changeRow = (id, field, value) => {
    const existing = activeRows.find(row => row.id === id);
    setRowEdits(current => ({ ...current, [id]: { ...(current[id] || existing), [field]: value } }));
  };
  const saveRow = async id => {
    const row = rowEdits[id] || activeRows.find(item => item.id === id);
    if (!row) return;
    setSaving(true); setMessage({ type: '', text: '' });
    try {
      await updateAcademicEvent(id, { ...row, day_of_week: row.day_of_week === '' || row.day_of_week == null ? null : Number(row.day_of_week) });
      setRowEdits(current => { const next = { ...current }; delete next[id]; return next; });
      await refresh(selectedId);
      setMessage({ type: 'success', text: 'Period saved. Workload and study availability use the updated schedule.' });
    } catch (error) { setMessage({ type: 'error', text: reportError(error) }); }
    finally { setSaving(false); }
  };
  const removeRow = async id => {
    setSaving(true);
    try { await deleteAcademicEvent(id); await refresh(selectedId); setMessage({ type: 'success', text: 'Period deleted.' }); }
    catch (error) { setMessage({ type: 'error', text: reportError(error) }); }
    finally { setSaving(false); }
  };
  const saveScheduleDates = async () => {
    if (!selected) return;
    setSaving(true);
    try {
      await updateAcademicSchedule(selected.id, { title: selected.title, effective_from: effectiveFrom, effective_to: effectiveTo });
      await refresh(selectedId);
      setMessage({ type: 'success', text: 'Effective dates saved.' });
    } catch (error) { setMessage({ type: 'error', text: reportError(error) }); }
    finally { setSaving(false); }
  };
  const activate = async () => {
    if (!selected) return;
    setSaving(true); setMessage({ type: '', text: '' });
    try {
      const response = await confirmAcademicSchedule(selected.id, variant);
      await refresh(selectedId);
      setMessage({ type: 'success', text: response.data.message });
    } catch (error) {
      const issues = error?.response?.data?.issues || [];
      setMessage({ type: 'error', text: `${reportError(error)}${issues.length ? ` ${issues.map(issue => `Row ${issue.row + 1}: ${issue.message}`).join(' ')}` : ''}` });
    } finally { setSaving(false); }
  };
  const removeSchedule = async () => {
    if (!selected) return;
    setSaving(true);
    try {
      await deleteAcademicSchedule(selected.id);
      setMessage({ type: 'success', text: 'Schedule removed.' });
      await refresh(null);
    } catch (error) { setMessage({ type: 'error', text: reportError(error) }); }
    finally { setSaving(false); }
  };
  const addPeriod = async event => {
    event.preventDefault();
    setSaving(true);
    try {
      if (selected) {
        await addScheduleEvent(selected.id, { ...newEvent, day_of_week: newEvent.day_of_week === '' ? null : Number(newEvent.day_of_week), variant });
        await refresh(selectedId);
      } else {
        await addAcademicEvent({ ...newEvent, day_of_week: newEvent.day_of_week === '' ? null : Number(newEvent.day_of_week) });
        await refresh('');
      }
      setNewEvent(emptyEvent);
      setMessage({ type: 'success', text: 'Academic period added.' });
    } catch (error) { setMessage({ type: 'error', text: reportError(error) }); }
    finally { setSaving(false); }
  };

  const activeTimetable = useMemo(
    () => data.schedules.find(item => item.is_active && item.category === 'timetable'),
    [data.schedules],
  );
  const activeCalendar = useMemo(
    () => data.schedules.find(item => item.is_active && item.category === 'calendar'),
    [data.schedules],
  );
  const activeSummaryParts = [
    activeTimetable ? `Timetable: ${activeTimetable.title}` : null,
    activeCalendar ? `Academic calendar: ${activeCalendar.title}` : null,
  ].filter(Boolean);

  return <div className="page-container ambient-bg">
    <NoiseOverlay />
    <main className="page-main" style={{ maxWidth: 1280 }}>
      <header style={{ marginBottom: '1.5rem' }}>
        <span className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>ACADEMIC SCHEDULES · PRD 6.3–6.4</span>
        <h1 className="newsreader" style={{ fontSize: '2.2rem', margin: '.4rem 0' }}>Timetable & Calendar</h1>
        <p style={{ color: 'var(--on-surface-variant)' }}>Upload a weekly timetable or academic calendar as a PDF or image. Extraction creates drafts; confirm the correct section before it affects workload or recommendations.</p>
      </header>

      <section className="glass-panel" style={{ padding: '1.25rem', marginBottom: '1.25rem' }}>
        <form onSubmit={handleUpload} onDragOver={event => { event.preventDefault(); setDraggingFile(true); }}
          onDragLeave={event => { if (!event.currentTarget.contains(event.relatedTarget)) setDraggingFile(false); }}
          onDrop={event => { event.preventDefault(); setDraggingFile(false); setFile(event.dataTransfer.files?.[0] || null); }}
          style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '.8rem', alignItems: 'end', padding: draggingFile ? '.75rem' : 0, outline: draggingFile ? '1px dashed var(--tertiary-fixed)' : 'none', borderRadius: 8 }}>
          <label className="label-sm">Document type
            <select className="ghost-select" value={category} onChange={e => { setCategory(e.target.value); setNewEvent(current => ({ ...current, event_type: e.target.value === 'calendar' ? 'other' : 'class' })); }} style={{ display: 'block', marginTop: '.35rem' }}>
              <option value="timetable">Weekly timetable</option><option value="calendar">Academic calendar</option>
            </select>
          </label>
          <label className="label-sm">PDF or image
            <input className="ghost-input" style={{ display: 'block', marginTop: '.35rem' }} type="file" accept=".pdf,.png,.jpg,.jpeg,.webp,application/pdf,image/png,image/jpeg,image/webp" onChange={e => setFile(e.target.files?.[0] || null)} />
          </label>
          <label className="label-sm">Effective from (optional)
            <input className="ghost-input" style={{ display: 'block', marginTop: '.35rem' }} type="date" value={effectiveFrom} onChange={e => setEffectiveFrom(e.target.value)} />
          </label>
          <label className="label-sm">Effective through (optional)
            <input className="ghost-input" style={{ display: 'block', marginTop: '.35rem' }} type="date" value={effectiveTo} onChange={e => setEffectiveTo(e.target.value)} />
          </label>
          <button className="glow-button" type="submit" disabled={uploading || !file}>{uploading ? 'Reading tables and text…' : 'Upload & extract drafts'}</button>
        </form>
        <p style={{ color: 'var(--text-muted)', fontSize: '.73rem', margin: '.45rem 0 0' }}>Drop a timetable or calendar file here, or use Choose File. Accepted formats: PDF, PNG, JPG/JPEG, WEBP.{file ? ` Selected: ${file.name}` : ''}</p>
        {uploading && <p aria-live="polite" style={{ color: 'var(--text-muted)', fontSize: '.78rem', marginBottom: 0 }}>Gemini Vision is reading table lines, merged time cells, course-code legends and scanned pages. Review every extracted row before confirming.</p>}
      </section>
      {message.text && <p role="status" className={message.type === 'error' ? 'msg-error' : 'msg-success'}>{message.text}</p>}

      <section className="glass-panel" style={{ padding: '1.25rem', marginBottom: '1.25rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
          <div>
            <span className="label-sm">SAVED SCHEDULE SOURCES</span>
            <p style={{ color: 'var(--text-muted)', fontSize: '.8rem', margin: '.35rem 0 0' }}>
              {activeSummaryParts.length
                ? `Active — ${activeSummaryParts.join(' · ')}`
                : 'No confirmed schedule. Drafts do not affect workload.'}
            </p>
          </div>
          <select className="ghost-select" aria-label="Schedule to review" value={selectedId} onChange={event => {
            const next = data.schedules.find(item => String(item.id) === event.target.value);
            if (next) {
              setCategory(next.category);
              setNewEvent(current => ({ ...current, event_type: next.category === 'calendar' ? 'other' : 'class' }));
            }
            setSelectedId(event.target.value); setVariant(next?.active_variant || next?.variants?.[0] || 'default');
            setEffectiveFrom(next?.effective_from || ''); setEffectiveTo(next?.effective_to || '');
          }}>
            <option value="">Manual events only ({manualRows.length})</option>{data.schedules.map(item => <option key={item.id} value={item.id}>{item.title} · {item.category}{item.is_active ? ' · Active' : ' · Draft/archive'}</option>)}
          </select>
        </div>
        {selected && <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '.75rem', marginTop: '1rem', alignItems: 'end' }}>
          <div><span className="label-sm">Source</span><p style={{ fontSize: '.78rem', overflowWrap: 'anywhere' }}>{selected.filename}</p></div>
          <label className="label-sm">Effective from<input className="ghost-input" type="date" value={effectiveFrom || selected.effective_from || ''} onChange={e => setEffectiveFrom(e.target.value)} /></label>
          <label className="label-sm">Effective through<input className="ghost-input" type="date" value={effectiveTo || selected.effective_to || ''} onChange={e => setEffectiveTo(e.target.value)} /></label>
          <button type="button" className="secondary-button" onClick={saveScheduleDates} disabled={saving}>Save schedule dates</button>
          <button type="button" className="secondary-button" onClick={removeSchedule} disabled={saving}>Remove source</button>
        </div>}
      </section>

      {selected ? <section className="glass-panel" style={{ padding: '1.25rem', marginBottom: '1.25rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'end', flexWrap: 'wrap', gap: '.75rem' }}>
          <div><span className="label-sm">{selected.is_active ? 'CONFIRMED SCHEDULE' : 'REVIEW EXTRACTED DRAFT'}</span><h2 className="newsreader" style={{ fontSize: '1.45rem', margin: '.35rem 0' }}>{selected.title}</h2></div>
          <div style={{ display: 'flex', gap: '.6rem', alignItems: 'end', flexWrap: 'wrap' }}>
            {selected.variants?.length > 1 || selected.variants?.[0] !== 'default' ? <label className="label-sm">Section / classroom variant
              <select className="ghost-select" value={variant} onChange={e => setVariant(e.target.value)}>{selected.variants.map(value => <option key={value} value={value}>{value}</option>)}</select>
            </label> : null}
            {needsActivation && <button type="button" className="glow-button" onClick={activate} disabled={saving}>{selected.is_active ? 'Replace active variant' : 'Confirm selected variant'}</button>}
          </div>
        </div>
        {selected.category === 'timetable' && <>
          <div style={{ overflowX: 'auto', marginTop: '1rem' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 760 }}>
              <thead><tr><th style={thStyle}>Day</th>{timeSlots.map(slot => <th key={slot} style={thStyle}>{slot}</th>)}</tr></thead>
              <tbody>{DAYS.map((day, dayIndex) => <tr key={day}>
                <th style={thStyle}>{day}</th>{timeSlots.map(slot => {
                  const [start, end] = slot.split('–');
                  const cells = weeklyRows.filter(row => Number(row.day_of_week) === dayIndex && row.start_time === start && row.end_time === end);
                  return <td key={slot} style={tdStyle}>{cells.map(row => <div key={row.id} style={{ padding: '.3rem', marginBottom: '.2rem', borderRadius: 5, background: 'rgba(180,145,90,.1)' }}>
                    <strong style={{ fontSize: '.74rem' }}>{row.title}</strong><small style={{ display: 'block', color: 'var(--text-muted)' }}>{row.subject || 'Subject not identified'}</small>
                  </div>)}</td>;
                })}</tr>)}</tbody>
            </table>
          </div>
          <h3 className="label-sm" style={{ marginTop: '1.25rem' }}>Edit periods and save changes</h3>
          <div style={{ overflowX: 'auto' }}><table style={{ width: '100%', minWidth: 1050, borderCollapse: 'collapse' }}>
            <thead><tr>{['Course / event', 'Subject', 'Day / date', 'Type', 'Start', 'End', 'Read confidence', 'Actions'].map(label => <th key={label} style={thStyle}>{label}</th>)}</tr></thead>
            <tbody>{selectedRows.map(row => <PeriodEditor key={row.id} event={rowEdits[row.id] || row}
              onChange={(field, value) => changeRow(row.id, field, value)} onSave={() => saveRow(row.id)} onDelete={() => removeRow(row.id)} saving={saving} />)}</tbody>
          </table></div>
        </>}
        {selected.category === 'calendar' && <div style={{ overflowX: 'auto', marginTop: '1rem' }}><table style={{ width: '100%', minWidth: 1000, borderCollapse: 'collapse' }}>
          <thead><tr>{['Academic event', 'Subject', 'Date', 'Type', 'Start', 'End', 'Confidence', 'Actions'].map(label => <th key={label} style={thStyle}>{label}</th>)}</tr></thead>
          <tbody>{selectedRows.map(row => <PeriodEditor key={row.id} event={rowEdits[row.id] || row}
            onChange={(field, value) => changeRow(row.id, field, value)} onSave={() => saveRow(row.id)} onDelete={() => removeRow(row.id)} saving={saving} />)}</tbody>
        </table></div>}
        {datedRows.some(row => row.extraction_notes) && <div style={{ marginTop: '.75rem', color: '#fbbf24', fontSize: '.76rem' }}>{datedRows.filter(row => row.extraction_notes).map(row => `${row.title}: ${row.extraction_notes}`).join(' · ')}</div>}
      </section> : <section className="glass-panel" style={{ padding: '1.25rem', marginBottom: '1.25rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', flexWrap: 'wrap', gap: '.75rem' }}>
          <div>
            <span className="label-sm">MANUAL ACADEMIC EVENTS</span>
            <h2 className="newsreader" style={{ fontSize: '1.45rem', margin: '.35rem 0' }}>Manually Added Classes & Deadlines</h2>
          </div>
          <span style={{ fontSize: '.78rem', color: 'var(--text-muted)' }}>{manualRows.length} manual event{manualRows.length === 1 ? '' : 's'}</span>
        </div>
        {timeSlots.length > 0 && <div style={{ overflowX: 'auto', marginTop: '1rem' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 760 }}>
            <thead><tr><th style={thStyle}>Day</th>{timeSlots.map(slot => <th key={slot} style={thStyle}>{slot}</th>)}</tr></thead>
            <tbody>{DAYS.map((day, dayIndex) => <tr key={day}>
              <th style={thStyle}>{day}</th>{timeSlots.map(slot => {
                const [start, end] = slot.split('–');
                const cells = weeklyRows.filter(row => Number(row.day_of_week) === dayIndex && row.start_time === start && row.end_time === end);
                return <td key={slot} style={tdStyle}>{cells.map(row => <div key={row.id} style={{ padding: '.3rem', marginBottom: '.2rem', borderRadius: 5, background: 'rgba(180,145,90,.1)' }}>
                  <strong style={{ fontSize: '.74rem' }}>{row.title}</strong><small style={{ display: 'block', color: 'var(--text-muted)' }}>{row.subject || 'Subject not identified'}</small>
                </div>)}</td>;
              })}</tr>)}</tbody>
          </table>
        </div>}
        {manualRows.length > 0 ? <div style={{ overflowX: 'auto', marginTop: '1rem' }}>
          <table style={{ width: '100%', minWidth: 1050, borderCollapse: 'collapse' }}>
            <thead><tr>{['Course / event', 'Subject', 'Day / date', 'Type', 'Start', 'End', 'Source', 'Actions'].map(label => <th key={label} style={thStyle}>{label}</th>)}</tr></thead>
            <tbody>{manualRows.map(row => <PeriodEditor key={row.id} event={rowEdits[row.id] || row}
              onChange={(field, value) => changeRow(row.id, field, value)} onSave={() => saveRow(row.id)} onDelete={() => removeRow(row.id)} saving={saving} />)}</tbody>
          </table>
        </div> : <p style={{ color: 'var(--text-muted)', fontSize: '.82rem', marginTop: '.75rem', marginBottom: 0 }}>No manual events saved yet. Add a class, exam, or deadline below.</p>}
      </section>}

      <section className="glass-panel" style={{ padding: '1.25rem' }}>
        <span className="label-sm">ADD OR CORRECT A PERIOD</span>
        <form onSubmit={addPeriod} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '.7rem', alignItems: 'end', marginTop: '.75rem' }}>
          <label className="label-sm">Class / event<input className="ghost-input" value={newEvent.title} onChange={e => setNewEvent({ ...newEvent, title: e.target.value })} required /></label>
          <label className="label-sm">Subject<input className="ghost-input" value={newEvent.subject} onChange={e => setNewEvent({ ...newEvent, subject: e.target.value })} /></label>
          <label className="label-sm">Event type<select className="ghost-select" value={newEvent.event_type} onChange={e => setNewEvent({ ...newEvent, event_type: e.target.value })}>{EVENT_TYPES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          {newEvent.event_type === 'class' ? <label className="label-sm">Weekday<select className="ghost-select" value={newEvent.day_of_week} onChange={e => setNewEvent({ ...newEvent, day_of_week: e.target.value })}>{DAYS.map((day, index) => <option key={day} value={index}>{day}</option>)}</select></label>
            : <label className="label-sm">Date<input className="ghost-input" type="date" value={newEvent.event_date} onChange={e => setNewEvent({ ...newEvent, event_date: e.target.value })} required /></label>}
          <label className="label-sm">Start<input className="ghost-input" type="time" value={newEvent.start_time} onChange={e => setNewEvent({ ...newEvent, start_time: e.target.value })} /></label>
          <label className="label-sm">End<input className="ghost-input" type="time" value={newEvent.end_time} onChange={e => setNewEvent({ ...newEvent, end_time: e.target.value })} /></label>
          <button type="submit" className="secondary-button" disabled={saving}>Add period</button>
        </form>
        <p style={{ color: 'var(--text-muted)', fontSize: '.75rem', marginBottom: 0 }}>Only confirmed schedules and manually saved events affect workload, free study windows, and the overall retention scenario index. Timetable load describes scheduled demand; it does not claim to measure fatigue or a person’s energy directly.</p>
      </section>
      <div style={{ marginTop: '1.25rem' }}>
        <PendingTasksPanel />
      </div>
      <div style={{ marginTop: '1rem' }}><Link to="/dashboard" className="secondary-button">Back to Dashboard</Link></div>
    </main>
  </div>;
}

const thStyle = { padding: '.55rem', border: '1px solid rgba(255,255,255,.12)', color: 'var(--tertiary-fixed)', fontSize: '.72rem', textAlign: 'left', whiteSpace: 'nowrap' };
const tdStyle = { padding: '.35rem', minWidth: 115, verticalAlign: 'top', border: '1px solid rgba(255,255,255,.1)' };
