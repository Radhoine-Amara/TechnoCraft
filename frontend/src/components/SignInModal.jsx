import { AlertCircle, Loader2, Lock, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useAuth } from "../context/useAuth";

function SignInDialog({ expiredNotice, closeSignIn, login }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape" && !submitting) closeSignIn();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [submitting, closeSignIn]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!username.trim() || !password) {
      setError("Enter both username and password.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await login(username.trim(), password);
    } catch (err) {
      setError(err?.detail || err?.message || "Sign in failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="no-print fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="signin-modal-title"
      onClick={() => {
        if (!submitting) closeSignIn();
      }}
    >
      <div
        className="w-full max-w-md rounded-xl border border-line bg-ink-900 p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-line bg-ink-800 text-brass">
              <Lock className="h-4 w-4" aria-hidden />
            </div>
            <div>
              <h2 id="signin-modal-title" className="text-base font-semibold text-slate-100">
                Sign in to SATIM Ops
              </h2>
              <p className="text-xs text-slate-400">
                Sign in as a Supervisor or Category Manager.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={closeSignIn}
            disabled={submitting}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-ink-800 hover:text-slate-100 disabled:opacity-50"
            aria-label="Close sign-in modal"
          >
            <X className="h-4 w-4" aria-hidden />
          </button>
        </div>

        {expiredNotice ? (
          <div className="mt-4 flex items-start gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
            <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
            <span>{expiredNotice}</span>
          </div>
        ) : null}

        {error ? (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
          >
            <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
            <span>{error}</span>
          </div>
        ) : null}

        <form onSubmit={handleSubmit} className="mt-4 space-y-3">
          <div>
            <label htmlFor="signin-username" className="block text-xs font-medium text-slate-300">
              Username
            </label>
            <input
              id="signin-username"
              type="text"
              autoComplete="username"
              autoFocus
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              disabled={submitting}
              placeholder="supervisor or manager.retail"
              className="mt-1 w-full rounded-lg border border-line bg-ink-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:border-brass focus:outline-none disabled:opacity-60"
            />
          </div>

          <div>
            <label htmlFor="signin-password" className="block text-xs font-medium text-slate-300">
              Password
            </label>
            <input
              id="signin-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={submitting}
              placeholder="Enter password"
              className="mt-1 w-full rounded-lg border border-line bg-ink-950 px-3 py-2 text-sm text-slate-100 placeholder:text-slate-500 focus:border-brass focus:outline-none disabled:opacity-60"
            />
          </div>

          <div className="rounded-lg border border-line/70 bg-ink-850/60 px-3 py-2 text-[11px] text-slate-400">
            <span className="font-medium text-slate-300">Available roles:</span>{" "}
            <span className="font-mono text-slate-200">supervisor</span> (full pipeline control) or{" "}
            <span className="font-mono text-slate-200">manager.&lt;category&gt;</span> (telecom,
            electronics, food, groceries, health, retail, travel).
          </div>

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={closeSignIn}
              disabled={submitting}
              className="rounded-lg border border-line bg-ink-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-ink-700 disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-1.5 rounded-lg bg-brass px-3.5 py-1.5 text-xs font-semibold text-ink-950 hover:brightness-110 disabled:opacity-60"
            >
              {submitting ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> : null}
              {submitting ? "Signing in…" : "Sign in"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default function SignInModal() {
  const { signInOpen, expiredNotice, closeSignIn, login } = useAuth();
  if (!signInOpen) return null;
  return <SignInDialog expiredNotice={expiredNotice} closeSignIn={closeSignIn} login={login} />;
}
