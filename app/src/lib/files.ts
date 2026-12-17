import { bytesToB64 } from "../audio/pcm";

export const MAX_UPLOAD_BYTES = 25_000_000; // same limit as the engine (config.UPLOAD_MAX_BYTES)

export class FileProblem extends Error {}

export async function readFileB64(file: File, max = MAX_UPLOAD_BYTES): Promise<string> {
  if (file.size === 0) throw new FileProblem(`${file.name} is empty. Pick another file.`);
  if (file.size > max) throw new FileProblem(`${file.name} is over ${Math.round(max / 1_000_000)} MB. Pick a smaller file or take a screenshot instead.`);
  return bytesToB64(new Uint8Array(await file.arrayBuffer()));
}

export const isImage = (f: File): boolean => /^image\//.test(f.type) || /\.(png|jpe?g|webp|gif|bmp|heic)$/i.test(f.name);
