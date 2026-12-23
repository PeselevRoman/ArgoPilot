import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { buildForecast, createServer } from "./fake-open-meteo.mjs";

test("the forecast has nine consecutive days from today's UTC date, in mm", () => {
  const body = buildForecast(new Date("2026-12-23T10:00:00Z"));
  assert.equal(body.utc_offset_seconds, 0);
  assert.equal(body.daily_units.precipitation_sum, "mm");
  assert.equal(body.daily.time.length, 9);
  assert.equal(body.daily.time[0], "2026-12-23");
  assert.equal(body.daily.time[8], "2026-12-31");
  assert.equal(body.daily.et0_fao_evapotranspiration.length, 9);
  assert.equal(body.daily.precipitation_sum.length, 9);
});

test("the server answers the forecast path, logs the request and 404s other paths", async () => {
  const dir = mkdtempSync(join(tmpdir(), "fake-"));
  const log = join(dir, "requests.log");
  const server = createServer(log);
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  try {
    const ok = await fetch(`http://127.0.0.1:${port}/v1/forecast?latitude=31.2`);
    assert.equal(ok.status, 200);
    assert.equal((await ok.json()).daily.time.length, 9);
    const missing = await fetch(`http://127.0.0.1:${port}/nope`);
    assert.equal(missing.status, 404);
    assert.match(readFileSync(log, "utf8"), /^GET \/v1\/forecast\?latitude=31\.2$/m);
  } finally {
    server.close();
  }
});
