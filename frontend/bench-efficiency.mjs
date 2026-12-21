// Receives the projection produced by python -m scripts.bench_efficiency.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createServer } from "vite";

const data = JSON.parse(readFileSync(0, "utf8"));
const buildings = Object.keys(data.buildings).map(id => ({ id }));
const vite = await createServer({ configFile: false, server: { middlewareMode: true, hmr: false } });
try {
  const { rank } = await vite.ssrLoadModule("/src/analysis/score.ts");
  const presets = Object.keys(data.presets);
  const timings = [];
  for (let i = 0; i < 250; i++) {
    const name = presets[i % presets.length];
    const start = performance.now();
    const result = rank(buildings, data, name, data.presets[name].weights, "efficiency", "catalog");
    const elapsed = performance.now() - start;
    assert.equal(result.count, 400);
    assert.equal(result.population, 1100);
    assert.equal(result.byId.size, buildings.length);
    assert(result.rows.every(row => Number.isFinite(row.percentile)));
    if (i >= 50) timings.push(elapsed);
  }
  timings.sort((a, b) => a - b);
  console.log(JSON.stringify({ switches: timings.length, median_ms: timings[99], p95_ms: timings[189] }));
} finally {
  await vite.close();
}
