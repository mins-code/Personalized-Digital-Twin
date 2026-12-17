import { useEffect, useMemo, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import {
  confirmSyllabusSubject, generateQuiz, getSyllabusUploadJob, listSyllabuses,
  listScorePredictions, saveSummary, summarizeMaterial, submitContentReport, uploadSyllabus,
} from '../api';
import NoiseOverlay from '../components/NoiseOverlay';
import MeaningCheckerPanel from '../components/MeaningCheckerPanel';

export default function QuizSetupPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const linkedSession = location.state?.studySession || null;
  const linkedSessionId = location.state?.studySessionId || null;
  const [topic, setTopic] = useState(linkedSession?.topic || '');
  const [description, setDescription] = useState('');
  const [subject, setSubject] = useState(linkedSession?.subject || location.state?.subject || '');
  const [difficulty, setDifficulty] = useState('medium');
  const [quantity, setQuantity] = useState(5);
  const [scheduleDelayed, setScheduleDelayed] = useState(false);
  const [documents, setDocuments] = useState([]);
  const [selected, setSelected] = useState([]);
  const [openFolders, setOpenFolders] = useState({});
  const [summaryResult, setSummaryResult] = useState(null);
  const [summaryTitle, setSummaryTitle] = useState('');
  const [saveSuccess, setSaveSuccess] = useState('');
  const [reportOpen, setReportOpen] = useState(false);
  const [reportReason, setReportReason] = useState('Factual inaccuracy');
  const [reportDetails, setReportDetails] = useState('');
  const [reportSending, setReportSending] = useState(false);
  const [reportMsg, setReportMsg] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [summarizing, setSummarizing] = useState(false);
  const [savingSummary, setSavingSummary] = useState(false);
  const [pendingPredictions, setPendingPredictions] = useState([]);
  const [scorePredictionId, setScorePredictionId] = useState(location.state?.scorePredictionId || '');
  const [uploading, setUploading] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [uploadState, setUploadState] = useState(null);
  const [uploadMsg, setUploadMsg] = useState('');
  const [subjectPrompt, setSubjectPrompt] = useState(null);
  const [subjectEdit, setSubjectEdit] = useState('');
  const pdfInputRef = useRef(null);
  const subjectResolver = useRef(null);

  const loadDocuments = (preferredSubject = null, selectFilename = null) =>
    listSyllabuses().then(docRes => {
      const files = docRes.data.syllabuses || [];
      setDocuments(files);
      const subjects = [...new Set(files.map(file => file.subject).filter(Boolean))];
      setSubject(current => (linkedSession || linkedSessionId) ? current : (preferredSubject || current || subjects[0] || ''));
      if (preferredSubject) {
        setOpenFolders(prev => ({ ...prev, [preferredSubject]: true }));
      }
      if (selectFilename) {
        setSelected(prev => (prev.includes(selectFilename) ? prev : [...prev, selectFilename]));
      }
    }).catch(() => setError('Could not load your study library. Check that the backend is running.'));

  useEffect(() => {
    loadDocuments();
  }, []);

  const answerSubjectPrompt = value => {
    subjectResolver.current?.(value);
    subjectResolver.current = null;
    setSubjectPrompt(null);
  };

  const handlePdfUpload = async (fileList) => {
    const files = Array.from(fileList || []).filter(file => file.name.toLowerCase().endsWith('.pdf'));
    if (!files.length) {
      setUploadMsg('Choose or drop a PDF file.');
      return;
    }
    setUploading(true);
    setUploadMsg('');
    setError('');
    try {
      for (let index = 0; index < files.length; index++) {
        const file = files[index];
        const response = await uploadSyllabus(file);
        const jobId = response.data.job_id;
        if (!jobId) throw new Error('The server did not start the PDF processing job.');
        let job = response.data;
        setUploadState({ ...job, fileName: file.name, fileIndex: index + 1, totalFiles: files.length });
        while (job.status === 'processing' || job.status === 'awaiting_subject') {
          if (job.status === 'awaiting_subject') {
            setSubjectEdit(job.suggested_subject || subject || '');
            const chosenSubject = await new Promise(resolve => {
              subjectResolver.current = resolve;
              setSubjectPrompt({ jobId, suggested: job.suggested_subject || '', fileName: file.name });
            });
            await confirmSyllabusSubject(jobId, chosenSubject || '', chosenSubject ? 'confirm' : 'cancel');
            if (!chosenSubject) {
              job = { ...job, status: 'cancelled' };
              break;
            }
            job = { ...job, status: 'processing', stage: `Saving PDF to ${chosenSubject}`, subject: chosenSubject };
            setUploadState({ ...job, fileName: file.name, fileIndex: index + 1, totalFiles: files.length });
          }
          await new Promise(resolve => setTimeout(resolve, 900));
          const status = await getSyllabusUploadJob(jobId);
          job = status.data;
          setUploadState({ ...job, fileName: file.name, fileIndex: index + 1, totalFiles: files.length });
        }
        if (job.status === 'cancelled') {
          setUploadMsg(`Cancelled ${file.name}.`);
          continue;
        }
        if (job.status !== 'completed') throw new Error(job.error || `Could not process ${file.name}.`);
        setUploadMsg(`${file.name} added to ${job.subject} (${job.chunk_count} indexed chunks).`);
        await loadDocuments(job.subject, job.filename);
      }
    } catch (err) {
      setUploadMsg(err?.response?.data?.error || err.message || 'Failed to upload PDF.');
    } finally {
      setUploading(false);
      setUploadState(null);
    }
  };

  const handlePdfInputChange = event => {
    handlePdfUpload(event.target.files);
    event.target.value = '';
  };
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
  const groupedFolders = useMemo(() => {
    const groups = {};
    documents.forEach(file => {
      const folder = file.subject || 'Unclassified';
      if (!groups[folder]) groups[folder] = [];
      groups[folder].push(file);
    });
    return Object.entries(groups);
  }, [documents]);
  useEffect(() => {
    setSelected(subjectDocuments.map(file => file.filename));
    if (subject) {
      setOpenFolders(prev => ({ ...prev, [subject]: true }));
    }
  }, [subjectDocuments, subject]);
  const toggleFolder = folder => setOpenFolders(current => ({ ...current, [folder]: !current[folder] }));
  const toggleFile = filename => setSelected(current =>
    current.includes(filename) ? current.filter(file => file !== filename) : [...current, filename]
  );
  const handleSummary = async () => {
    setError(''); setSaveSuccess(''); setReportMsg(''); setReportOpen(false);
    setSummaryResult(null); setSummarizing(true);
    try {
      const response = await summarizeMaterial(selected, topic, subject);
      setSummaryResult(response.data);
      setSummaryTitle(response.data.title || topic || (subject + ' study notes'));
    } catch (err) { setError(err?.response?.data?.error || 'Gemini could not summarize this material.'); }
    finally { setSummarizing(false); }
  };
  const handleSaveSummary = async () => {
    if (!summaryResult || !summaryTitle.trim()) return;
    setSavingSummary(true); setError(''); setSaveSuccess('');
    try {
      await saveSummary({ subject, title: summaryTitle, topic, summary: summaryResult.summary,
        source_files: summaryResult.source_files || selected });
      setSaveSuccess('Summary saved to your library.');
    } catch (err) { setError(err?.response?.data?.error || 'Could not save this summary.'); }
    finally { setSavingSummary(false); }
  };
  const handleRevisedSummary = (revisedText) => {
    if (!revisedText) return;
    setSummaryResult(current => (current ? { ...current, summary: revisedText } : current));
    setSaveSuccess('');
  };
  const handleReportSummary = async () => {
    if (!summaryResult) return;
    setReportSending(true); setReportMsg(''); setError('');
    try {
      await submitContentReport({
        content_type: 'summary',
        subject,
        topic: topic || summaryTitle,
        content_excerpt: (summaryResult.summary || '').slice(0, 500),
        reason: reportReason,
        details: reportDetails.trim(),
      });
      setReportMsg('Thank you — your report has been recorded.');
      setReportOpen(false);
      setReportDetails('');
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not submit report.');
    } finally {
      setReportSending(false);
    }
  };
  const handleGenerateQuiz = async () => {
    if (!subject.trim()) { setError('Enter or select a subject.'); return; }
    if (!topic.trim()) { setError('Enter a topic focus.'); return; }
    setError(''); setLoading(true);
    try {
      const response = await generateQuiz(topic, subject.trim(), selected, quantity, difficulty, description.trim());
      const studySession = linkedSession ? { ...linkedSession, subject: subject.trim(), topic } : null;
      navigate('/quiz', { state: {
        questions: response.data.questions,
        topic,
        subject: subject.trim(),
        difficulty,
        selectedFiles: selected,
        studySession,
        studySessionId: linkedSessionId,
        scorePredictionId: scorePredictionId || null,
        scheduleDelayedDays: scheduleDelayed ? 3 : null,
      } });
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
          <p style={{ color: 'var(--on-surface-variant)', marginTop: '.5rem' }}>Choose a subject and topic to generate a quiz, or optionally select uploaded PDFs for grounded questions and summaries.</p>
        </header>
        <section className="glass-panel" style={{ borderRadius: 'var(--radius-2xl)', padding: '2rem', display: 'grid', gap: '1.25rem' }}>
          <div><label className="label-sm" htmlFor="quiz-subject">Subject</label>
            <input
              id="quiz-subject"
              className="ghost-input"
              list="subject-options"
              value={subject}
              onChange={event => setSubject(event.target.value)}
              placeholder="Select or type a subject (e.g. Operating Systems)"
              disabled={Boolean(linkedSession || linkedSessionId)}
            />
            <datalist id="subject-options">
              {[...new Set(documents.map(file => file.subject).filter(Boolean))].map(value => <option key={value} value={value} />)}
            </datalist>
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
          <div><label className="label-sm" htmlFor="quiz-topic">Topic focus</label>
            <input id="quiz-topic" className="ghost-input" value={topic} onChange={event => setTopic(event.target.value)} placeholder="e.g. virtual memory, cell division" />
          </div>
          <div><label className="label-sm">Description (optional)</label>
            <textarea
              className="ghost-input"
              rows={2}
              value={description}
              onChange={event => setDescription(event.target.value)}
              placeholder="Optional: add a brief description or specific subtopics to guide the LLM"
              style={{ resize: 'vertical' }}
            />
          </div>
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '.75rem', flexWrap: 'wrap', marginBottom: '.25rem' }}>
              <label className="label-sm" style={{ margin: 0 }}>Course PDFs (optional)</label>
              <button
                type="button"
                className="secondary-button"
                disabled={uploading}
                onClick={() => pdfInputRef.current?.click()}
                style={{ fontSize: '0.78rem', padding: '0.35rem 0.75rem', minHeight: 32 }}
              >
                {uploading ? 'Processing PDF…' : '+ Upload PDF'}
              </button>
              <input
                ref={pdfInputRef}
                type="file"
                accept=".pdf,application/pdf"
                multiple
                style={{ display: 'none' }}
                onChange={handlePdfInputChange}
              />
            </div>
            <small style={{ display: 'block', color: 'var(--text-muted)', marginBottom: '.65rem' }}>
              Upload text-based or scanned (OCR) PDFs right here. Only relevant retrieved chunks from checked PDFs are sent to the LLM—not the entire document.
            </small>
            <div
              role="button"
              tabIndex={0}
              aria-label="Upload course PDF files"
              onClick={() => { if (!uploading) pdfInputRef.current?.click(); }}
              onKeyDown={event => {
                if (!uploading && (event.key === 'Enter' || event.key === ' ')) {
                  event.preventDefault();
                  pdfInputRef.current?.click();
                }
              }}
              onDragOver={event => { event.preventDefault(); setDragOver(true); }}
              onDragLeave={() => setDragOver(false)}
              onDrop={event => { event.preventDefault(); setDragOver(false); handlePdfUpload(event.dataTransfer.files); }}
              style={{
                border: `1px dashed ${dragOver ? 'var(--tertiary-fixed)' : 'rgba(215,195,176,0.32)'}`,
                borderRadius: 10,
                background: dragOver ? 'rgba(180,145,90,0.14)' : 'rgba(17,20,14,0.35)',
                padding: '0.95rem 1rem',
                textAlign: 'center',
                marginBottom: '0.85rem',
                cursor: uploading ? 'wait' : 'pointer',
                transition: 'all .18s ease',
              }}
            >
              <div style={{ fontSize: '0.85rem', color: 'var(--on-surface)', fontWeight: 500 }}>
                {uploading ? 'Processing your PDF…' : 'Click or drag & drop PDF files here'}
              </div>
              <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '0.2rem' }}>
                Extracts text (with OCR fallback), classifies subject, and indexes chunks for RAG
              </div>
            </div>
            {uploadState && (
              <div aria-live="polite" style={{ marginBottom: '0.85rem', padding: '0.75rem 0.9rem', borderRadius: 8, background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(215,195,176,0.16)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: '.5rem', fontSize: '.75rem' }}>
                  <span>{uploadState.fileIndex}/{uploadState.totalFiles} · {uploadState.fileName}</span>
                  <span>{Math.round((uploadState.progress || 0) * 100)}%</span>
                </div>
                <div style={{ height: 4, borderRadius: 5, background: 'rgba(255,255,255,.12)', margin: '.45rem 0' }}>
                  <div style={{ width: `${Math.round((uploadState.progress || 0) * 100)}%`, height: '100%', borderRadius: 5, background: 'var(--tertiary-fixed)', transition: 'width .25s ease' }} />
                </div>
                <div style={{ fontSize: '.72rem', color: 'var(--text-muted)' }}>{uploadState.stage}</div>
              </div>
            )}
            {uploadMsg && (
              <p role="status" style={{ fontSize: '0.8rem', marginBottom: '0.75rem', color: /failed|could not|error|choose|cancel/i.test(uploadMsg) ? '#f87171' : '#4ade80' }}>
                {uploadMsg}
              </p>
            )}
            {groupedFolders.length ? (
              <div style={{ display: 'grid', gap: '.5rem' }}>
                {groupedFolders.map(([folderName, files]) => {
                  const isOpen = Boolean(openFolders[folderName]);
                  const checkedCount = files.filter(f => selected.includes(f.filename)).length;
                  return (
                    <div key={folderName} style={{ border: '1px solid rgba(215,195,176,0.18)', borderRadius: 10, padding: '.55rem .85rem', background: 'rgba(17,20,14,0.35)' }}>
                      <button
                        type="button"
                        onClick={() => toggleFolder(folderName)}
                        style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', width: '100%', background: 'none', border: 'none', color: 'var(--on-surface)', cursor: 'pointer', padding: '.2rem 0', fontSize: '.9rem', fontWeight: 500 }}
                      >
                        <span>{isOpen ? '▾' : '▸'} 📁 {folderName}</span>
                        <span style={{ fontSize: '.78rem', color: 'var(--text-muted)' }}>
                          {checkedCount}/{files.length} selected
                        </span>
                      </button>
                      {isOpen && (
                        <div style={{ paddingLeft: '1.25rem', marginTop: '.35rem', display: 'grid', gap: '.25rem' }}>
                          {files.map(file => (
                            <label key={file.filename} style={{ display: 'flex', gap: '.65rem', alignItems: 'center', padding: '.3rem 0', color: 'var(--on-surface-variant)', cursor: 'pointer' }}>
                              <input type="checkbox" checked={selected.includes(file.filename)} onChange={() => toggleFile(file.filename)} />
                              <span>{file.display_name}</span>
                            </label>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            ) : (
              <p style={{ color: 'var(--text-muted)' }}>No PDFs uploaded yet. You can still generate a quiz from your subject, topic, and description.</p>
            )}
          </div>
          <div style={{ display: 'flex', gap: '.75rem', flexWrap: 'wrap', alignItems: 'center' }}>
            <button type="button" className="secondary-button" onClick={handleSummary} disabled={summarizing || !selected.length}>{summarizing ? 'Asking Gemini for summary…' : 'Generate summary'}</button>
            <label className="label-sm" htmlFor="quiz-difficulty">Quiz difficulty</label>
            <select id="quiz-difficulty" className="ghost-select" style={{ width: 140 }} value={difficulty} onChange={event => setDifficulty(event.target.value)}>
              {['easy', 'medium', 'hard'].map(value => <option key={value} value={value}>{value}</option>)}
            </select>
            <input className="ghost-input" aria-label="Question count" type="number" min="1" max="20" value={quantity}
              onChange={event => setQuantity(Math.max(1, Math.min(20, Number(event.target.value) || 1)))} style={{ width: 110 }} />
          </div>
          {summaryResult && (
            <div style={{ display: 'grid', gap: '1rem' }}>
              <article className="rag-summary">
                <label className="label-sm">Title for your summary</label>
                <input className="ghost-input" value={summaryTitle} onChange={event => { setSummaryTitle(event.target.value); setSaveSuccess(''); }} />
                <h2 style={{ marginTop: '1rem' }}>{summaryTitle}</h2>
                <p>{summaryResult.summary}</p>
                <small>Generated by Gemini from {summaryResult.sources?.length || 0} retrieved passages.</small>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.65rem', alignItems: 'center', marginTop: '0.9rem' }}>
                  <button type="button" className="secondary-button" onClick={handleSaveSummary} disabled={savingSummary}>
                    {savingSummary ? 'Saving…' : 'Save to summary library'}
                  </button>
                  <button
                    type="button"
                    className="secondary-button"
                    style={{ fontSize: '0.75rem', padding: '0.45rem 0.75rem', minHeight: 34, color: 'var(--tertiary)' }}
                    onClick={() => setReportOpen(open => !open)}
                  >
                    {reportOpen ? 'Cancel report' : 'Report inaccurate summary'}
                  </button>
                </div>
                {saveSuccess && (
                  <p role="status" className="msg-success" style={{ marginTop: '0.75rem', marginBottom: 0 }}>
                    {saveSuccess}
                  </p>
                )}
                {reportMsg && (
                  <p role="status" className="msg-success" style={{ marginTop: '0.75rem', marginBottom: 0 }}>
                    {reportMsg}
                  </p>
                )}
                {reportOpen && (
                  <div style={{
                    marginTop: '0.85rem', padding: '0.85rem', borderRadius: 10,
                    background: 'rgba(17,20,14,0.6)', border: '1px solid rgba(215,195,176,0.22)',
                    display: 'grid', gap: '0.6rem',
                  }}>
                    <label className="label-sm">
                      Reason
                      <select
                        className="ghost-select"
                        style={{ marginTop: '0.35rem', minHeight: 38, fontSize: '0.85rem' }}
                        value={reportReason}
                        onChange={e => setReportReason(e.target.value)}
                      >
                        <option value="Factual inaccuracy">Factual inaccuracy</option>
                        <option value="Contradicts textbook">Contradicts textbook</option>
                        <option value="Missing key definition or formula">Missing key definition or formula</option>
                        <option value="Off-topic or unclear">Off-topic or unclear</option>
                      </select>
                    </label>
                    <label className="label-sm">
                      Details (optional)
                      <input
                        className="ghost-input"
                        style={{ marginTop: '0.35rem', minHeight: 38, fontSize: '0.85rem' }}
                        placeholder="Describe what looked inaccurate…"
                        value={reportDetails}
                        onChange={e => setReportDetails(e.target.value)}
                      />
                    </label>
                    <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={reportSending}
                        onClick={handleReportSummary}
                      >
                        {reportSending ? 'Submitting…' : 'Submit report'}
                      </button>
                    </div>
                  </div>
                )}
              </article>

              <MeaningCheckerPanel
                simplifiedText={summaryResult.summary}
                sourcePassages={summaryResult.sources || []}
                subject={subject}
                selectedFiles={summaryResult.source_files || selected}
                topic={topic}
                onRevisedText={handleRevisedSummary}
              />
            </div>
          )}

          <label style={{
            display: 'flex', alignItems: 'center', gap: '0.65rem', padding: '0.75rem 0.95rem',
            borderRadius: 10, background: 'rgba(201,214,155,0.06)', border: '1px solid rgba(201,214,155,0.16)',
            color: 'var(--on-surface-variant)', fontSize: '0.86rem', cursor: 'pointer',
          }}>
            <input
              type="checkbox"
              checked={scheduleDelayed}
              onChange={event => setScheduleDelayed(event.target.checked)}
            />
            <span>
              <strong style={{ color: 'var(--secondary-fixed)' }}>Schedule a delayed retention quiz in 3 days</strong>
              <span style={{ display: 'block', fontSize: '0.74rem', color: 'var(--text-muted)' }}>
                Automatically queues a follow-up retention check 3 days after you submit this quiz.
              </span>
            </span>
          </label>

          {error && <p className="msg-error">{error}</p>}
          <button type="button" className="glow-button" onClick={handleGenerateQuiz} disabled={loading}>{loading ? 'Generating with Gemini…' : 'Generate topic quiz'}</button>
        </section>

        {subjectPrompt && (
          <div
            role="presentation"
            onMouseDown={event => { if (event.target === event.currentTarget) answerSubjectPrompt(null); }}
            style={{ position: 'fixed', inset: 0, zIndex: 1000, display: 'grid', placeItems: 'center', padding: '1rem', background: 'rgba(0,0,0,.68)', backdropFilter: 'blur(6px)' }}
          >
            <section
              role="dialog"
              aria-modal="true"
              aria-labelledby="quiz-subject-confirm-title"
              className="glass-panel"
              style={{ width: 'min(100%, 460px)', borderRadius: 'var(--radius-xl)', padding: '1.5rem', boxShadow: '0 24px 80px rgba(0,0,0,.45)' }}
            >
              <span className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>PDF SUBJECT</span>
              <h2 id="quiz-subject-confirm-title" style={{ fontFamily: 'Newsreader, serif', fontSize: '1.65rem', margin: '.35rem 0 .5rem' }}>Confirm this folder name</h2>
              <p style={{ color: 'var(--on-surface-variant)', fontSize: '.88rem', marginBottom: '1rem' }}>
                Gemini classified “{subjectPrompt.fileName}” as <strong>{subjectPrompt.suggested || 'Unclassified'}</strong>. Keep it or edit the subject before CogniSync creates the folder.
              </p>
              <label className="label-sm" htmlFor="quiz-confirmed-subject">Subject name</label>
              <input
                id="quiz-confirmed-subject"
                autoFocus
                maxLength={100}
                className="ghost-input"
                value={subjectEdit}
                onChange={event => setSubjectEdit(event.target.value)}
                onKeyDown={event => { if (event.key === 'Enter' && subjectEdit.trim()) answerSubjectPrompt(subjectEdit.trim()); }}
              />
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '.65rem', marginTop: '1.25rem' }}>
                <button type="button" className="secondary-button" onClick={() => answerSubjectPrompt(null)}>Cancel upload</button>
                <button type="button" className="glow-button" disabled={!subjectEdit.trim()} onClick={() => answerSubjectPrompt(subjectEdit.trim())}>Confirm subject</button>
              </div>
            </section>
          </div>
        )}
      </main>
    </div>
  );
}
