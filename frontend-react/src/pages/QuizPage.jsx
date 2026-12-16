import { useState } from 'react';
import { useLocation, Link } from 'react-router-dom';
import { submitQuizScore, submitDelayedQuiz, submitContentReport } from '../api';
import NoiseOverlay from '../components/NoiseOverlay';

export default function QuizPage() {
  const location = useLocation();
  const questions = location.state?.questions || [];
  const topic     = location.state?.topic     || 'Quiz';
  const subject   = location.state?.subject   || '';
  const difficulty = location.state?.difficulty || 'medium';
  const selectedFiles = location.state?.selectedFiles || [];
  const studySession = location.state?.studySession || null;
  const studySessionId = location.state?.studySessionId || null;
  const scorePredictionId = location.state?.scorePredictionId || null;
  const delayedScheduleId = location.state?.delayedScheduleId || null;
  const delayIntervalDays = location.state?.delayIntervalDays || null;
  const initialScore = location.state?.initialScore ?? null;

  const [answers,  setAnswers]  = useState({});   // { qIdx: optionString }
  const [revealed, setRevealed] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [calibrateMsg, setCalibrateMsg] = useState('');
  const [scheduledInfo, setScheduledInfo] = useState(null);
  const [score, setScore] = useState(null);
  const [submitError, setSubmitError] = useState('');
  const [perceivedDifficulty, setPerceivedDifficulty] = useState('');
  const [scheduleDelayedDays, setScheduleDelayedDays] = useState(
    location.state?.scheduleDelayedDays ? String(location.state.scheduleDelayedDays) : ''
  );
  const [reportingIdx, setReportingIdx] = useState(null);
  const [reportReason, setReportReason] = useState('Incorrect answer key');
  const [reportDetails, setReportDetails] = useState('');
  const [reportSending, setReportSending] = useState(false);
  const [reportedMap, setReportedMap] = useState({});

  const totalQ   = questions.length;
  const answered = Object.keys(answers).length;

  const selectAnswer = (qIdx, opt) => {
    if (revealed) return;
    setAnswers(prev => ({ ...prev, [qIdx]: opt }));
  };

  const handleReveal = () => setRevealed(true);

  const calculateScore = () => {
    let correct = 0;
    questions.forEach((q, i) => {
      if (answers[i] === q.answer) correct++;
    });
    return Math.round((correct / totalQ) * 100);
  };

  const handleReportQuestion = async (q, qIdx) => {
    setReportSending(true);
    try {
      await submitContentReport({
        content_type: 'quiz_question',
        subject,
        topic,
        reference_id: String(qIdx + 1),
        content_excerpt: (q.question || '').slice(0, 500),
        reason: reportReason,
        details: reportDetails.trim(),
      });
      setReportedMap(prev => ({ ...prev, [qIdx]: 'Reported — thank you.' }));
      setReportingIdx(null);
      setReportDetails('');
    } catch (err) {
      setReportedMap(prev => ({ ...prev, [qIdx]: err?.response?.data?.error || 'Could not submit report.' }));
    } finally {
      setReportSending(false);
    }
  };

  const handleSubmitScore = async () => {
    setSubmitting(true);
    setSubmitError('');
    const pct = calculateScore();
    const questionBreakdown = questions.map((q, i) => ({
      question: q.question,
      options: q.options || [],
      answer: q.answer,
      user_answer: answers[i] ?? null,
      is_correct: answers[i] === q.answer,
      explanation: q.explanation || '',
      source: q.source || '',
      source_page: q.source_page ?? null,
    }));

    try {
      let res;
      if (delayedScheduleId) {
        res = await submitDelayedQuiz(delayedScheduleId, {
          score: pct,
          topic,
          subject,
          difficulty,
          total_questions: totalQ,
          questions: questionBreakdown,
          perceived_difficulty: perceivedDifficulty === '' ? null : Number(perceivedDifficulty),
        });
      } else {
        const delayedDaysNum = scheduleDelayedDays === '' ? null : Number(scheduleDelayedDays);
        res = await submitQuizScore({
          score: pct,
          topic,
          subject,
          difficulty,
          total_questions: totalQ,
          source_files: selectedFiles,
          study_session: studySession,
          study_session_id: studySessionId,
          score_prediction_id: scorePredictionId,
          perceived_difficulty: perceivedDifficulty === '' ? null : Number(perceivedDifficulty),
          questions: questionBreakdown,
          ...(delayedDaysNum ? { schedule_delayed_days: delayedDaysNum } : {}),
        });
        if (delayedDaysNum || res.data?.delayed_schedule_id || res.data?.delayed_schedule) {
          const sched = res.data?.delayed_schedule || {};
          setScheduledInfo({
            id: res.data?.delayed_schedule_id || sched.id || null,
            interval_days: sched.interval_days || delayedDaysNum || 3,
            scheduled_for: sched.scheduled_for || res.data?.scheduled_for || null,
          });
        }
      }
      setCalibrateMsg(res.data.message || `Score: ${pct}% — Neural calibration complete.`);
      setScore(pct);
      setSubmitted(true);
    } catch (err) {
      setSubmitError(err?.response?.data?.error || 'Could not save the quiz and study session. Your answers are still here; try submitting again.');
      setCalibrateMsg(`Score: ${pct}% — Saving failed; submit again after fixing the issue.`);
    } finally {
      setSubmitting(false);
    }
  };

  if (totalQ === 0) {
    return (
      <div className="page-container ambient-bg" style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <NoiseOverlay />
        <div className="glass-panel" style={{ borderRadius: 'var(--radius-2xl)', padding: '3rem', textAlign: 'center', maxWidth: '480px' }}>
          <span className="material-symbols-outlined" style={{ fontSize: '3rem', color: 'var(--outline)', display: 'block', marginBottom: '1rem' }}>quiz</span>
          <h2 style={{ fontFamily: 'Newsreader, serif', fontSize: '1.75rem', color: 'var(--primary)', marginBottom: '1rem' }}>No questions generated.</h2>
          <p style={{ color: 'var(--on-surface-variant)', marginBottom: '1.5rem' }}>Go back to Quiz Setup and configure your quiz.</p>
          <Link to="/quiz-setup" className="glow-button">Back to Setup</Link>
        </div>
      </div>
    );
  }

  return (
    <div className="page-container ambient-bg">
      <NoiseOverlay />
      <main className="page-main" style={{ maxWidth: '860px' }}>

        {/* Header */}
        <div style={{ marginBottom: '2rem', textAlign: 'center' }}>
          {delayedScheduleId && (
            <span style={{
              display: 'inline-block', marginBottom: '0.6rem', padding: '0.3rem 0.75rem', borderRadius: 999,
              background: 'rgba(191,205,143,0.14)', border: '1px solid rgba(219,233,169,0.3)',
              color: 'var(--secondary-fixed)', fontSize: '0.72rem', fontWeight: 600, letterSpacing: '0.08em', textTransform: 'uppercase',
            }}>
              Delayed Retention Check{delayIntervalDays ? ` · ${delayIntervalDays}-day interval` : ''}
              {initialScore != null ? ` · Initial score: ${Math.round(initialScore)}%` : ''}
            </span>
          )}
          <h1 style={{ fontFamily: 'Newsreader, serif', fontSize: '2.5rem', color: 'var(--primary)' }}>
            {topic}
          </h1>
          <p className="label-sm" style={{ marginTop: '0.5rem' }}>
            {subject ? `${subject} · ` : ''}{answered}/{totalQ} answered
          </p>
        </div>

        {/* Questions */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '2rem', marginBottom: '2.5rem' }}>
          {questions.map((q, qIdx) => {
            const userAnswer   = answers[qIdx];
            const correctAnswer = q.answer;

            return (
              <div key={qIdx} className="glass-panel" style={{ borderRadius: 'var(--radius-2xl)', padding: '1.75rem' }}>
                <p style={{ fontFamily: 'Newsreader, serif', fontSize: '1.2rem', color: 'var(--primary)', marginBottom: '1.25rem', lineHeight: 1.4 }}>
                  {qIdx + 1}. {q.question}
                </p>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.625rem' }}>
                  {q.options.map((opt, oIdx) => {
                    let extraClass = '';
                    if (revealed) {
                      if (opt === correctAnswer) extraClass = ' correct';
                      else if (opt === userAnswer && opt !== correctAnswer) extraClass = ' incorrect';
                    } else if (opt === userAnswer) {
                      extraClass = ' selected';
                    }
                    return (
                      <div
                        key={oIdx}
                        className={`quiz-option${extraClass}`}
                        onClick={() => selectAnswer(qIdx, opt)}
                      >
                        <span style={{
                          width: '1.5rem', height: '1.5rem', borderRadius: '50%',
                          border: '1px solid rgba(69,71,66,0.6)', display: 'flex',
                          alignItems: 'center', justifyContent: 'center', flexShrink: 0,
                          fontSize: '0.75rem', color: 'var(--on-surface-variant)',
                        }}>
                          {String.fromCharCode(65 + oIdx)}
                        </span>
                        <span style={{ fontSize: '0.9rem', color: 'var(--on-surface-variant)' }}>{opt}</span>
                        {revealed && opt === correctAnswer && (
                          <span className="material-symbols-outlined" style={{ marginLeft: 'auto', color: 'var(--secondary-fixed)', fontSize: '1.125rem' }}>check_circle</span>
                        )}
                        {revealed && opt === userAnswer && opt !== correctAnswer && (
                          <span className="material-symbols-outlined" style={{ marginLeft: 'auto', color: 'var(--error)', fontSize: '1.125rem' }}>cancel</span>
                        )}
                      </div>
                    );
                  })}
                </div>
                {revealed && q.explanation && (
                  <p style={{ marginTop: '0.85rem', color: 'var(--on-surface-variant)', fontSize: '.84rem', lineHeight: 1.6 }}>
                    <strong style={{ color: 'var(--tertiary-fixed)' }}>Explanation:</strong> {q.explanation}
                  </p>
                )}
                {revealed && q.source && <p style={{ marginTop: '1rem', padding: '.75rem', borderLeft: '2px solid var(--secondary-fixed)', color: 'var(--on-surface-variant)', fontSize: '.82rem', lineHeight: 1.6 }}><strong>From your material{q.source_page ? ` · page ${q.source_page}` : ''}:</strong> {q.source}</p>}
                {revealed && (
                  <div style={{ marginTop: '0.9rem', paddingTop: '0.65rem', borderTop: '1px solid rgba(255,255,255,0.06)' }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.75rem', flexWrap: 'wrap' }}>
                      {reportedMap[qIdx] ? (
                        <span style={{ fontSize: '0.76rem', color: 'var(--secondary-fixed)' }}>{reportedMap[qIdx]}</span>
                      ) : (
                        <button
                          type="button"
                          className="secondary-button"
                          style={{ minHeight: 32, padding: '0.35rem 0.7rem', fontSize: '0.74rem', color: 'var(--tertiary)' }}
                          onClick={() => {
                            setReportingIdx(current => current === qIdx ? null : qIdx);
                            setReportReason('Incorrect answer key');
                            setReportDetails('');
                          }}
                        >
                          {reportingIdx === qIdx ? 'Cancel report' : 'Report question'}
                        </button>
                      )}
                    </div>
                    {reportingIdx === qIdx && (
                      <div style={{
                        marginTop: '0.65rem', padding: '0.75rem', borderRadius: 10,
                        background: 'rgba(17,20,14,0.6)', border: '1px solid rgba(215,195,176,0.2)',
                        display: 'grid', gap: '0.55rem',
                      }}>
                        <label className="label-sm">
                          Issue type
                          <select
                            className="ghost-select"
                            style={{ marginTop: '0.3rem', minHeight: 36, fontSize: '0.82rem' }}
                            value={reportReason}
                            onChange={e => setReportReason(e.target.value)}
                          >
                            <option value="Incorrect answer key">Incorrect answer key</option>
                            <option value="Ambiguous or poorly worded">Ambiguous or poorly worded</option>
                            <option value="Not supported by textbook">Not supported by textbook</option>
                            <option value="Duplicate or off-topic">Duplicate or off-topic</option>
                          </select>
                        </label>
                        <input
                          className="ghost-input"
                          style={{ minHeight: 36, fontSize: '0.82rem' }}
                          placeholder="Optional note…"
                          value={reportDetails}
                          onChange={e => setReportDetails(e.target.value)}
                        />
                        <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                          <button
                            type="button"
                            className="secondary-button"
                            style={{ minHeight: 34, padding: '0.4rem 0.8rem', fontSize: '0.78rem' }}
                            disabled={reportSending}
                            onClick={() => handleReportQuestion(q, qIdx)}
                          >
                            {reportSending ? 'Sending…' : 'Submit report'}
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {submitError && <p className="msg-error" style={{ textAlign: 'center', marginBottom: '1rem' }}>{submitError}</p>}
        {/* Controls */}
        {!submitted ? (
          <>
          {revealed && <div className="glass-panel" style={{ maxWidth: 520, margin: '0 auto 1.25rem', padding: '1rem 1.25rem', display: 'grid', gap: '1rem' }}>
            <div>
              <label className="label-sm" htmlFor="perceived-difficulty">How difficult did you find this quiz? (optional)</label>
              <select id="perceived-difficulty" className="ghost-select" style={{ marginTop: '0.35rem' }} value={perceivedDifficulty} onChange={e => setPerceivedDifficulty(e.target.value)}>
                <option value="">Skip</option>{[1, 2, 3, 4, 5].map(value => <option key={value} value={value}>{value} / 5</option>)}
              </select>
              <small style={{ color: 'var(--text-muted)' }}>Your rating is saved with this attempt and can inform later score forecasts for this subject.</small>
            </div>
            {!delayedScheduleId && (
              <div>
                <label className="label-sm" htmlFor="schedule-delayed-days">Schedule delayed retention check (optional)</label>
                <select
                  id="schedule-delayed-days"
                  className="ghost-select"
                  style={{ marginTop: '0.35rem' }}
                  value={scheduleDelayedDays}
                  onChange={e => setScheduleDelayedDays(e.target.value)}
                >
                  <option value="">Do not schedule</option>
                  <option value="1">In 1 day</option>
                  <option value="3">In 3 days (Recommended)</option>
                  <option value="7">In 7 days</option>
                  <option value="14">In 14 days</option>
                </select>
                <small style={{ color: 'var(--text-muted)' }}>Measures real long-term memory retention on this topic after the selected delay.</small>
              </div>
            )}
          </div>}
          <div style={{ display: 'flex', gap: '1rem', flexWrap: 'wrap', justifyContent: 'center' }}>
            {!revealed ? (
              <button
                className="glow-button"
                onClick={handleReveal}
                disabled={answered < totalQ}
                style={{ minWidth: '200px' }}
              >
                {answered < totalQ ? `Answer all ${totalQ} questions first` : 'Reveal Answers'}
              </button>
            ) : (
              <button
                className="glow-button"
                onClick={handleSubmitScore}
                disabled={submitting}
                style={{ minWidth: '200px' }}
              >
                {submitting ? 'Saving…' : (delayedScheduleId ? 'Submit Delayed Retention Result' : 'Submit & Calibrate Twin')}
              </button>
            )}
          </div>
          </>
        ) : (
          <div style={{
            padding: '2rem', borderRadius: 'var(--radius-2xl)',
            background: 'rgba(69,80,31,0.2)', border: '1px solid rgba(219,233,169,0.3)',
            textAlign: 'center',
          }}>
            <span className="material-symbols-outlined" style={{ fontSize: '3rem', color: 'var(--secondary-fixed)', display: 'block', marginBottom: '0.75rem' }}>check_circle</span>
            <p style={{ fontFamily: 'Newsreader, serif', fontSize: '2rem', color: 'var(--tertiary-fixed)', marginBottom: '0.5rem' }}>
              Score: {score}%
            </p>
            {delayedScheduleId && initialScore != null && (
              <p style={{ color: 'var(--secondary-fixed)', fontSize: '0.88rem', marginBottom: '0.5rem' }}>
                Delayed retention vs initial quiz: {Math.round(initialScore)}% → {score}% ({score - Math.round(initialScore) >= 0 ? '+' : ''}{score - Math.round(initialScore)} pts)
              </p>
            )}
            <p style={{ color: 'var(--on-surface-variant)', fontSize: '0.875rem', marginBottom: scheduledInfo ? '0.9rem' : '1.5rem' }}>{calibrateMsg}</p>
            {scheduledInfo && (
              <div style={{
                margin: '0 auto 1.5rem', maxWidth: 460, padding: '0.75rem 1rem', borderRadius: 10,
                background: 'rgba(191,205,143,0.12)', border: '1px solid rgba(219,233,169,0.28)',
                color: 'var(--secondary-fixed)', fontSize: '0.83rem',
              }}>
                Delayed retention check scheduled in <strong>{scheduledInfo.interval_days} day{scheduledInfo.interval_days === 1 ? '' : 's'}</strong>
                {scheduledInfo.scheduled_for ? ` (${scheduledInfo.scheduled_for})` : ''}. Find it on your Dashboard when due.
              </div>
            )}
            <div style={{ display: 'flex', gap: '1rem', justifyContent: 'center', flexWrap: 'wrap' }}>
              <Link to="/quiz-setup" className="glow-button">New Quiz</Link>
              <Link to="/dashboard" style={{
                padding: '0.875rem 1.75rem', border: '1px solid rgba(215,195,176,0.3)',
                borderRadius: 'var(--radius-xl)', color: 'var(--tertiary-fixed)',
                fontSize: '0.75rem', letterSpacing: '0.15em', textTransform: 'uppercase',
              }}>
                Dashboard
              </Link>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}

