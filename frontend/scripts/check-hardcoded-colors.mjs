#!/usr/bin/env node
/**
 * Hardcoded-colour audit / guard.
 *
 *   node scripts/check-hardcoded-colors.mjs            -> prints per-file counts, exit 1 if any covered file has > 0
 *   node scripts/check-hardcoded-colors.mjs --report   -> prints counts + every offending line, exit 0
 *   node scripts/check-hardcoded-colors.mjs --json out.json
 *
 * "Hardcoded colour" = hex / rgb() / rgba() / hsl() literals, tailwind palette classes
 * (bg-white, bg-slate-900, text-white, text-gray-500, border-indigo-500/30 ...), and
 * opacity-modified text (text-*\/NN, opacity-NN on text).
 * Token definitions (ThemeContext.tsx, theme.css) and Question Paper Studio are excluded.
 * A line can opt out with a trailing  // color-ok: <reason>   comment.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "src");
const EXCLUDE = [
  /[\\/]app[\\/]context[\\/]ThemeContext\.tsx$/,
  /[\\/]app[\\/]contexts[\\/]ThemeContext\.tsx$/,
  /[\\/]app[\\/]screens[\\/]QuestionPaperScreen\.tsx$/,
  /[\\/]app[\\/]components[\\/]ui[\\/]/,          // shadcn primitives: token driven
  /[\\/]app[\\/]components[\\/]figma[\\/]/,
  /[\\/]styles[\\/]/,
  /[\\/]imports[\\/]/,
];

const PALETTE = "slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose";
const UTIL = "bg|text|border|from|to|via|ring|divide|fill|stroke|outline|shadow|placeholder|caret|accent|decoration";
const RULES = [
  ["hex", /#[0-9a-fA-F]{8}\b|#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3,4}\b(?![\w-])/g],
  ["rgb/hsl", /\b(?:rgb|rgba|hsl|hsla)\(/g],
  ["tw-palette", new RegExp(`(?<![\\w-])(?:dark:|hover:|focus:|group-hover:)*(?:${UTIL})-(?:${PALETTE})-\\d{2,3}(?:\\/\\d+)?(?![\\w-])`, "g")],
  ["tw-bw", new RegExp(`(?<![\\w-])(?:dark:|hover:|focus:|group-hover:)*(?:${UTIL})-(?:white|black)(?:\\/\\d+)?(?![\\w-])`, "g")],
  ["opacity-text", /(?<![\w-])text-opacity-\d+|(?<![\w-])opacity-(?:[1-9]\d?)(?![\w-])/g],
];
// "#" inside urls / anchors / css ids is not a colour
const NOT_COLOR_CONTEXT = /href=["']#|url\(#|id=["']#|\bnavigate\(["']#/;

function walk(dir, out = []) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p, out);
    else if (/\.(tsx|ts|css)$/.test(e.name)) out.push(p);
  }
  return out;
}

export function scan() {
  const result = [];
  for (const file of walk(ROOT)) {
    if (EXCLUDE.some((r) => r.test(file))) continue;
    const lines = fs.readFileSync(file, "utf8").split(/\r?\n/);
    const hits = [];
    lines.forEach((line, i) => {
      if (/color-ok:/.test(line)) return;
      if (/^\s*(\/\/|\*|\/\*)/.test(line)) return;
      const clean = NOT_COLOR_CONTEXT.test(line) ? line.replace(/(href|id)=["']#[^"']*["']|url\(#[^)]*\)/g, "") : line;
      for (const [kind, re] of RULES) {
        re.lastIndex = 0;
        const m = clean.match(re);
        if (m) for (const token of m) hits.push({ line: i + 1, kind, token, text: line.trim().slice(0, 140) });
      }
    });
    result.push({ file: path.relative(path.dirname(ROOT), file).replace(/\\/g, "/"), count: hits.length, hits });
  }
  return result.sort((a, b) => b.count - a.count);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const res = scan();
  const total = res.reduce((s, r) => s + r.count, 0);
  const report = process.argv.includes("--report");
  const ji = process.argv.indexOf("--json");
  if (ji > -1) fs.writeFileSync(process.argv[ji + 1], JSON.stringify(res.map(({ file, count }) => ({ file, count })), null, 2));
  console.log("count  file");
  for (const r of res) if (r.count) console.log(String(r.count).padStart(5), " ", r.file);
  console.log(`\nTOTAL hardcoded colours: ${total} in ${res.filter((r) => r.count).length} files`);
  if (report) {
    for (const r of res) for (const h of r.hits) console.log(`${r.file}:${h.line} [${h.kind}] ${h.token}   | ${h.text}`);
  }
  process.exit(total > 0 && !report ? 1 : 0);
}
