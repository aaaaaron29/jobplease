import { useState } from "react";
import { Briefcase, Lock } from "lucide-react";
import { ApiError, auth } from "../api";

export function LoginScreen({ onLoggedIn }: { onLoggedIn: () => void }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!password || busy) return;
    setBusy(true);
    setError(null);
    try {
      await auth.login(password);
      setPassword("");
      onLoggedIn();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Can't reach the server.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-h-full flex items-center justify-center px-4 py-12">
      <form onSubmit={submit} className="card w-full max-w-sm p-6 space-y-4">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-lg bg-accent text-white flex items-center justify-center">
            <Briefcase size={18} />
          </div>
          <div>
            <h1 className="text-lg font-semibold">Job Tracker</h1>
            <p className="text-xs text-muted">Sign in to continue</p>
          </div>
        </div>

        {/* Hidden username helps password managers save and fill this login. */}
        <input type="text" name="username" autoComplete="username" value="owner" readOnly hidden />

        <div>
          <label className="label" htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            className="input"
            autoComplete="current-password"
            autoFocus
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </div>

        {error && <p className="text-sm text-red-600" role="alert">{error}</p>}

        <button type="submit" className="btn-primary w-full" disabled={busy || !password}>
          <Lock size={14} /> {busy ? "Signing in..." : "Sign in"}
        </button>
      </form>
    </div>
  );
}
