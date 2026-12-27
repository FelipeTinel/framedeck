import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiRequest } from "../../api/client";
import type { AssetOut, CollectionOut, ProjectTreeOut } from "../../api/types";
import { UploadForm } from "../uploader/UploadForm";

export function ProjectPage() {
  const { projectId = "" } = useParams();
  const queryClient = useQueryClient();

  const [collectionName, setCollectionName] = useState("");
  const [newAssetNames, setNewAssetNames] = useState<Record<string, string>>({});
  const [uploadAssetId, setUploadAssetId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const treeQuery = useQuery({
    queryKey: ["project-tree", projectId],
    queryFn: () => apiRequest<ProjectTreeOut>(`/projects/${projectId}/tree`),
    enabled: Boolean(projectId),
  });

  const refreshTree = () => {
    void queryClient.invalidateQueries({ queryKey: ["project-tree", projectId] });
  };

  const createCollection = useMutation({
    mutationFn: (name: string) =>
      apiRequest<CollectionOut>(`/projects/${projectId}/collections`, {
        method: "POST",
        body: JSON.stringify({ name }),
      }),
    onSuccess: () => {
      setCollectionName("");
      setError(null);
      refreshTree();
    },
    onError: (err) => {
      setError(err instanceof Error ? err.message : "Erro ao criar coleção.");
    },
  });

  const createAsset = useMutation({
    mutationFn: ({ collectionId, name }: { collectionId: string; name: string }) =>
      apiRequest<AssetOut>(`/collections/${collectionId}/assets`, {
        method: "POST",
        body: JSON.stringify({ name }),
      }),
    onSuccess: (_data, vars) => {
      setNewAssetNames((prev) => ({ ...prev, [vars.collectionId]: "" }));
      setError(null);
      refreshTree();
    },
    onError: (err) => {
      setError(err instanceof Error ? err.message : "Erro ao criar asset.");
    },
  });

  function handleCreateCollection(e: FormEvent) {
    e.preventDefault();
    const trimmed = collectionName.trim();
    if (!trimmed) return;
    createCollection.mutate(trimmed);
  }

  function handleCreateAsset(e: FormEvent, collectionId: string) {
    e.preventDefault();
    const trimmed = (newAssetNames[collectionId] ?? "").trim();
    if (!trimmed) return;
    createAsset.mutate({ collectionId, name: trimmed });
  }

  return (
    <main className="p-4 max-w-5xl mx-auto space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b pb-3">
        <div>
          <Link to="/projects" className="text-sm underline">
            ← Projetos
          </Link>
          <h1 className="text-xl font-semibold">
            {treeQuery.data?.name ?? `Projeto ${projectId}`}
          </h1>
        </div>
      </header>

      <form onSubmit={handleCreateCollection} className="flex flex-wrap gap-2 items-center">
        <input
          type="text"
          placeholder="Nova coleção (ex: Capítulo 01)"
          value={collectionName}
          onChange={(e) => setCollectionName(e.target.value)}
          className="border p-2"
        />
        <button type="submit" disabled={createCollection.isPending} className="border px-4 py-2">
          Criar coleção
        </button>
      </form>

      {error && <p className="text-sm text-red-700">{error}</p>}
      {treeQuery.isLoading && <p className="text-sm">A carregar árvore do projeto...</p>}
      {treeQuery.isError && (
        <p className="text-sm text-red-700">
          {treeQuery.error instanceof Error
            ? treeQuery.error.message
            : "Erro ao carregar projeto."}
        </p>
      )}

      <div className="space-y-6">
        {treeQuery.data?.collections.map((collection) => (
          <section key={collection.id} className="border p-4 space-y-4">
            <h2 className="text-lg font-medium">{collection.name}</h2>

            <div className="space-y-2">
              <p className="text-sm">Upload em lote (cria 1 asset por ficheiro):</p>
              <UploadForm
                projectId={projectId}
                collectionId={collection.id}
                onUploaded={refreshTree}
              />
            </div>

            <form
              onSubmit={(e) => handleCreateAsset(e, collection.id)}
              className="flex flex-wrap gap-2 items-center"
            >
              <input
                type="text"
                placeholder="Novo asset (ex: Página 01)"
                value={newAssetNames[collection.id] ?? ""}
                onChange={(e) =>
                  setNewAssetNames((prev) => ({
                    ...prev,
                    [collection.id]: e.target.value,
                  }))
                }
                className="border p-2 text-sm"
              />
              <button type="submit" disabled={createAsset.isPending} className="border px-3 py-2 text-sm">
                Criar asset
              </button>
            </form>

            {collection.assets.length === 0 ? (
              <p className="text-sm">Nenhum asset nesta coleção.</p>
            ) : (
              <ul className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-4">
                {collection.assets.map((asset) => {
                  const version = asset.current_version;
                  const stage = treeQuery.data?.workflow_stages.find(
                    (s) => s.key === asset.status,
                  );
                  return (
                    <li key={asset.id} className="border p-2 space-y-2">
                      {version?.preview_url ? (
                        <img
                          src={version.preview_url}
                          alt={asset.name}
                          className="w-full h-48 object-contain border"
                        />
                      ) : (
                        <div className="w-full h-48 border flex items-center justify-center text-sm">
                          Sem preview
                        </div>
                      )}
                      <div className="text-sm space-y-1">
                        <p className="font-medium">{asset.name}</p>
                        <p>
                          Etapa: {stage?.label ?? asset.status} |{" "}
                          {version ? `v${version.version_number}` : "sem versão"}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() =>
                          setUploadAssetId((prev) => (prev === asset.id ? null : asset.id))
                        }
                        className="border px-2 py-1 text-sm"
                      >
                        {uploadAssetId === asset.id ? "Fechar upload" : "Nova versão"}
                      </button>
                      {uploadAssetId === asset.id && (
                        <UploadForm
                          projectId={projectId}
                          collectionId={collection.id}
                          assetId={asset.id}
                          onUploaded={() => {
                            refreshTree();
                            setUploadAssetId(null);
                          }}
                        />
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        ))}
      </div>
    </main>
  );
}
