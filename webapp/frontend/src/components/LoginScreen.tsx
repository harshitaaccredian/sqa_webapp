import React, { useState } from "react";
import { ArrowRight, Eye, EyeOff, Loader2, Lock, Mail, ShieldCheck } from "lucide-react";
import loginStudioImg from "../assets/images/login_studio.jpg";

interface LoginScreenProps {
  onLogin: (email: string, password: string) => Promise<void>;
  loading: boolean;
  error: string | null;
}

export const LoginScreen: React.FC<LoginScreenProps> = ({
  onLogin,
  loading,
  error,
}) => {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await onLogin(email.trim(), password);
  };

  return (
    <div className="grid min-h-screen w-full grid-cols-1 bg-slate-50 lg:grid-cols-12 dark:bg-[#0B0F17]">
      {/* Editorial studio visual panel */}
      <div className="relative hidden overflow-hidden bg-slate-900 lg:col-span-6 lg:flex lg:flex-col lg:justify-between xl:col-span-7">
        <img
          src={loginStudioImg}
          alt="Acoustic executive conversation studio"
          className="absolute inset-0 h-full w-full object-cover opacity-75"
        />
        <div className="absolute inset-0 bg-gradient-to-t from-slate-950/95 via-blue-950/40 to-slate-950/60" />

        <div className="relative z-10 flex items-center gap-2.5 p-10">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-600 text-white shadow-md">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div className="font-display text-xl font-bold tracking-tight text-white">
            Accredian QA
          </div>
        </div>

        <div className="relative z-10 max-w-xl p-10 pb-12">
          <h2 className="font-display text-3xl font-semibold leading-tight tracking-tight text-white [text-wrap:balance] xl:text-4xl">
            Every counseling conversation audited with clarity and precision.
          </h2>
          <p className="mt-4 text-sm leading-relaxed text-slate-200/90">
            Upload call recordings or pick from your call log, get clear quality scores and
            coaching notes, and track how your team is performing in one place.
          </p>
          <div className="mt-8 grid grid-cols-3 gap-6 border-t border-white/15 pt-6 text-white">
            <div>
              <div className="font-mono text-lg font-semibold tabular-nums text-sky-300">
                100 pt
              </div>
              <div className="mt-0.5 text-xs text-slate-300">Clear call scoring</div>
            </div>
            <div>
              <div className="font-mono text-lg font-semibold tabular-nums text-sky-300">
                Full History
              </div>
              <div className="mt-0.5 text-xs text-slate-300">Reports &amp; transcripts</div>
            </div>
            <div>
              <div className="font-mono text-lg font-semibold tabular-nums text-sky-300">
                Team Insights
              </div>
              <div className="mt-0.5 text-xs text-slate-300">Coaching &amp; trends</div>
            </div>
          </div>
        </div>
      </div>

      {/* Credentials sign-in panel */}
      <div className="flex flex-col items-center justify-center px-6 py-12 lg:col-span-6 xl:col-span-5">
        <div className="w-full max-w-sm">
          <div className="mb-8 flex items-center gap-2.5 lg:hidden">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-600 text-white">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div className="font-display text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
              Accredian QA
            </div>
          </div>

          <p className="text-xs font-semibold uppercase tracking-wider text-blue-600 dark:text-blue-400">
            Administrator Sign In
          </p>
          <h1 className="mt-2 font-display text-3xl font-bold tracking-tight text-slate-900 dark:text-white">
            Welcome back
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-slate-600 dark:text-slate-400">
            Sign in with your account to review calls, view reports, and track team performance.
          </p>

          <form onSubmit={handleSubmit} className="mt-7 space-y-4">
            <div>
              <label
                htmlFor="login-email"
                className="mb-1.5 block text-xs font-semibold text-slate-700 dark:text-slate-300"
              >
                Admin Email
              </label>
              <div className="relative">
                <Mail className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input
                  id="login-email"
                  type="email"
                  required
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="admin@accredian.com"
                  className="w-full rounded-lg border border-slate-200 bg-white py-2.5 pl-10 pr-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="login-password"
                className="mb-1.5 block text-xs font-semibold text-slate-700 dark:text-slate-300"
              >
                Password
              </label>
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input
                  id="login-password"
                  type={showPassword ? "text" : "password"}
                  required
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  className="w-full rounded-lg border border-slate-200 bg-white py-2.5 pl-10 pr-10 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            {error && (
              <div className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-xs font-medium text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="mt-2 flex w-full items-center justify-center gap-2 rounded-lg bg-blue-600 px-5 py-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {loading ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Signing in…
                </>
              ) : (
                <>
                  Sign In as Admin
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};
