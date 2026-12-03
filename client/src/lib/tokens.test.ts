import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";
import { palette } from "./tokens";

const SRC = join(__dirname, "..");
const css = readFileSync(join(SRC, "app/globals.css"), "utf8");

/** Files allowed to hold colour literals: the two token sources. */
const TOKEN_SOURCES = new Set(["app/globals.css", "lib/tokens.ts"]);
/** shadcn's chart.tsx matches Recharts' default stroke attributes in selectors (not styling). */
const SELECTOR_ONLY = new Set(["components/ui/chart.tsx"]);

function walk(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = join(dir, name);
    if (statSync(full).isDirectory()) return name === "gen" ? [] : walk(full);
    return /\.(tsx?|css)$/.test(name) && !/\.test\.tsx?$/.test(name) ? [full] : [];
  });
}

describe("design tokens", () => {
  it("lib/tokens.ts palette matches the --mo-* variables in globals.css", () => {
    const declared = Object.fromEntries(
      [...css.matchAll(/--mo-([a-z0-9-]+):\s*(#[0-9a-f]{6})\s*;/gi)].map((m) => [
        m[1],
        m[2]?.toLowerCase(),
      ]),
    );
    expect(declared).toEqual(palette);
  });

  it("no ad-hoc colour literals outside the token sources", () => {
    const offenders = walk(SRC)
      .map((file) => relative(SRC, file))
      .filter((rel) => !TOKEN_SOURCES.has(rel) && !SELECTOR_ONLY.has(rel))
      .filter((rel) => {
        const text = readFileSync(join(SRC, rel), "utf8");
        return /#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b(?![\w-])|\brgba?\(|\bhsla?\(|\boklch\(/.test(
          text,
        );
      });
    expect(offenders).toEqual([]);
  });
});
