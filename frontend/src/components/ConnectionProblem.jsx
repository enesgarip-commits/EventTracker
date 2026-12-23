import { LogoMark } from './Icons';

// Shown instead of the app when the server does not answer at the start. The
// log-in is kept, so nobody has to log in again after a short problem.
export default function ConnectionProblem({ onRetry }) {
  return (
    <main className="auth-page">
      <div className="auth-brand">
        <LogoMark />
        <span>EventTracker</span>
      </div>
      <section className="auth-card" aria-labelledby="connection-heading">
        <h1 id="connection-heading" className="auth-title">
          Can&apos;t connect
        </h1>
        <p role="alert">
          EventTracker is not answering right now. You are still logged in.
          Check your connection and try again.
        </p>
        <button
          type="button"
          className="btn-primary btn-block"
          onClick={onRetry}
        >
          Try again
        </button>
      </section>
    </main>
  );
}
