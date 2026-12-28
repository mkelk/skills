// Reads this computer for the increments setup view: a project's local clone, the two increments
// files on its default branch, the port sheet, and the guard's verdict on a typed command.
// Nothing here writes: git is only asked to read, the sheet is only read, and the command is never run.
import { execFile } from "node:child_process";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { basename, join } from "node:path";

type Ctx = { db: { get: (k: string) => Promise<unknown> } };

const ROOTS = ["git", "code", "src", "projects", "dev", "Developer", "repos"];

/** Infinitary's own folder for workspaces it keeps beside the app, such as personal and skills. */
const FLEET = join(homedir(), ".config", "infinitary", "fleet");

/**
 * The folder Infinitary keeps each project in, by project key. The panel API hands a panel no
 * project folders, so this computer's list is kept beside the personal workspace, outside the
 * panel's own files: records/project-folders.json, { "folders": { "KEY": "~/path" } }. A store key
 * "folders" ({ KEY: path }) overrides one. A project not listed falls back to the most recently
 * fetched clone of its repository.
 */
const FOLDERS_FILE = join(FLEET, "personal", "records", "project-folders.json");

function run(file: string, args: string[], timeout = 15000): Promise<{ ok: boolean; out: string; err: string }> {
  return new Promise((resolve) => {
    execFile(file, args, { timeout, maxBuffer: 4 * 1024 * 1024, env: { ...process.env, GIT_TERMINAL_PROMPT: "0" } }, (error, stdout, stderr) => {
      resolve({ ok: !error, out: String(stdout ?? ""), err: String(stderr ?? "") });
    });
  });
}

const git = (copy: string, ...args: string[]) => run("git", ["-C", copy, ...args]);

function json(path: string): Record<string, unknown> {
  try {
    const v = JSON.parse(readFileSync(path, "utf8"));
    return v && typeof v === "object" ? (v as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

const isDir = (d: string) => {
  try {
    return statSync(d).isDirectory();
  } catch {
    return false;
  }
};

async function roots(ctx: Ctx): Promise<string[]> {
  const kept = await ctx.db.get("roots");
  const list = Array.isArray(kept) ? kept.filter((x): x is string => typeof x === "string") : [...ROOTS.map((r) => join(homedir(), r)), FLEET];
  return list.filter(isDir);
}

/** Folders one level under each root (and the root itself) that are git checkouts. */
function clones(rootList: string[]): string[] {
  const out: string[] = [];
  for (const root of rootList) {
    if (existsSync(join(root, ".git"))) out.push(root);
    let names: string[] = [];
    try {
      names = readdirSync(root);
    } catch {
      continue;
    }
    for (const n of names.sort()) {
      const dir = join(root, n);
      if (existsSync(join(dir, ".git"))) out.push(dir);
    }
  }
  return out;
}

const last = (name: string) => name.replace(/\/+$/, "").replace(/\.git$/, "").split(/[/:]/).filter(Boolean).pop() ?? name;

/** When a checkout last fetched (its FETCH_HEAD), in ms; null when it never has. */
async function fetchedAt(copy: string): Promise<number | null> {
  try {
    const r = await git(copy, "rev-parse", "--git-path", "FETCH_HEAD");
    const file = r.out.trim();
    if (!r.ok || !file) return null;
    return statSync(file.startsWith("/") ? file : join(copy, file)).mtimeMs;
  } catch {
    return null;
  }
}

async function origin(copy: string): Promise<string | null> {
  const r = await git(copy, "remote", "get-url", "origin");
  return r.ok && r.out.trim() ? r.out.trim() : null;
}

/** Each clone's origin, kept for half a minute so reading five projects scans the folders once. */
let scanned: { at: number; key: string; list: { dir: string; origin: string | null }[] } | null = null;
async function scan(ctx: Ctx): Promise<{ dir: string; origin: string | null }[]> {
  const rootList = await roots(ctx);
  const key = rootList.join("\n");
  if (scanned && scanned.key === key && Date.now() - scanned.at < 30_000) return scanned.list;
  const list = await Promise.all(clones(rootList).map(async (dir) => ({ dir, origin: await origin(dir) })));
  scanned = { at: Date.now(), key, list };
  return list;
}

export type Located = {
  path: string;
  /** project: Infinitary's folder for the project; fetched: the most recently fetched clone; name: the only folder named like it. */
  by: "project" | "fetched" | "name";
  /** Other clones of the same repository on this computer, which were not read. */
  others: string[];
};

const expand = (p: string) => (p.startsWith("~/") ? join(homedir(), p.slice(2)) : p.startsWith("/") ? p : join(homedir(), p));

async function projectFolder(ctx: Ctx, key: string): Promise<string | null> {
  if (!key) return null;
  const kept = await ctx.db.get("folders");
  const override = kept && typeof kept === "object" ? (kept as Record<string, unknown>)[key] : undefined;
  const listed = (json(FOLDERS_FILE).folders ?? {}) as Record<string, unknown>;
  const raw = typeof override === "string" ? override : typeof listed[key] === "string" ? (listed[key] as string) : null;
  if (!raw) return null;
  const dir = expand(raw);
  return isDir(dir) && existsSync(join(dir, ".git")) ? dir : null;
}

/**
 * The checkout of a project: Infinitary's folder for it when known; else, of the clones whose
 * origin is the repository (or that are named like it), the most recently fetched.
 */
async function locate(ctx: Ctx, repo: string, key = ""): Promise<Located | null> {
  const want = last(repo).toLowerCase();
  const all = await scan(ctx);
  const own = await projectFolder(ctx, key);
  const ownOrigin = own ? await origin(own) : null;
  const same = (c: { dir: string; origin: string | null }) =>
    ownOrigin ? c.origin === ownOrigin || (c.origin !== null && last(c.origin).toLowerCase() === last(ownOrigin).toLowerCase()) : c.origin !== null ? last(c.origin).toLowerCase() === want : basename(c.dir).toLowerCase() === want;
  const matches = all.filter(same).map((c) => c.dir);
  if (own) return { path: own, by: "project", others: matches.filter((d) => d !== own) };
  if (matches.length === 0) return null;
  const dated = await Promise.all(matches.map(async (dir) => ({ dir, at: (await fetchedAt(dir)) ?? 0 })));
  dated.sort((a, b) => b.at - a.at || basename(a.dir).length - basename(b.dir).length || a.dir.localeCompare(b.dir));
  const pick = dated[0].dir;
  return { path: pick, by: matches.length > 1 ? "fetched" : "name", others: matches.filter((d) => d !== pick) };
}

/** The default branch the guard reads: origin/HEAD, else origin/main, origin/master, main, master. */
async function defaultRef(copy: string): Promise<string | null> {
  const head = await git(copy, "symbolic-ref", "-q", "refs/remotes/origin/HEAD");
  if (head.ok && head.out.trim()) return head.out.trim().replace("refs/remotes/", "");
  for (const ref of ["origin/main", "origin/master", "main", "master"]) {
    if ((await git(copy, "rev-parse", "--verify", "-q", ref)).ok) return ref;
  }
  return null;
}

async function show(copy: string, ref: string, path: string): Promise<string | null> {
  const r = await git(copy, "show", `${ref}:${path}`);
  return r.ok ? r.out : null;
}

/** Files a `see <file> -> <heading>` line points at, one level, as the guard follows them. */
function seeTargets(text: string | null): string[] {
  if (!text) return [];
  const out = new Set<string>();
  for (const line of text.split(/\r?\n/)) {
    const m = /^\s*(?:[-*]\s+)?see\s+`?([^`\s]+)`?\s*(?:→|->)/i.exec(line);
    if (m && !m[1].startsWith("/") && !m[1].split("/").includes("..")) out.add(m[1]);
  }
  return [...out];
}

export type Read =
  | { found: false; repo: string; why: string }
  | {
      found: true;
      repo: string;
      path: string;
      by: Located["by"];
      others: string[];
      /** True when the checkout has no origin: its own branch is read and nothing is fetched. */
      local: boolean;
      ref: string;
      method: string | null;
      shared: string | null;
      extra: Record<string, string | null>;
      /** When the checkout last fetched, in ms; null when it never has. */
      fetchedAt: number | null;
      readAt: number;
    };

async function readProject(ctx: Ctx, repo: string, key: string, fetch: boolean): Promise<Read> {
  const at = await locate(ctx, repo, key);
  if (!at) return { found: false, repo, why: "no local copy of this repository was found" };
  const path = at.path;
  const local = (await origin(path)) === null;
  // Only on the captain's own press: it updates the checkout's remote refs, never its files or branches.
  if (fetch && !local) await git(path, "fetch", "--quiet", "origin");
  const ref = await defaultRef(path);
  if (!ref) return { found: false, repo, why: `its checkout in ${path} has no default branch to read` };
  const method = await show(path, ref, ".increments/method.md");
  const shared = await show(path, ref, ".increments/shared.md");
  const extra: Record<string, string | null> = {};
  for (const f of [...seeTargets(method), ...seeTargets(shared)]) {
    if (!(f in extra)) extra[f] = await show(path, ref, f);
  }
  return { found: true, repo, path, by: at.by, others: at.others, local, ref, method, shared, extra, fetchedAt: local ? null : await fetchedAt(path), readAt: Date.now() };
}

// ---------- the port sheet ----------

const STATE = () => process.env.INCREMENTS_STATE || join(homedir(), ".local", "state", "increments");


export type Held = { base?: number; name: string; copy: string; until: number };
export type Sheet = { start: number; blocks: number; size: number; ttlHours: number; holds: Held[]; other: Held[] };

function sheet(): Sheet {
  const dir = STATE();
  const data = json(join(dir, "ports.json"));
  const cfg = json(join(dir, "config.json"));
  const num = (v: unknown, d: number) => (typeof v === "number" && Number.isFinite(v) && v > 0 ? v : d);
  const now = Date.now() / 1000;
  const live = (h: unknown): Held | null => {
    const o = h as { base?: number; name?: string; copy?: string; until?: number } | null;
    if (!o || typeof o.copy !== "string" || typeof o.until !== "number") return null;
    if (o.until <= now || !existsSync(o.copy)) return null;
    return { base: o.base, name: o.name ?? "", copy: basename(o.copy), until: o.until * 1000 };
  };
  const list = (v: unknown): Held[] => (Array.isArray(v) ? v.map(live).filter((x): x is Held => x !== null) : []);
  return {
    start: num(cfg.start, 4400),
    blocks: num(cfg.blocks, 10),
    size: num(cfg.size, 10),
    ttlHours: num(cfg.ttl_hours, 12),
    holds: list(data.holds),
    other: list(data.other),
  };
}

// ---------- the guard's verdict ----------

/**
 * Where guard.py sits inside a folder that holds the increments checks: the personal workspace keeps
 * it in tools/increments/, and a clone of a repository carrying the shared copy in skills/increments/tools/.
 */
const GUARD_PLACES = [join("tools", "increments", "guard.py"), join("skills", "increments", "tools", "guard.py")];

/** Every project folder this computer lists: the store's "folders" key over records/project-folders.json. */
async function listedFolders(ctx: Ctx): Promise<string[]> {
  const kept = await ctx.db.get("folders");
  const merged = { ...((json(FOLDERS_FILE).folders ?? {}) as Record<string, unknown>), ...(kept && typeof kept === "object" ? (kept as Record<string, unknown>) : {}) };
  return Object.values(merged)
    .filter((v): v is string => typeof v === "string" && v.length > 0)
    .map(expand);
}

/**
 * The guard the "Try a command" box runs. A store key "guard" (a path) comes first; else the first
 * guard.py found in one of GUARD_PLACES under the personal workspace, then under each listed project
 * folder, then under each clone in the usual folders. No clone's folder is named here.
 */
async function guardPath(ctx: Ctx): Promise<string | null> {
  const kept = await ctx.db.get("guard");
  if (typeof kept === "string" && kept && existsSync(kept)) return kept;
  const seen = new Set<string>();
  const look = (dirs: string[]): string | null => {
    for (const dir of dirs) {
      if (seen.has(dir)) continue;
      seen.add(dir);
      const found = GUARD_PLACES.map((place) => join(dir, place)).find((p) => existsSync(p));
      if (found) return found;
    }
    return null;
  };
  return look([join(FLEET, "personal"), ...(await listedFolders(ctx))]) ?? look((await scan(ctx)).map((c) => c.dir));
}

export type Verdict = {
  verdict: "never" | "setting" | "ask" | "standing" | "granted" | "block" | "hold" | "go" | "unknown";
  words?: string;
  source?: string;
  missing?: string[];
  read_as?: string | null;
  why?: string;
  grant_entries?: string[];
  host?: string | null;
};

export const actions = {
  /** Reads a project's checkout. Input: { repo: string, key?: string, fetch?: boolean }. */
  read: async (input: unknown, ctx: Ctx): Promise<Read> => {
    const o = (input ?? {}) as { repo?: unknown; key?: unknown; fetch?: unknown };
    const repo = String(o.repo ?? "");
    if (!repo) return { found: false, repo, why: "no repository named" };
    return readProject(ctx, repo, typeof o.key === "string" ? o.key : "", o.fetch === true);
  },

  /** This computer's port sheet, read only. */
  ports: async (): Promise<Sheet> => sheet(),

  /** What the guard would do with a command in a project's checkout. Input: { repo, key?, command }. */
  test: async (input: unknown, ctx: Ctx): Promise<Verdict> => {
    const { repo, key, command } = (input ?? {}) as { repo?: string; key?: string; command?: string };
    if (!repo || !command?.trim()) return { verdict: "unknown", why: "type a command first" };
    const path = (await locate(ctx, repo, typeof key === "string" ? key : ""))?.path;
    if (!path) return { verdict: "unknown", why: "no local copy of this repository was found" };
    const guard = await guardPath(ctx);
    if (!guard) return { verdict: "unknown", why: "the guard (guard.py) was not found on this computer, so a command cannot be tested" };
    const r = await run("python3", [guard, "explain", path, command.slice(0, 4000)], 20000);
    try {
      const v = JSON.parse(r.out.trim().split("\n").pop() ?? "") as Verdict;
      if (typeof v?.verdict === "string") return v;
    } catch {
      // fall through
    }
    return { verdict: "unknown", why: "the guard could not read this command (an older guard.py has no explain mode)" };
  },
};
