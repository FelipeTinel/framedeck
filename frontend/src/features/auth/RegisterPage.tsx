import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useAuth } from "./AuthContext";

export function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  const [inviteToken, setInviteToken] = useState(searchParams.get("invite") ?? "");
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await register({
        invite_token: inviteToken.trim(),
        display_name: displayName.trim(),
        email: email.trim(),
        password,
      });
      navigate("/projects", { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao registar.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="p-4 max-w-sm mx-auto space-y-4">
      <h1 className="text-xl font-semibold">Frame Deck — Registar com convite</h1>
      <form onSubmit={handleSubmit} className="space-y-3 border p-4">
        <div className="space-y-1">
          <label htmlFor="invite" className="block text-sm">
            Token de convite
          </label>
          <input
            id="invite"
            type="text"
            required
            value={inviteToken}
            onChange={(e) => setInviteToken(e.target.value)}
            className="w-full border p-2"
          />
        </div>
        <div className="space-y-1">
          <label htmlFor="displayName" className="block text-sm">
            Nome
          </label>
          <input
            id="displayName"
            type="text"
            required
            minLength={2}
            maxLength={80}
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            className="w-full border p-2"
          />
        </div>
        <div className="space-y-1">
          <label htmlFor="email" className="block text-sm">
            Email
          </label>
          <input
            id="email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="w-full border p-2"
          />
        </div>
        <div className="space-y-1">
          <label htmlFor="password" className="block text-sm">
            Senha (mín. 10 caracteres)
          </label>
          <input
            id="password"
            type="password"
            required
            minLength={10}
            maxLength={128}
            autoComplete="new-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full border p-2"
          />
        </div>
        {error && <p className="text-sm text-red-700">{error}</p>}
        <button type="submit" disabled={submitting} className="border px-4 py-2">
          {submitting ? "A criar..." : "Criar conta"}
        </button>
      </form>
      <p className="text-sm">
        Já tem conta?{" "}
        <Link to="/login" className="underline">
          Entrar
        </Link>
      </p>
    </main>
  );
}
