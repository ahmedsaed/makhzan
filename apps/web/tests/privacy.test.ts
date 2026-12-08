/**
 * The privacy page must say what the code does (lib/content/privacy.ts).
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  ACCESS_LOG_DAYS,
  BACKUP_DAYS,
  MCP_COUNT_HOURS,
  MCP_LOG_MB,
  privacyLead,
  privacySections,
} from "@/lib/content/privacy";
import { EMAIL_KEPT_DAYS, IP_HASH_KEPT_HOURS } from "@/lib/report";

const COPY = JSON.stringify([privacyLead, privacySections]);
const ROOT = join(__dirname, "..", "..", "..");

describe("the privacy page", () => {
  it("states purpose, what is kept and for how long", () => {
    expect(COPY).toContain(`Deleted ${EMAIL_KEPT_DAYS} days after you send it.`);
    expect(COPY).toContain(`Deleted after ${IP_HASH_KEPT_HOURS} hours`);
    // Scoped: the reports hold only the scrambled form; the log holds addresses.
    expect(COPY).not.toContain("We never store the address itself");
    expect(COPY).toContain("The reports themselves never hold your address");
    expect(COPY).toContain(`with IP addresses, for ${ACCESS_LOG_DAYS} days, then deletes it`);
    expect(COPY).toMatch(/correct the page/);
    expect(COPY).toMatch(/Law No\. 151 of 2020/);
    expect(COPY).toMatch(/no cookies/i);
  });

  it("keeps the same figures as the worker that enforces them", () => {
    const rules = readFileSync(join(ROOT, "packages/schemas/makhzan_schemas/reports.py"), "utf8");
    expect(rules).toContain(`EMAIL_KEPT = timedelta(days=${EMAIL_KEPT_DAYS})`);
    expect(rules).toContain(`IP_HASH_KEPT = timedelta(hours=${IP_HASH_KEPT_HOURS})`);
  });

  it("says what the backup script prunes, and that the newest backup is kept", () => {
    expect(COPY).toContain(
      `Each time, we delete backups more than ${BACKUP_DAYS} days old, keeping only the newest, so a backup can hold this information past the limits above until a newer one replaces it.`,
    );
    const prune = readFileSync(join(ROOT, "scripts/lib/prune.sh"), "utf8");
    expect(prune).toContain(`BACKUP_MAX_DAYS=${BACKUP_DAYS}`);
  });

  it("describes itself as the body does: no cookies of ours", () => {
    const page = readFileSync(join(__dirname, "..", "app/(site)/privacy/page.tsx"), "utf8");
    expect(page).toContain("no cookies of ours");
    expect(page).not.toMatch(/No account, no cookies;/);
  });

  it("names Cloudflare as handling every request, reports included", () => {
    expect(COPY).toMatch(/Every visit to makhzan passes through Cloudflare/);
    expect(COPY).toMatch(/Cloudflare handles every request to makhzan, reports included/);
    // Nothing still claims no one else is involved.
    expect(COPY).not.toMatch(/Your report goes only to our server/);
    expect(COPY).not.toMatch(/"No one\./);
  });

  it("keeps the crawling page free of Cloudflare", () => {
    const crawling = readFileSync(join(__dirname, "..", "lib/content/crawling.ts"), "utf8");
    expect(crawling).not.toMatch(/cloudflare/i);
  });

  it("says what the MCP endpoint keeps, as its code and service do", () => {
    expect(COPY).toContain("It never records your IP address.");
    expect(COPY).toContain(`at most ${MCP_COUNT_HOURS} hours for the daily limit`);
    expect(COPY).toContain(`most recent ${MCP_LOG_MB} MB of its log`);
    const limiter = readFileSync(join(ROOT, "apps/api/app/mcp/ratelimit.py"), "utf8");
    // The per-minute and daily windows' lifetimes, and the address hashed first.
    expect(limiter).toContain("// 60}\", 60)");
    expect(limiter).toContain(`// 86400}", ${MCP_COUNT_HOURS * 3600})`);
    expect(limiter).toContain("hashlib.sha256(self._salt + key.encode())");
    const server = readFileSync(join(ROOT, "apps/api/app/mcp/server.py"), "utf8");
    expect(server).toContain('"mcp tool=%s outcome=%s ms=%d agent=%r"');
    const compose = readFileSync(join(ROOT, "docker-compose.prod.yml"), "utf8");
    const mcp = compose.slice(compose.indexOf("\n  mcp:"), compose.indexOf("\n  ingestion:"));
    expect(mcp).toContain("--no-access-log");
    expect(mcp).toContain('max-size: "10m"');
    expect(mcp).toContain('max-file: "3"');
    expect(MCP_LOG_MB).toBe(10 * 3);
  });

  it("names no address but makhzan's own", () => {
    const addresses = new Set(COPY.match(/[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g));
    expect(addresses).toEqual(new Set(["crawler@makhzan.merope.dev"]));
  });
});
