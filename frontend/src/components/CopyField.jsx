import { useEffect, useRef, useState } from 'react';

function copyWithFallback(text) {
  const textarea = document.createElement('textarea');
  textarea.value = text;
  textarea.setAttribute('readonly', '');
  textarea.style.position = 'fixed';
  textarea.style.top = '0';
  textarea.style.left = '-9999px';
  document.body.appendChild(textarea);
  textarea.focus();
  textarea.select();
  textarea.setSelectionRange(0, text.length);
  let ok = false;
  try {
    ok = document.execCommand('copy');
  } finally {
    document.body.removeChild(textarea);
  }
  return ok;
}

// A read-only value with a Copy button, for passcodes and invite links (FR-6).
export default function CopyField({ label, value }) {
  const [copied, setCopied] = useState(false);
  const timerRef = useRef(null);
  const buttonRef = useRef(null);

  useEffect(() => {
    return () => {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
      }
    };
  }, []);

  async function handleCopy() {
    let ok = false;
    if (navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(value);
        ok = true;
      } catch {
        ok = false;
      }
    }
    if (!ok) {
      try {
        ok = copyWithFallback(value);
        buttonRef.current.focus();
      } catch {
        ok = false;
      }
    }
    setCopied(ok);
    if (ok) {
      if (timerRef.current) {
        clearTimeout(timerRef.current);
      }
      timerRef.current = setTimeout(() => setCopied(false), 2000);
    }
  }

  return (
    <div className="copy-field">
      <span className="copy-label">{label}</span>
      <div className="copy-row">
        <code className="copy-value">{value}</code>
        <button
          ref={buttonRef}
          type="button"
          className="btn-secondary"
          aria-label={copied ? undefined : `Copy ${label.toLowerCase()}`}
          onClick={handleCopy}
        >
          {copied ? 'Copied!' : 'Copy'}
        </button>
      </div>
      <p role="status" className="visually-hidden">
        {copied && `${label} copied`}
      </p>
    </div>
  );
}
