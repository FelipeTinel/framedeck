import { useEffect, useRef, useState } from "react";
import { apiRequest } from "../../api/client";
import type {
  AllowedUploadMime,
  AssetOut,
  AssetVersionOut,
  PresignUploadResponse,
} from "../../api/types";
import type { MediaWorkerRequest, MediaWorkerResponse } from "../../workers/mediaWorker";

const FORBIDDEN_XHR_HEADERS = new Set(["host", "content-length", "connection"]);

interface UploadItem {
  localId: string;
  file: File;
  status: "queued" | "processing" | "needs_manual_preview" | "uploading" | "done" | "error" | "canceled";
  progress: number;
  error?: string;
  note?: string;
  targetAssetId?: string;
  sourceMeta?: { sha256: string; size: number; mime: AllowedUploadMime; filename: string };
  manualPreviewFile?: File;
}

interface UploadFormProps {
  projectId: string;
  collectionId: string;
  assetId?: string;
  onUploaded?: () => void;
}

function putBlobWithXhr(
  url: string,
  blob: Blob,
  headers: Record<string, string>,
  signal: AbortSignal,
  onProgress: (ratio: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url, true);
    for (const [key, value] of Object.entries(headers)) {
      if (!FORBIDDEN_XHR_HEADERS.has(key.toLowerCase())) xhr.setRequestHeader(key, value);
    }
    const onAbort = () => xhr.abort();
    signal.addEventListener("abort", onAbort, { once: true });
    xhr.upload.onprogress = (e) => e.lengthComputable && e.total > 0 && onProgress(e.loaded / e.total);
    xhr.onload = () => {
      signal.removeEventListener("abort", onAbort);
      xhr.status >= 200 && xhr.status < 300 ? (onProgress(1), resolve()) : reject(new Error(`Upload falhou (${xhr.status})`));
    };
    xhr.onerror = () => (signal.removeEventListener("abort", onAbort), reject(new Error("Erro de rede no upload direto.")));
    xhr.onabort = () => (signal.removeEventListener("abort", onAbort), reject(new DOMException("Cancelado.", "AbortError")));
    xhr.send(blob);
  });
}

export function UploadForm({ projectId, collectionId, assetId, onUploaded }: UploadFormProps) {
  const [items, setItems] = useState<UploadItem[]>([]);
  const [changelog, setChangelog] = useState("");
  const workerRef = useRef<Worker | null>(null);
  const pendingRef = useRef(new Map<string, (res: MediaWorkerResponse) => void>());
  const controllersRef = useRef(new Map<string, AbortController>());

  useEffect(() => {
    const worker = new Worker(new URL("../../workers/mediaWorker.ts", import.meta.url), { type: "module" });
    workerRef.current = worker;
    worker.onmessage = (e: MessageEvent<MediaWorkerResponse>) => {
      pendingRef.current.get(e.data.id)?.(e.data);
      pendingRef.current.delete(e.data.id);
    };
    return () => {
      controllersRef.current.forEach((c) => c.abort());
      controllersRef.current.clear();
      pendingRef.current.clear();
      worker.terminate();
      workerRef.current = null;
    };
  }, []);

  const updateItem = (localId: string, patch: Partial<UploadItem>) =>
    setItems((prev) => prev.map((it) => (it.localId === localId ? { ...it, ...patch } : it)));

  const runWorker = (file: File) =>
    new Promise<MediaWorkerResponse>((resolve, reject) => {
      if (!workerRef.current) return reject(new Error("Worker indisponível."));
      const id = crypto.randomUUID();
      pendingRef.current.set(id, resolve);
      workerRef.current.postMessage({ id, file } satisfies MediaWorkerRequest);
    });

  async function presignAndUpload(
    blob: Blob,
    sha256: string,
    mimeType: AllowedUploadMime,
    signal: AbortSignal,
    onProgress: (ratio: number) => void,
  ) {
    const presign = await apiRequest<PresignUploadResponse>("/uploads/presign", {
      method: "POST",
      body: JSON.stringify({ project_id: projectId, sha256, size_bytes: blob.size, mime_type: mimeType }),
      signal,
    });
    if (presign.already_exists || !presign.put_url) return onProgress(1);
    await putBlobWithXhr(presign.put_url, blob, presign.required_headers ?? {}, signal, onProgress);
  }

  async function processOne(item: UploadItem, manualOverride?: File) {
    const controller = new AbortController();
    controllersRef.current.set(item.localId, controller);
    try {
      updateItem(item.localId, { status: "processing", progress: 0, error: undefined, note: undefined });

      const manualFile = manualOverride ?? item.manualPreviewFile;
      let preview: { blob: Blob; sha256: string; width: number; height: number };
      let sourceMeta = item.sourceMeta;

      if (manualFile && sourceMeta) {
        const res = await runWorker(manualFile);
        if (res.status !== "ready") throw new Error(res.status === "error" ? res.error : "Preview manual inválido.");
        preview = { blob: res.previewBlob, sha256: res.previewSha256, width: res.previewWidth, height: res.previewHeight };
      } else {
        const res = await runWorker(item.file);
        if (res.status === "error") throw new Error(res.error);
        sourceMeta = { sha256: res.sourceSha256, size: res.sourceSize, mime: res.sourceMime, filename: res.sourceFilename };
        if (res.status === "needs_manual_preview") {
          updateItem(item.localId, { status: "needs_manual_preview", sourceMeta, note: res.reason });
          return;
        }
        preview = { blob: res.previewBlob, sha256: res.previewSha256, width: res.previewWidth, height: res.previewHeight };
      }

      updateItem(item.localId, { status: "uploading", progress: 0, sourceMeta });
      const sameBlob = preview.sha256 === sourceMeta.sha256;
      const total = sameBlob ? preview.blob.size : preview.blob.size + sourceMeta.size;
      let previewBytes = 0;
      let sourceBytes = 0;
      const emit = () => updateItem(item.localId, { progress: total ? Math.round(((previewBytes + sourceBytes) / total) * 100) : 100 });

      await presignAndUpload(preview.blob, preview.sha256, "image/webp", controller.signal, (r) => {
        previewBytes = r * preview.blob.size;
        emit();
      });
      if (!sameBlob) {
        await presignAndUpload(item.file, sourceMeta.sha256, sourceMeta.mime, controller.signal, (r) => {
          sourceBytes = r * sourceMeta.size;
          emit();
        });
      }

      let targetAssetId = assetId ?? item.targetAssetId;
      if (!targetAssetId) {
        const name = sourceMeta.filename.replace(/\.[^.]+$/, "") || sourceMeta.filename;
        const created = await apiRequest<AssetOut>(`/collections/${collectionId}/assets`, {
          method: "POST",
          body: JSON.stringify({ name }),
          signal: controller.signal,
        });
        targetAssetId = created.id;
        updateItem(item.localId, { targetAssetId });
      }

      await apiRequest<AssetVersionOut>(`/assets/${targetAssetId}/versions`, {
        method: "POST",
        body: JSON.stringify({
          preview_sha256: preview.sha256,
          preview_width: preview.width,
          preview_height: preview.height,
          source_sha256: sourceMeta.sha256,
          source_filename: sourceMeta.filename,
          changelog: changelog.trim(),
          release_lock: true,
        }),
        signal: controller.signal,
      });

      updateItem(item.localId, { status: "done", progress: 100 });
      onUploaded?.();
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        updateItem(item.localId, { status: "canceled", error: "Cancelado." });
      } else {
        updateItem(item.localId, { status: "error", error: err instanceof Error ? err.message : "Erro no upload." });
      }
    } finally {
      controllersRef.current.delete(item.localId);
    }
  }

  async function handleSelectFiles(fileList: FileList | null) {
    if (!fileList || fileList.length === 0) return;
    const sorted = Array.from(fileList).sort((a, b) => a.name.localeCompare(b.name));
    const batch: UploadItem[] = sorted.map((file) => ({
      localId: crypto.randomUUID(),
      file,
      status: "queued",
      progress: 0,
    }));
    setItems((prev) => [...prev, ...batch]);
    // Process sequentially to avoid memory spikes on large .psd batches.
    for (const item of batch) {
      await processOne(item);
    }
  }

  return (
    <div className="space-y-3 border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <input
          type="file"
          multiple={!assetId}
          accept=".psd,.png,.jpg,.jpeg,.webp"
          onChange={(e) => {
            void handleSelectFiles(e.target.files);
            e.target.value = "";
          }}
        />
        <input
          type="text"
          placeholder="Changelog (opcional)"
          value={changelog}
          onChange={(e) => setChangelog(e.target.value)}
          className="border p-1 text-sm"
        />
      </div>

      {items.length > 0 && (
        <ul className="space-y-2 text-sm">
          {items.map((item) => (
            <li key={item.localId} className="border p-2 space-y-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span>
                  {item.file.name} — {item.status}
                  {item.status === "uploading" ? ` (${item.progress}%)` : ""}
                </span>
                <span className="flex gap-2">
                  {item.status === "uploading" && (
                    <button type="button" onClick={() => controllersRef.current.get(item.localId)?.abort()} className="border px-2 py-0.5">
                      Cancelar
                    </button>
                  )}
                  {(item.status === "error" || item.status === "canceled") && (
                    <button type="button" onClick={() => void processOne(item)} className="border px-2 py-0.5">
                      Tentar novamente
                    </button>
                  )}
                </span>
              </div>
              {item.status === "uploading" && <progress value={item.progress} max={100} className="w-full" />}
              {item.error && <p className="text-red-700">{item.error}</p>}
              {item.status === "needs_manual_preview" && (
                <div className="space-y-1">
                  <p>{item.note ?? "Este PSD não tem preview embutido — selecione o PNG correspondente."}</p>
                  <input
                    type="file"
                    accept=".png,.jpg,.jpeg,.webp"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) {
                        updateItem(item.localId, { manualPreviewFile: f });
                        void processOne(item, f);
                      }
                      e.target.value = "";
                    }}
                  />
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
