// Reads this computer for the increments setup view: a project's local clone, the two increments
// files on its default branch, the port sheet, and the guard's verdict on a typed command.
// Nothing here writes: git is only asked to read, the sheet is only read, and the command is never run.
import { execFile } from "node:child_process";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { basename, join } from "node:path";

type Ctx = { db: { get: (k: string) => Promise<unknown> } };

const ROOTS = ["git", "code", "src", "projects", "dev", "Developer", "repos"];

function run(file: string, args: string[], timeout = 15000): Promise<{ ok: boolean; out: string; err: string }> {
  return new Promise((resolve) => {
    execFile(file, args, { timeout, maxBuffer: 4 * 1024 * 1024, env: { ...process.env, GIT_TERMINAL_PROMPT: "0" } }, (error, stdout, stderr) => {
      resolve({ ok: !error, out: String(stdout ?? ""), err: String(stderr ?? "") });
    });
  });
}

const git = (copy: string, ...args: string[]) => run("git", ["-C", copy, ...args]);

async function roots(ctx: Ctx): Promise<string[]> {
  const kept = await ctx.db.get("roots");
  const list = Array.isArray(kept) ? kept.filter((x): x is string => typeof x === "string") : ROOTS.map((r) => join(homedir(), r));
  return list.filter((d) => {
    try {
      return statSync(d).isDirectory();
    } catch {
      return false;
    }
  });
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

const last = (name: string) => name.replace(/\.git$/, "").split("/").filter(Boolean).pop() ?? name;

/** The checkout of a project: a folder named like the repository, else one whose origin ends in its name. */
async function locate(ctx: Ctx, repo: string): Promise<string | null> {
  const want = last(repo).toLowerCase();
  const all = clones(await roots(ctx));
  const named = all.find((d) => basename(d).toLowerCase() === want);
  if (named) return named;
  const matches: string[] = [];
  for (const d of all) {
    const r = await git(d, "remote", "get-url", "origin");
    if (r.ok && last(r.out.trim().replace(/\/+$/, "")).toLowerCase() === want) matches.push(d);
  }
  matches.sort((a, b) => basename(a).length - basename(b).length || a.localeCompare(b));
  return matches[0] ?? null;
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
      ref: string;
      method: string | null;
      shared: string | null;
      extra: Record<string, string | null>;
      /** When the checkout last fetched, in ms; null when it never has. */
      fetchedAt: number | null;
      readAt: number;
    };

async function readProject(ctx: Ctx, repo: string, fetch: boolean): Promise<Read> {
  const path = await locate(ctx, repo);
  if (!path) return { found: false, repo, why: "no local copy of this repository was found" };
  // Only on the captain's own press: it updates the checkout's remote refs, never its files or branches.
  if (fetch) await git(path, "fetch", "--quiet", "origin");
  const ref = await defaultRef(path);
  if (!ref) return { found: false, repo, why: "its checkout has no default branch to read" };
  const method = await show(path, ref, ".increments/method.md");
  const shared = await show(path, ref, ".increments/shared.md");
  const extra: Record<string, string | null> = {};
  for (const f of [...seeTargets(method), ...seeTargets(shared)]) {
    if (!(f in extra)) extra[f] = await show(path, ref, f);
  }
  let fetchedAt: number | null = null;
  try {
    const fetchHeadRef = await git(path, "rev-parse", "--git-path", "FETCH_HEAD");
    const file = fetchHeadRef.out.trim();
    fetchedAt = statSync(file.startsWith("/") ? file : join(path, file)).mtimeMs;
  } catch {
    fetchedAt = null;
  }
  return { found: true, repo, path, ref, method, shared, extra, fetchedAt, readAt: Date.now() };
}

// ---------- the port sheet ----------

const STATE = () => process.env.INCREMENTS_STATE || join(homedir(), ".local", "state", "increments");

function json(path: string): Record<string, unknown> {
  try {
    const v = JSON.parse(readFileSync(path, "utf8"));
    return v && typeof v === "object" ? (v as Record<string, unknown>) : {};
  } catch {
    return {};
  }
}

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

async function guardPath(ctx: Ctx): Promise<string | null> {
  const kept = await ctx.db.get("guard");
  const candidates = [
    typeof kept === "string" ? kept : "",
    join(homedir(), ".config", "infinitary", "fleet", "personal", "tools", "increments", "guard.py"),
    join(homedir(), "git", "skills", "skills", "increments", "tools", "guard.py"),
  ].filter(Boolean);
  return candidates.find((p) => existsSync(p)) ?? null;
}

export type Verdict = {
  verdict: "never" | "setting" | "block" | "hold" | "go" | "unknown";
  words?: string;
  source?: string;
  missing?: string[];
  read_as?: string | null;
  why?: string;
};

export const actions = {
  /** Reads a project's checkout. Input: { repo: string, fetch?: boolean }. */
  read: async (input: unknown, ctx: Ctx): Promise<Read> => {
    const o = (input ?? {}) as { repo?: unknown; fetch?: unknown };
    const repo = String(o.repo ?? "");
    if (!repo) return { found: false, repo, why: "no repository named" };
    return readProject(ctx, repo, o.fetch === true);
  },

  /** This computer's port sheet, read only. */
  ports: async (): Promise<Sheet> => sheet(),

  /** What the guard would do with a command in a project's checkout. Input: { repo, command }. */
  test: async (input: unknown, ctx: Ctx): Promise<Verdict> => {
    const { repo, command } = (input ?? {}) as { repo?: string; command?: string };
    if (!repo || !command?.trim()) return { verdict: "unknown", why: "type a command first" };
    const path = await locate(ctx, repo);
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
