import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const API = (process.env.API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
const here = path.dirname(fileURLToPath(import.meta.url));
const outDir = path.resolve(here, "../public/demo-api");

async function request(pathname, as = "json") {
  const response = await fetch(`${API}${pathname}`);
  if (!response.ok) {
    throw new Error(`${pathname} returned ${response.status}`);
  }
  return as === "text" ? response.text() : response.json();
}

async function exportListings() {
  const first = await request("/api/listings?limit=200&offset=0");
  const items = [...first.items];
  let offset = items.length;
  while (offset < first.total && first.items.length > 0) {
    const page = await request(`/api/listings?limit=200&offset=${offset}`);
    items.push(...page.items);
    offset += page.items.length;
    if (page.items.length === 0) break;
  }
  return { items, total: first.total, limit: items.length, offset: 0 };
}

async function main() {
  await mkdir(path.join(outDir, "listings"), { recursive: true });

  const listings = await exportListings();
  await writeFile(
    path.join(outDir, "listings.json"),
    `${JSON.stringify(listings, null, 2)}\n`,
    "utf8",
  );

  const areas = await request("/api/areas");
  await writeFile(
    path.join(outDir, "areas.json"),
    `${JSON.stringify(areas, null, 2)}\n`,
    "utf8",
  );

  const report = await request("/api/report.md", "text");
  await writeFile(path.join(outDir, "report.md"), report, "utf8");

  for (const listing of listings.items) {
    const detail = await request(`/api/listings/${encodeURIComponent(listing.listing_id)}`);
    await writeFile(
      path.join(outDir, "listings", `${listing.listing_id}.json`),
      `${JSON.stringify(detail, null, 2)}\n`,
      "utf8",
    );
  }

  console.log(
    `Exported ${listings.total} listings, ${areas.length} areas and the report from ${API} to ${outDir}`,
  );
}

main().catch((error) => {
  console.error(`Export failed: ${error.message}`);
  console.error("Start the API first: uvicorn rightmove.api:app --port 8000");
  process.exitCode = 1;
});
