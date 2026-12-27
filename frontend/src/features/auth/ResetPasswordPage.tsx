import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { apiRequest } from "../../api/client";

export function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const [token, setToken] = useState(searchParams.get("token") ?? "");
  const [newPassword, setNewPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await apiRequest<void>("/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({
          token: token.trim(),
          new_password: newPassword,
        }),
      });
      setDone(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao redefinir senha.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="p-4 max-w-sm mx-auto space-y-4">
      <h1 className="text-xl font-semibold">Redefinir senha</h1>
      {done ? (
        <div className="border p-4 space-y-2">
          <p className="text-sm">Senha atualizada. Todas as sessões anteriores foram encerradas.</p>
          <Link to="/login" className="underline text-sm">
            Voltar para entrar
          </Link>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-3 border p-4">
          <div className="space-y-1">
            <label htmlFor="token" className="block text-sm">
              Token de reset
            </label>
            <input
              id="token"
              type="text"
              required
              value={token}
              onChange={(e) => setToken(e.target.value)}
              className="w-full border p-2"
            />
          </div>
          <div className="space-y-1">
            <label htmlFor="newPassword" className="block text-sm">
              Nova senha (mín. 10 caracteres)
            </label>
            <input
              id="newPassword"
              type="password"
              required
              minLength={10}
              maxLength={128}
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="w-full border p-2"
            />
          </div>
          {error && <p className="text-sm text-red-700">{error}</p>}
          <button type="submit" disabled={submitting} className="border px-4 py-2">
            {submitting ? "A atualizar..." : "Atualizar senha"}
          </button>
        </form>
      )}
    </main>
  );
}
