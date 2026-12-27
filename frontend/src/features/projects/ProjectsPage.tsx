import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest } from "../../api/client";
import type { ProjectOut, ProjectSummaryOut } from "../../api/types";
import { useAuth } from "../auth/AuthContext";

export function ProjectsPage() {
  const { user, logout, logoutAll } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const projectsQuery = useQuery({
    queryKey: ["projects"],
    queryFn: () => apiRequest<ProjectSummaryOut[]>("/projects"),
  });

  const createProject = useMutation({
    mutationFn: () =>
      apiRequest<ProjectOut>("/projects", {
        method: "POST",
        body: JSON.stringify({
          name: name.trim(),
          description: description.trim() || null,
        }),
      }),
    onSuccess: (created) => {
      setName("");
      setDescription("");
      setFormError(null);
      void queryClient.invalidateQueries({ queryKey: ["projects"] });
      navigate(`/p/${created.id}`);
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : "Erro ao criar projeto.");
    },
  });

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    createProject.mutate();
  }

  async function handleLogout() {
    await logout();
    queryClient.clear();
    navigate("/login", { replace: true });
  }

  async function handleLogoutAll() {
    await logoutAll();
    queryClient.clear();
    navigate("/login", { replace: true });
  }

  return (
    <main className="p-4 max-w-3xl mx-auto space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b pb-3">
        <div>
          <h1 className="text-xl font-semibold">Projetos</h1>
          {user && <p className="text-sm">{user.display_name} ({user.email})</p>}
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={handleLogout} className="border px-3 py-1 text-sm">
            Sair
          </button>
          <button type="button" onClick={handleLogoutAll} className="border px-3 py-1 text-sm">
            Sair de todos os dispositivos
          </button>
        </div>
      </header>

      <section className="space-y-2">
        <h2 className="font-medium">Os seus projetos</h2>
        {projectsQuery.isLoading && <p className="text-sm">A carregar projetos...</p>}
        {projectsQuery.isError && (
          <p className="text-sm text-red-700">
            {projectsQuery.error instanceof Error
              ? projectsQuery.error.message
              : "Erro ao carregar projetos."}
          </p>
        )}
        {projectsQuery.data && projectsQuery.data.length === 0 && (
          <p className="text-sm">Nenhum projeto ainda.</p>
        )}
        <ul className="space-y-2">
          {projectsQuery.data?.map((project) => (
            <li key={project.id} className="border p-3 flex items-center justify-between gap-2">
              <div>
                <Link to={`/p/${project.id}`} className="font-medium underline">
                  {project.name}
                </Link>
                {project.description && <p className="text-sm">{project.description}</p>}
              </div>
              <span className="text-sm">{project.slug}</span>
            </li>
          ))}
        </ul>
      </section>

      <section className="space-y-2">
        <h2 className="font-medium">Novo projeto</h2>
        <form onSubmit={handleSubmit} className="border p-4 space-y-3">
          <div className="space-y-1">
            <label htmlFor="projectName" className="block text-sm">
              Nome
            </label>
            <input
              id="projectName"
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full border p-2"
            />
          </div>
          <div className="space-y-1">
            <label htmlFor="projectDesc" className="block text-sm">
              Descrição (opcional)
            </label>
            <input
              id="projectDesc"
              type="text"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              className="w-full border p-2"
            />
          </div>
          {formError && <p className="text-sm text-red-700">{formError}</p>}
          <button
            type="submit"
            disabled={createProject.isPending}
            className="border px-4 py-2"
          >
            {createProject.isPending ? "A criar..." : "Criar projeto"}
          </button>
        </form>
      </section>
    </main>
  );
}
