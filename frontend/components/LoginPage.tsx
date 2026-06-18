"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Brain, Loader2, Eye, EyeOff, ShieldCheck, ArrowLeft } from "lucide-react";
import { toast } from "sonner";
import { apiLogin, apiRegister, getOAuthUrl, verify2FA } from "@/lib/api";
import { setAuth, type AuthUser } from "@/lib/auth";

export function LoginPage({ onLogin }: { onLogin: (user: AuthUser) => void }) {
  const [twoFAState, setTwoFAState] = useState<{ tempToken: string; email: string } | null>(null);

  if (twoFAState) {
    return (
      <TwoFAView
        tempToken={twoFAState.tempToken}
        email={twoFAState.email}
        onLogin={onLogin}
        onBack={() => setTwoFAState(null)}
      />
    );
  }

  return (
    <div className="h-full flex flex-col bg-background">
      <div className="flex-1 flex items-center justify-center px-4">
        <div className="w-full max-w-sm space-y-6">
          {/* Logo */}
          <div className="flex flex-col items-center gap-3 text-center">
            <div className="w-12 h-12 rounded-xl bg-primary flex items-center justify-center">
              <Brain className="w-6 h-6 text-primary-foreground" />
            </div>
            <div>
              <h1 className="text-xl font-bold">DocMind</h1>
              <p className="text-sm text-muted-foreground">RAG Document Intelligence</p>
            </div>
          </div>

          {/* Auth tabs */}
          <Tabs defaultValue="login" className="w-full">
            <TabsList className="w-full">
              <TabsTrigger value="login" className="flex-1">Login</TabsTrigger>
              <TabsTrigger value="register" className="flex-1">Register</TabsTrigger>
            </TabsList>
            <TabsContent value="login">
              <LoginForm onLogin={onLogin} onTwoFARequired={setTwoFAState} />
            </TabsContent>
            <TabsContent value="register">
              <RegisterForm onLogin={onLogin} />
            </TabsContent>
          </Tabs>

          {/* OAuth */}
          <div className="space-y-3">
            <div className="relative flex items-center gap-3">
              <div className="flex-1 h-px bg-border" />
              <span className="text-xs text-muted-foreground shrink-0">or continue with</span>
              <div className="flex-1 h-px bg-border" />
            </div>
            <button
              onClick={() => { window.location.href = getOAuthUrl("google"); }}
              className="w-full flex items-center justify-center gap-3 rounded-md border border-border bg-background px-4 py-2.5 text-sm font-medium hover:bg-muted/50 transition-colors"
            >
              <svg viewBox="0 0 24 24" className="w-4 h-4" aria-hidden="true">
                <path d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" fill="#4285F4"/>
                <path d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" fill="#34A853"/>
                <path d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l3.66-2.84z" fill="#FBBC05"/>
                <path d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" fill="#EA4335"/>
              </svg>
              Continue with Google
            </button>
            <button
              onClick={() => { window.location.href = getOAuthUrl("github"); }}
              className="w-full flex items-center justify-center gap-3 rounded-md border border-border bg-background px-4 py-2.5 text-sm font-medium hover:bg-muted/50 transition-colors"
            >
              <svg viewBox="0 0 24 24" className="w-4 h-4 fill-current" aria-hidden="true">
                <path d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.531 1.032 1.531 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0112 6.844c.85.004 1.705.115 2.504.337 1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.019 10.019 0 0022 12.017C22 6.484 17.522 2 12 2z"/>
              </svg>
              Continue with GitHub
            </button>
          </div>
        </div>
      </div>

      {/* Footer */}
      <footer className="shrink-0 border-t border-border px-6 py-4">
        <div className="max-w-3xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-3">
          <div className="flex items-center gap-2 flex-wrap justify-center">
            {[
              { label: "Llama 3.3-70B", dot: "bg-blue-400" },
              { label: "BGE-M3 Embeddings", dot: "bg-purple-400" },
              { label: "Qdrant", dot: "bg-green-400" },
              { label: "FastAPI", dot: "bg-teal-400" },
            ].map(({ label, dot }) => (
              <span
                key={label}
                className="flex items-center gap-1.5 text-[11px] text-muted-foreground bg-secondary px-2.5 py-1 rounded-full"
              >
                <span className={`w-1.5 h-1.5 rounded-full ${dot}`} />
                {label}
              </span>
            ))}
          </div>
          <p className="text-[11px] text-muted-foreground whitespace-nowrap">
            © {new Date().getFullYear()} DocMind · Built with RAG
          </p>
        </div>
      </footer>
    </div>
  );
}

// ── 2FA verification screen ───────────────────────────────────────────────────

function TwoFAView({
  tempToken,
  email,
  onLogin,
  onBack,
}: {
  tempToken: string;
  email: string;
  onLogin: (user: AuthUser) => void;
  onBack: () => void;
}) {
  const [code, setCode] = useState("");
  const [loading, setLoading] = useState(false);

  const submit = async () => {
    if (code.length !== 6 || loading) return;
    setLoading(true);
    try {
      const user = await verify2FA(tempToken, code);
      setAuth(user);
      onLogin(user);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Verification failed");
      setCode("");
    } finally {
      setLoading(false);
    }
  };

  const onKey = (e: React.KeyboardEvent) => { if (e.key === "Enter") submit(); };

  return (
    <div className="h-full flex items-center justify-center px-4 bg-background">
      <div className="w-full max-w-sm space-y-6">
        {/* Logo */}
        <div className="flex flex-col items-center gap-3 text-center">
          <div className="w-12 h-12 rounded-xl bg-primary flex items-center justify-center">
            <ShieldCheck className="w-6 h-6 text-primary-foreground" />
          </div>
          <div>
            <h1 className="text-xl font-bold">Two-factor authentication</h1>
            <p className="text-sm text-muted-foreground mt-1">
              Logging in as <span className="font-medium text-foreground">{email}</span>
            </p>
          </div>
        </div>

        <div className="space-y-4">
          <p className="text-sm text-muted-foreground text-center">
            Enter the 6-digit code from your authenticator app.
          </p>
          <Input
            type="text"
            inputMode="numeric"
            pattern="[0-9]*"
            maxLength={6}
            placeholder="000000"
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
            onKeyDown={onKey}
            disabled={loading}
            autoFocus
            className="text-center text-2xl tracking-[0.5em] font-mono h-14"
          />
          <Button
            className="w-full"
            disabled={loading || code.length !== 6}
            onClick={submit}
          >
            {loading ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : null}
            Verify
          </Button>
          <button
            onClick={onBack}
            className="w-full flex items-center justify-center gap-1.5 text-xs text-muted-foreground hover:text-foreground transition-colors py-1"
          >
            <ArrowLeft className="w-3 h-3" /> Back to login
          </button>
        </div>
      </div>
    </div>
  );
}

// ── Login form ────────────────────────────────────────────────────────────────

function LoginForm({
  onLogin,
  onTwoFARequired,
}: {
  onLogin: (user: AuthUser) => void;
  onTwoFARequired: (state: { tempToken: string; email: string }) => void;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

  const submit = async () => {
    if (!email || !password) return;
    setLoading(true);
    try {
      const result = await apiLogin(email, password);
      if (result.requires_2fa) {
        onTwoFARequired({ tempToken: result.temp_token, email });
        return;
      }
      const user: AuthUser = {
        token: result.token,
        user_id: result.user_id,
        username: result.username,
        email: result.email,
        role: result.role as AuthUser["role"],
      };
      setAuth(user);
      onLogin(user);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Login failed");
    } finally {
      setLoading(false);
    }
  };

  const onKey = (e: React.KeyboardEvent) => { if (e.key === "Enter") submit(); };

  return (
    <div className="space-y-3 mt-4">
      <Input
        type="email"
        placeholder="Email"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
        onKeyDown={onKey}
        disabled={loading}
        autoComplete="off"
        autoFocus
      />
      <div className="relative">
        <Input
          type={showPassword ? "text" : "password"}
          placeholder="Password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          onKeyDown={onKey}
          disabled={loading}
          autoComplete="new-password"
          className="pr-10"
        />
        <button
          type="button"
          onClick={() => setShowPassword((v) => !v)}
          className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
          tabIndex={-1}
        >
          {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
        </button>
      </div>
      <Button className="w-full" disabled={loading || !email || !password} onClick={submit}>
        {loading ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : null}
        Login
      </Button>
    </div>
  );
}

// ── Register form ─────────────────────────────────────────────────────────────

function RegisterForm({ onLogin }: { onLogin: (user: AuthUser) => void }) {
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

  const submit = async () => {
    if (!email || !password) return;
    setLoading(true);
    try {
      const user = await apiRegister(email, password, firstName.trim() || undefined, lastName.trim() || undefined);
      setAuth(user);
      toast.success(`Welcome, ${user.username}!`);
      onLogin(user);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Registration failed");
    } finally {
      setLoading(false);
    }
  };

  const onKey = (e: React.KeyboardEvent) => { if (e.key === "Enter") submit(); };

  return (
    <div className="space-y-3 mt-4">
      <div className="grid grid-cols-2 gap-2">
        <Input
          placeholder="First name"
          value={firstName}
          onChange={(e) => setFirstName(e.target.value)}
          onKeyDown={onKey}
          disabled={loading}
          autoFocus
        />
        <Input
          placeholder="Last name"
          value={lastName}
          onChange={(e) => setLastName(e.target.value)}
          onKeyDown={onKey}
          disabled={loading}
        />
      </div>
      <Input
        type="email"
        placeholder="Email"
        value={email}
        onChange={(e) => setEmail(e.target.value)}
        onKeyDown={onKey}
        disabled={loading}
        autoComplete="off"
      />
      <div className="relative">
        <Input
          type={showPassword ? "text" : "password"}
          placeholder="Password (min 6 chars)"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          onKeyDown={onKey}
          disabled={loading}
          autoComplete="new-password"
          className="pr-10"
        />
        <button
          type="button"
          onClick={() => setShowPassword((v) => !v)}
          className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
          tabIndex={-1}
        >
          {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
        </button>
      </div>
      <Button className="w-full" disabled={loading || !email || !password} onClick={submit}>
        {loading ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : null}
        Create Account
      </Button>
    </div>
  );
}
