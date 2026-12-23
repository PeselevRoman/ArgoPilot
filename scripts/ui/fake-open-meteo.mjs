// A fake Open-Meteo for the UI test. NOT the real service.
//
// Why it exists: the UI test must not reach the real forecast provider. This answers the
// forecast path the weather service calls (/v1/forecast) with a valid, fixed forecast in
// Open-Meteo's format, and writes one line per request to a log, so the test can show that
// the forecast came from here.
//
// Run:  node scripts/ui/fake-open-meteo.mjs <port> <logFile>
import { appendFileSync } from "node:fs";
import http from "node:http";
import { pathToFileURL } from "node:url";

const DAYS = 9;
const ET0_MM = 4.0;
const RAIN_MM = 0.0;

// The body Open-Meteo sends, for the nine days from today's UTC date. The key names are the
// ones services/weather-service/provider.py reads.
export function buildForecast(today) {
  const start = Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate());
  const time = [];
  for (let i = 0; i < DAYS; i++) {
    time.push(new Date(start + i * 86_400_000).toISOString().slice(0, 10));
  }
  return {
    utc_offset_seconds: 0,
    daily_units: {
      time: "iso8601",
      et0_fao_evapotranspiration: "mm",
      precipitation_sum: "mm",
    },
    daily: {
      time,
      et0_fao_evapotranspiration: Array(DAYS).fill(ET0_MM),
      precipitation_sum: Array(DAYS).fill(RAIN_MM),
    },
  };
}

// Answers GET /v1/forecast with today's forecast, logs every request, and 404s any other path.
export function createServer(logFile) {
  return http.createServer((request, response) => {
    appendFileSync(logFile, `${request.method} ${request.url}\n`);
    const path = new URL(request.url, "http://127.0.0.1").pathname;
    if (request.method === "GET" && path === "/v1/forecast") {
      response.writeHead(200, { "content-type": "application/json" });
      response.end(JSON.stringify(buildForecast(new Date())));
      return;
    }
    response.writeHead(404, { "content-type": "text/plain" });
    response.end("not found");
  });
}

// Start only when run directly, not when a test imports the functions.
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [port, logFile] = process.argv.slice(2);
  createServer(logFile).listen(Number(port), "127.0.0.1", () => {
    console.log(`fake Open-Meteo on http://127.0.0.1:${port}, log ${logFile}`);
  });
}
