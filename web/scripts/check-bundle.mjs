import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";

const here = path.dirname(fileURLToPath(import.meta.url));
const dist = path.resolve(here, "../dist");
const assets = path.join(dist, "assets");
const html = await readFile(path.join(dist, "index.html"), "utf8");

const initialRefs = new Set(
  [...html.matchAll(/<(?:script|link)[^>]+(?:src|href)="([^"]+\.js)"/g)].map(
    (match) => match[1],
  ),
);
const initialFiles = [...initialRefs].map((ref) =>
  path.resolve(dist, ref.replace(/^\.\//, "")),
);
const initialGzip = (
  await Promise.all(initialFiles.map(async (file) => gzipSize(await readFile(file))))
).reduce((sum, size) => sum + size, 0);

const files = (await readdir(assets)).filter((file) => file.endsWith(".js"));
const chunks = await Promise.all(
  files.map(async (file) => {
    const data = await readFile(path.join(assets, file));
    return { file, raw: data.length, gzip: gzipSize(data) };
  }),
);
chunks.sort((a, b) => b.gzip - a.gzip);

const kb = (bytes) => `${(bytes / 1024).toFixed(1)} kB`;
const limit = 250 * 1024;

console.log(
  `Initial JS: ${kb(initialGzip)} gzip across ${initialFiles.length} file(s).`,
);
console.log(`Route and vendor chunks: ${chunks.length}. Largest: ${chunks[0]?.file} (${kb(chunks[0]?.gzip ?? 0)} gzip).`);
for (const chunk of chunks.slice(0, 8)) {
  console.log(`  ${chunk.file}  ${kb(chunk.raw)} raw  ${kb(chunk.gzip)} gzip`);
}

if (initialGzip > limit) {
  console.error(`Initial JS is over the ${kb(limit)} gzip limit.`);
  process.exitCode = 1;
}
if (chunks.length < 5) {
  console.error("Expected at least 5 route or vendor chunks; the split did not happen.");
  process.exitCode = 1;
}

function gzipSize(data) {
  return gzipSync(data, { level: 9 }).length;
}
