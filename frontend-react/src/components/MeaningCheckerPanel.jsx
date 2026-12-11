import { useEffect, useRef, useState } from 'react';
import { checkMeaning, reviseSimplification } from '../api';

const LABEL_META = {
  supported: {
    text: 'Supported',
    badgeClass: 'cs-badge cs-badge-supported',
    cardClass: 'claim-card',
  },
  contradicted: {
    text: 'Contradicted',
    badgeClass: 'cs-badge cs-badge-contradicted',
    cardClass: 'claim-card contradicted',
  },
  insufficiently_supported: {
    text: 'Insufficiently supported',
    badgeClass: 'cs-badge cs-badge-insufficient',
    cardClass: 'claim-card insufficient',
  },
};

function formatOverallStatus(status) {
  if (!status) return { text: 'Checked', cls: 'cs-badge' };
  const s = String(status).toLowerCase();
  if (s === 'supported' || s === 'verified' || s === 'pass' || s === 'faithful') {
    return { text: 'Meaning preserved', cls: 'cs-badge cs-badge-supported' };
  }
  if (s.includes('contradict') || s === 'fail' || s === 'flagged') {
    return { text: 'Contradictions detected', cls: 'cs-badge cs-badge-contradicted' };
  }
  return { text: status.replace(/_/g, ' '), cls: 'cs-badge cs-badge-insufficient' };
}

export default function MeaningCheckerPanel({
  simplifiedText = '',
  sourcePassages = null,
  subject = '',
  selectedFiles = [],
  topic = '',
  onRevisedText = null,
}) {
  const [checking, setChecking] = useState(false);
  const [revising, setRevising] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [statusMsg, setStatusMsg] = useState('');
  const lastRevisedTextRef = useRef(null);

  useEffect(() => {
    if (simplifiedText && simplifiedText === lastRevisedTextRef.current) {
      return;
    }
    setResult(null);
    setError('');
    setStatusMsg('');
  }, [simplifiedText]);

  if (!simplifiedText || !simplifiedText.trim()) {
    return null;
  }

  const handleCheckMeaning = async () => {
    setChecking(true);
    setError('');
    setStatusMsg('');
    try {
      const payload = {
        simplified_text: simplifiedText,
        subject: subject || undefined,
        selected_files: Array.isArray(selectedFiles) && selectedFiles.length ? selectedFiles : undefined,
        topic: topic || undefined,
      };
      if (Array.isArray(sourcePassages) && sourcePassages.length) {
        payload.source_passages = sourcePassages;
      }
      const res = await checkMeaning(payload);
      setResult(res.data);
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not check meaning against the textbook passages.');
    } finally {
      setChecking(false);
    }
  };

  const claims = Array.isArray(result?.claims) ? result.claims : [];
  const flaggedClaims = claims.filter((c) => c.label !== 'supported');
  const counts = result?.summary_counts || {
    supported: claims.filter((c) => c.label === 'supported').length,
    contradicted: claims.filter((c) => c.label === 'contradicted').length,
    insufficiently_supported: claims.filter((c) => c.label === 'insufficiently_supported').length,
  };

  const handleRevise = async () => {
    setRevising(true);
    setError('');
    setStatusMsg('');
    try {
      const payload = {
        simplified_text: simplifiedText,
        flagged_claims: flaggedClaims,
        topic: topic || undefined,
        subject: subject || undefined,
        selected_files: Array.isArray(selectedFiles) && selectedFiles.length ? selectedFiles : undefined,
      };
      if (Array.isArray(sourcePassages) && sourcePassages.length) {
        payload.source_passages = sourcePassages;
      }
      const res = await reviseSimplification(payload);
      const revised = res.data?.revised_text || res.data?.summary || '';
      const recheck = res.data?.check_result || res.data?.meaning_check || res.data?.verification || null;
      const changesSummary = res.data?.changes_summary || '';
      if (revised) {
        lastRevisedTextRef.current = revised;
        if (typeof onRevisedText === 'function') {
          onRevisedText(revised, recheck);
        }
      }
      if (recheck) {
        setResult(recheck);
      }
      setStatusMsg(
        changesSummary
          ? `Revision applied & re-checked: ${changesSummary}`
          : revised
            ? 'Flagged claims were revised against the textbook passages and re-checked.'
            : 'Revision completed.'
      );
    } catch (err) {
      setError(err?.response?.data?.error || 'Could not revise the simplification.');
    } finally {
      setRevising(false);
    }
  };

  const overall = formatOverallStatus(result?.overall_status);

  return (
    <div className="meaning-panel">
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '0.75rem' }}>
        <div>
          <p className="label-sm" style={{ color: 'var(--tertiary-fixed)' }}>
            TEXTBOOK MEANING-PRESERVATION CHECK
          </p>
          <p className="text-sm text-on-surface-variant" style={{ marginTop: '0.2rem' }}>
            Verify each claim in this summary against your retrieved textbook passages before studying it.
          </p>
        </div>
        <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
          <button
            type="button"
            className="secondary-button"
            onClick={handleCheckMeaning}
            disabled={checking || revising}
          >
            {checking ? 'Checking claims…' : result ? 'Re-check meaning' : 'Check meaning against textbook'}
          </button>
          {result && flaggedClaims.length > 0 && (
            <button
              type="button"
              className="glow-button"
              onClick={handleRevise}
              disabled={revising || checking}
            >
              {revising ? 'Revising & re-checking…' : 'Revise flagged claims & re-check'}
            </button>
          )}
        </div>
      </div>

      {error && <p className="msg-error" style={{ marginTop: 0 }}>{error}</p>}
      {statusMsg && <p className="msg-success" style={{ marginTop: 0 }}>{statusMsg}</p>}

      {result && (
        <>
          <div className="advisory-banner">
            {result.advisory_notice ||
              'Advisory check only: automated claim verification helps catch drift in numbers, negations, conditions, and terminology, but is not a guarantee of complete accuracy.'}
          </div>

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', alignItems: 'center' }}>
            <span className={overall.cls}>{overall.text}</span>
            <span className="cs-badge cs-badge-supported">
              {counts.supported ?? 0} supported
            </span>
            <span className="cs-badge cs-badge-contradicted">
              {counts.contradicted ?? 0} contradicted
            </span>
            <span className="cs-badge cs-badge-insufficient">
              {counts.insufficiently_supported ?? 0} insufficiently supported
            </span>
            {result.engine_used && (
              <span className="cs-badge cs-badge-muted">
                Engine: {result.engine_used}
              </span>
            )}
          </div>

          {claims.length === 0 ? (
            <p className="text-sm text-on-surface-variant">
              No atomic factual claims were extracted from this text.
            </p>
          ) : (
            <div style={{ display: 'grid', gap: '0.65rem' }}>
              {claims.map((item, idx) => {
                const meta = LABEL_META[item.label] || LABEL_META.insufficiently_supported;
                const confidencePct =
                  typeof item.confidence === 'number'
                    ? `${Math.round(item.confidence <= 1 ? item.confidence * 100 : item.confidence)}%`
                    : null;
                const flags = Array.isArray(item.flags) ? item.flags : [];

                return (
                  <div key={idx} className={meta.cardClass}>
                    <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-start', justifyContent: 'space-between', gap: '0.5rem' }}>
                      <p style={{ color: 'var(--primary)', fontSize: '0.92rem', flex: '1 1 260px' }}>
                        {item.claim}
                      </p>
                      <div style={{ display: 'flex', gap: '0.4rem', alignItems: 'center', flexWrap: 'wrap' }}>
                        <span className={meta.badgeClass}>
                          {meta.text}{confidencePct ? ` · ${confidencePct}` : ''}
                        </span>
                      </div>
                    </div>

                    {item.reason && (
                      <p className="text-xs text-on-surface-variant">{item.reason}</p>
                    )}

                    {flags.length > 0 && (
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem' }}>
                        {flags.map((flag, fIdx) => {
                          const label = typeof flag === 'string'
                            ? flag
                            : `${flag.type ? `[${flag.type}] ` : ''}${flag.message || ''}`;
                          return (
                            <span key={fIdx} className="claim-flag">
                              {label}
                            </span>
                          );
                        })}
                      </div>
                    )}

                    {item.evidence_sentence && (
                      <details style={{ marginTop: '0.15rem' }}>
                        <summary className="text-xs" style={{ color: 'var(--tertiary-fixed)' }}>
                          View source textbook evidence
                          {item.source_page != null ? ` (Page ${item.source_page})` : ''}
                        </summary>
                        <p
                          className="text-xs text-on-surface-variant"
                          style={{
                            marginTop: '0.45rem',
                            padding: '0.6rem 0.75rem',
                            borderRadius: '0.55rem',
                            background: 'rgba(10, 13, 9, 0.55)',
                            borderLeft: '2px solid var(--secondary)',
                          }}
                        >
                          “{item.evidence_sentence}”
                          {item.source_page != null && (
                            <span style={{ display: 'block', marginTop: '0.25rem', color: 'var(--outline)' }}>
                              Source page: {item.source_page}
                            </span>
                          )}
                        </p>
                      </details>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}
    </div>
  );
}
