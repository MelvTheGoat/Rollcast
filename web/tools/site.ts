// Adds the privacy rules and the offline worker to the built site.

import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { cpSync, mkdirSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { join, relative } from "node:path";
import type { HtmlTagDescriptor, Plugin } from "vite";

/** The browser blocks everything that is not on this list. The page can only talk to its own site. */
const RULES = [
  "default-src 'none'",
  // The Parquet reader unpacks some files with a small built-in program.
  "script-src 'self' 'wasm-unsafe-eval'",
  "style-src 'self'",
  "img-src 'self'",
  "font-src 'self'",
  "connect-src 'self'",
  // The page starts its worker from a "blob:" address, so the worker gets these rules too.
  "worker-src 'self' blob:",
  "base-uri 'none'",
  "form-action 'none'",
].join("; ");

const HEADERS: Record<string, string> = {
  "Content-Security-Policy": `${RULES}; frame-ancestors 'none'`,
  "Referrer-Policy": "no-referrer",
  "X-Content-Type-Options": "nosniff",
  "Permissions-Policy":
    "camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), bluetooth=(), hid=(), display-capture=()",
  "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
  "Cross-Origin-Opener-Policy": "same-origin",
  "X-Frame-Options": "DENY",
};

/** The public forecasts and results. They are read from the site one by one, not saved for later. */
const RECORD = "track-record";

/** Where the site lives. Links that are read by other programs need the full address. */
const HOME = "https://rollcast.pages.dev";
const CODE = "https://github.com/MelvTheGoat/Rollcast";
const PAGES: Record<string, { address: string; title: string }> = {
  "index.html": { address: "/", title: "Rollcast: know what your loans will pay you" },
  "track-record.html": { address: "/track-record", title: "Rollcast track record" },
  "safety.html": { address: "/safety", title: "Is my file safe? - Rollcast" },
};
/** Files for hosts and other programs. The tool does not need them when the internet is off. */
const NOT_SAVED = ["_headers", "archivo-licence.txt", "offline.js", "404.html", "robots.txt", "sitemap.xml", "share.png", ".well-known/security.txt"];

/** The newest commit: its number and its day. Empty if the code was copied without its history. */
function newestCommit(): { id: string; day: Date } | null {
  try {
    const [id = "", day = ""] = execFileSync("git", ["log", "-1", "--format=%H %cI"], { encoding: "utf8" }).trim().split(" ");
    return id && day ? { id, day: new Date(day) } : null;
  } catch {
    return null;
  }
}

function shareTags(file: string): HtmlTagDescriptor[] {
  const page = PAGES[file];
  if (!page) return [];
  const facts = {
    "og:type": "website",
    "og:site_name": "Rollcast",
    "og:title": page.title,
    "og:url": HOME + page.address,
    "og:image": `${HOME}/share.png`,
    "og:image:alt": "Rollcast: know what your loans will pay you",
  };
  const tags: HtmlTagDescriptor[] = [
    { tag: "link", attrs: { rel: "canonical", href: HOME + page.address } },
    { tag: "meta", attrs: { name: "twitter:card", content: "summary_large_image" } },
    ...Object.entries(facts).map(([property, content]) => ({ tag: "meta", attrs: { property, content } })),
  ];
  // At the end, because the line with the letters in use (charset) must come early.
  return tags.map((tag) => ({ ...tag, injectTo: "head" }));
}

function filesForPrograms(folder: string, day: Date): void {
  // The rules of security.txt ask for an end date of less than a year.
  const end = new Date(day.getTime() + 360 * 86_400_000).toISOString();
  mkdirSync(join(folder, ".well-known"), { recursive: true });
  writeFileSync(
    join(folder, ".well-known", "security.txt"),
    `Contact: ${CODE}/issues/new/choose\nPolicy: ${CODE}/blob/main/SECURITY.md\nCanonical: ${HOME}/.well-known/security.txt\n` +
      `Preferred-Languages: en\nExpires: ${end}\n`,
  );
  writeFileSync(join(folder, "robots.txt"), `User-agent: *\nAllow: /\n\nSitemap: ${HOME}/sitemap.xml\n`);
  const places = Object.values(PAGES).map(({ address }) => `  <url><loc>${HOME}${address}</loc></url>\n`);
  writeFileSync(
    join(folder, "sitemap.xml"),
    `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${places.join("")}</urlset>\n`,
  );
}

export function site(): Plugin {
  const commit = newestCommit();
  let folder = "dist";
  return {
    name: "rollcast-site",
    apply: "build",
    configResolved(config) {
      folder = join(config.root, config.build.outDir);
    },
    // The rules are also in the page itself, for hosts that cannot send headers.
    transformIndexHtml: (html, { path }) => ({
      html: html.replace(
        "__VERSION_LINE__",
        commit
          ? `This site was made from <a href="${CODE}/commit/${commit.id}">version ${commit.id.slice(0, 7)}</a> of the code, of ${commit.day.toISOString().slice(0, 10)}.`
          : "This copy of the site was made from code without a version number.",
      ),
      tags: [
        { tag: "meta", attrs: { "http-equiv": "Content-Security-Policy", content: RULES }, injectTo: "head-prepend" },
        ...shareTags(path.replace(/^\//, "")),
      ],
    }),
    closeBundle() {
      filesForPrograms(folder, commit?.day ?? new Date());
      // This page is shown for every wrong address, also for one in a folder, so its links start at the top.
      const lost = join(folder, "404.html");
      writeFileSync(lost, readFileSync(lost, "utf8").replaceAll('="./', '="/'));
      cpSync(new URL(`../../${RECORD}`, import.meta.url), join(folder, RECORD), { recursive: true });
      const files = readdirSync(folder, { recursive: true, withFileTypes: true })
        .filter((entry) => entry.isFile())
        .map((entry) => relative(folder, join(entry.parentPath, entry.name)).replaceAll("\\", "/"))
        .filter((file) => !file.startsWith(`${RECORD}/`) && !NOT_SAVED.includes(file))
        .sort();
      const hash = createHash("sha256");
      for (const file of files) hash.update(file).update(readFileSync(join(folder, file)));
      const worker = readFileSync(new URL("./offline.js", import.meta.url), "utf8")
        .replace("__VERSION__", JSON.stringify(hash.digest("hex").slice(0, 16)))
        .replace("__FILES__", JSON.stringify(files.map((file) => (file === "index.html" ? "./" : `./${file}`))));
      writeFileSync(join(folder, "offline.js"), worker);
      const headers = Object.entries(HEADERS).map(([name, value]) => `  ${name}: ${value}`);
      writeFileSync(join(folder, "_headers"), `/*\n${headers.join("\n")}\n`);
    },
  };
}
