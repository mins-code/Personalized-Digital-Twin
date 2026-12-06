import { useEffect, useMemo, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import {
  generateQuiz, listSyllabuses, listScorePredictions,
  saveSummary, summarizeMaterial,
} from '../api';
import NoiseOverlay from '../components/NoiseOverlay';

export default function QuizSetupPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const linkedSession = location.state?.studySession || null;
  const linkedSessionId = location.state?.studySessionId || null;
  const [topic, setTopic] = useState(linkedSession?.topic || '');
  const [subject, setSubject] = useState(linkedSession?.subject || location.state?.subject || '');
  const [difficulty, setDifficulty] = useState('medium');
  const [quantity, setQuantity] = useState(5);
  const [documents, setDocuments] = useState([]);
  const [selected, setSelected] = useState([]);
  const [summaryResult, setSummaryResult] = useState(null);
  const [summaryTitle, setSummaryTitle] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [summarizing, setSummarizing] = useState(false);
  const [savingSummary, setSavingSummary] = useState(false);
  const [pendingPredictions, setPendingPredictions] = useState([]);
  const [scorePredictionId, setScorePredictionId] = useState(location.state?.scorePredictionId || '');
  useEffect(() => {
    listSyllabuses().then(docRes => {
      const files = docRes.data.syllabuses || [];
      setDocuments(files);
      const subjects = [...new Set(files.map(file => file.subject).filter(Boolean))];
      setSubject(current => current || subjects[0] || '');
    }).catch(() => setError('Could not load your study library. Check that the backend is running.'));
  }, []);
  useEffect(() => {
    if (!subject) { setPendingPredictions([]); setScorePredictionId(''); return; }
    listScorePredictions(subject).then(response => {
      const pending = (response.data.predictions || []).filter(item => item.actual_score == null);
      setPendingPredictions(pending);
      setScorePredictionId(current => {
        if (pending.some(item => String(item.id) === String(current))) return current;
        if (pending.some(item => String(item.id) === String(location.state?.scorePredictionId))) return location.state.scorePredictionId;
        return pending[0]?.id || '';
      });
    }).catch(() => { setPendingPredictions([]); setScorePredictionId(''); });
  }, [subject, location.state]);
  const subjectDocuments = useMemo(() => documents.filter(file => file.subject === subject), [documents, subject]);
  useEffect(() => setSelected(subjectDocuments.map(file => file.filename)), [subjectDocuments]);
  const toggleFile = filename => setSelected(current =>
    current.includes(filename) ? current.filter(file => file !== filename) : [...current, filename]
  );
  const handleSummary = async () => {
    setError(''); setSummaryResult(null); setSummarizing(true);
    try {
      const response = await summarizeMaterial(selected, topic, subject);
      setSummaryResult(response.data);
      setSummaryTitle(response.data.title || topic || (subject + ' study notes'));
    } catch (err) { setError(err?.response?.data?.error || 'Gemini could not summarize this material.'); }
    finally { setSummarizing(false); }
  };
  const handleSaveSummary = async () => {
    if (!summaryResult || !summaryTitle.trim()) return;
    setSavingSummary(true); setError('');
    try {
      await saveSummary({ subject, title: summaryTitle, topic, summary: summaryResult.summary,
        source_files: summaryResult.source_files || selected });
    } catch (err) { setError(err?.response?.data?.error || 'Could not save this summary.'); }
    finally { setSavingSummary(false); }
  };
  const handleGenerateQuiz = async () => {
    if (!subject) { setError('Upload a PDF first so Gemini can classify its subject.'); return; }
    if (!topic.trim()) { setError('Enter a topic focus.'); return; }
    if (!selected.length) { setError('Select at least one PDF for this subject.'); return; }
    setError(''); setLoading(true);
    try {
      const response = await generateQuiz(topic, subject, selected, quantity, difficulty);
      const studySession = linkedSession ? { ...linkedSession, subject, topic } : null;
      navigate('/quiz', { state: { questions: response.data.questions, topic, subject, difficulty,
        studySession, studySessionId: linkedSessionId, scorePredictionId: scorePredictionId || null } });
    } catch (err) { setError(err?.response?.data?.error || 'Gemini could not generate this quiz.'); }
    finally { setLoading(false); }
  };
  return (
    <div className="page-container ambient-bg" style={{ minHeight: '100vh', padding: '6rem 1.5rem 3rem' }}>
      <NoiseOverlay />
      <main style={{ maxWidth: 900, margin: '0 auto', position: 'relative', zIndex: 10 }}>
        <header style={{ marginBottom: '1.5rem' }}>
          <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>GEMINI STUDY WORKSPACE</p>
          <h1 className="newsreader" style={{ fontSize: '2.3rem', marginTop: '.4rem' }}>Study tools</h1>
          <p style={{ color: 'var(--on-surface-variant)', marginTop: '.5rem' }}>Gemini uses retrieved passages from your PDFs. Choose one subject at a time.</p>
        </header>
        <section className="glass-panel" style={{ borderRadius: 'var(--radius-2xl)', padding: '2rem', display: 'grid', gap: '1.25rem' }}>
          <div><label className="label-sm">Subject folder</label>
            <select className="ghost-select" value={subject} onChange={event => setSubject(event.target.value)} disabled={Boolean(linkedSession || linkedSessionId)}>
              {!subject && <option value="">Upload a study PDF to get started</option>}
              {[...new Set(documents.map(file => file.subject).filter(Boolean))].map(value => <option key={value} value={value}>{value}</option>)}
            </select>
          </div>
          {pendingPredictions.length > 0 && <div style={{ padding: '.9rem 1rem', border: '1px solid rgba(180,145,90,.35)', borderRadius: 10, background: 'rgba(180,145,90,.07)' }}>
            <label className="label-sm" htmlFor="score-forecast-select">Compare this quiz with a saved score forecast</label>
            <select id="score-forecast-select" className="ghost-select" value={scorePredictionId}
              onChange={event => setScorePredictionId(event.target.value)} style={{ marginTop: '.45rem' }}>
              <option value="">Do not compare with a forecast</option>
              {pendingPredictions.map(item => <option key={item.id} value={item.id}>
                Forecast #{item.id}: {Number(item.predicted_score).toFixed(1)}% · {item.created_at}
              </option>)}
            </select>
            <small style={{ display: 'block', color: 'var(--text-muted)', marginTop: '.4rem' }}>The actual quiz score will be linked to the selected forecast and used to calculate its error.</small>
          </div>}
          <div><label className="label-sm">Topic focus</label>
            <input className="ghost-input" value={topic} onChange={event => setTopic(event.target.value)} placeholder="e.g. virtual memory, cell division" />
          </div>
          <div><label className="label-sm" style={{ display: 'block', marginBottom: '.6rem' }}>Course PDFs</label>
            {subjectDocuments.length ? subjectDocuments.map(file => <label key={file.filename} style={{ display: 'flex', gap: '.65rem', alignItems: 'center', padding: '.5rem 0', color: 'var(--on-surface-variant)' }}>
              <input type="checkbox" checked={selected.includes(file.filename)} onChange={() => toggleFile(file.filename)} />{file.display_name}
            </label>) : <p style={{ color: 'var(--text-muted)' }}>No PDFs in this subject folder yet. Upload one from Dashboard.</p>}
          </div>
          <div style={{ display: 'flex', gap: '.75rem', flexWrap: 'wrap', alignItems: 'center' }}>
            <button type="button" className="secondary-button" onClick={handleSummary} disabled={summarizing || !selected.length}>{summarizing ? 'Asking Gemini for summary…' : 'Generate summary'}</button>
            <label className="label-sm">Quiz difficulty</label>
            <select className="ghost-select" style={{ width: 140 }} value={difficulty} onChange={event => setDifficulty(event.target.value)}>
              {['easy', 'medium', 'hard'].map(value => <option key={value} value={value}>{value}</option>)}
            </select>
            <input className="ghost-input" aria-label="Question count" type="number" min="1" max="20" value={quantity}
              onChange={event => setQuantity(Math.max(1, Math.min(20, Number(event.target.value) || 1)))} style={{ width: 110 }} />
          </div>
          {summaryResult && <article className="rag-summary">
            <label className="label-sm">Title for your summary</label>
            <input className="ghost-input" value={summaryTitle} onChange={event => setSummaryTitle(event.target.value)} />
            <h2 style={{ marginTop: '1rem' }}>{summaryTitle}</h2><p>{summaryResult.summary}</p>
            <small>Generated by Gemini from {summaryResult.sources?.length || 0} retrieved passages.</small>
            <button type="button" className="secondary-button" onClick={handleSaveSummary} disabled={savingSummary}>{savingSummary ? 'Saving…' : 'Save to summary library'}</button>
          </article>}
          {error && <p className="msg-error">{error}</p>}
          <button type="button" className="glow-button" onClick={handleGenerateQuiz} disabled={loading || !subjectDocuments.length}>{loading ? 'Generating with Gemini…' : 'Generate topic quiz'}</button>
        </section>
      </main>
    </div>
  );
}
