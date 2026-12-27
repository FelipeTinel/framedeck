import { initializeCanvas, readPsd } from "ag-psd";
import { createSHA256 } from "hash-wasm";
import type { AllowedUploadMime } from "../api/types";

const CHUNK_SIZE = 4 * 1024 * 1024; // 4 MB slices
const MAX_PREVIEW_DIM = 2560;
const WEBP_QUALITY = 0.85;

// Allow ag-psd to instantiate canvases inside a Web Worker without DOM access.
initializeCanvas(
  (width: number, height: number) =>
    new OffscreenCanvas(width, height) as unknown as HTMLCanvasElement,
);

export type MediaWorkerRequest = {
  id: string;
  file: File;
};

export type MediaWorkerResponse =
  | {
      id: string;
      status: "ready";
      previewBlob: Blob;
      previewSha256: string;
      previewWidth: number;
      previewHeight: number;
      sourceSha256: string;
      sourceSize: number;
      sourceMime: AllowedUploadMime;
      sourceFilename: string;
    }
  | {
      id: string;
      status: "needs_manual_preview";
      sourceSha256: string;
      sourceSize: number;
      sourceMime: AllowedUploadMime;
      sourceFilename: string;
      reason?: string;
    }
  | {
      id: string;
      status: "error";
      error: string;
    };

function normalizeMime(file: File): AllowedUploadMime | null {
  const name = file.name.toLowerCase();
  if (name.endsWith(".psd")) return "image/vnd.adobe.photoshop";
  if (name.endsWith(".png")) return "image/png";
  if (name.endsWith(".jpg") || name.endsWith(".jpeg")) return "image/jpeg";
  if (name.endsWith(".webp")) return "image/webp";

  if (
    file.type === "image/vnd.adobe.photoshop" ||
    file.type === "image/png" ||
    file.type === "image/jpeg" ||
    file.type === "image/webp"
  ) {
    return file.type;
  }
  return null;
}

async function sha256Blob(blob: Blob): Promise<string> {
  const hasher = await createSHA256();
  hasher.init();
  for (let offset = 0; offset < blob.size; offset += CHUNK_SIZE) {
    const chunk = await blob.slice(offset, offset + CHUNK_SIZE).arrayBuffer();
    hasher.update(new Uint8Array(chunk));
  }
  return hasher.digest("hex");
}

async function renderPreviewWebp(
  source: CanvasImageSource,
  width: number,
  height: number,
): Promise<{ blob: Blob; width: number; height: number }> {
  const scale = Math.min(1, MAX_PREVIEW_DIM / Math.max(width, height));
  const targetWidth = Math.max(1, Math.round(width * scale));
  const targetHeight = Math.max(1, Math.round(height * scale));
  const canvas = new OffscreenCanvas(targetWidth, targetHeight);
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    throw new Error("Could not create 2D OffscreenCanvas context");
  }
  ctx.drawImage(source, 0, 0, targetWidth, targetHeight);
  const blob = await canvas.convertToBlob({
    type: "image/webp",
    quality: WEBP_QUALITY,
  });
  return { blob, width: targetWidth, height: targetHeight };
}

const workerScope = globalThis as unknown as {
  onmessage: ((event: MessageEvent<MediaWorkerRequest>) => void) | null;
  postMessage: (message: MediaWorkerResponse) => void;
};

workerScope.onmessage = async (event: MessageEvent<MediaWorkerRequest>) => {
  const { id, file } = event.data;
  const sourceMime = normalizeMime(file);

  if (!sourceMime) {
    workerScope.postMessage({
      id,
      status: "error",
      error: "Formato não suportado. Use .psd, .png, .jpg ou .webp.",
    });
    return;
  }

  try {
    const sourceSha256 = await sha256Blob(file);

    if (sourceMime === "image/vnd.adobe.photoshop") {
      try {
        const buffer = await file.arrayBuffer();
        const psd = readPsd(buffer, {
          skipLayerImageData: true,
          skipThumbnail: false,
        });
        const composite = psd.canvas as unknown as OffscreenCanvas | undefined;
        if (!composite || !composite.width || !composite.height) {
          workerScope.postMessage({
            id,
            status: "needs_manual_preview",
            sourceSha256,
            sourceSize: file.size,
            sourceMime,
            sourceFilename: file.name,
            reason: "PSD sem imagem composta embutida.",
          });
          return;
        }
        const preview = await renderPreviewWebp(
          composite,
          composite.width,
          composite.height,
        );
        const previewSha256 = await sha256Blob(preview.blob);
        workerScope.postMessage({
          id,
          status: "ready",
          previewBlob: preview.blob,
          previewSha256,
          previewWidth: preview.width,
          previewHeight: preview.height,
          sourceSha256,
          sourceSize: file.size,
          sourceMime,
          sourceFilename: file.name,
        });
      } catch (err) {
        workerScope.postMessage({
          id,
          status: "needs_manual_preview",
          sourceSha256,
          sourceSize: file.size,
          sourceMime,
          sourceFilename: file.name,
          reason: err instanceof Error ? err.message : "Falha ao ler preview do PSD.",
        });
      }
      return;
    }

    const bitmap = await createImageBitmap(file);
    try {
      const preview = await renderPreviewWebp(bitmap, bitmap.width, bitmap.height);
      const previewSha256 = await sha256Blob(preview.blob);
      workerScope.postMessage({
        id,
        status: "ready",
        previewBlob: preview.blob,
        previewSha256,
        previewWidth: preview.width,
        previewHeight: preview.height,
        sourceSha256,
        sourceSize: file.size,
        sourceMime,
        sourceFilename: file.name,
      });
    } finally {
      bitmap.close();
    }
  } catch (err) {
    workerScope.postMessage({
      id,
      status: "error",
      error: err instanceof Error ? err.message : "Erro ao processar ficheiro.",
    });
  }
};
