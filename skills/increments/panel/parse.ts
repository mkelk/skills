// Reads the two increments files the way tools/increments/guard.py does.
// Pure functions: no imports, no network.

export type Lines = string[];

/** heading text (lowercase) -> lines under it, for a heading of any level. */
export function sections(text: string): Record<string, Lines> {
  const out: Record<string, Lines> = {};
  let cur: string | null = null;
  for (const line of text.split(/\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/)) {
    const m = /^#{1,6}\s+(.*?)\s*#*\s*$/.exec(line);
    if (m) {
      cur = m[1].trim().toLowerCase();
      if (!(cur in out)) out[cur] = [];
    } else if (cur !== null) {
      out[cur].push(line);
    }
  }
  return out;
}

/** Lines under a heading of any level, until the next heading of the same or higher level. */
export function headingBlock(text: string, heading: string): Lines {
  const want = heading.trim().toLowerCase();
  let level: number | null = null;
  const got: Lines = [];
  for (const line of text.split(/\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/)) {
    const m = /^(#{1,6})\s+(.*?)\s*#*\s*$/.exec(line);
    if (m) {
      if (level === null) {
        if (m[2].trim().toLowerCase() === want) level = m[1].length;
        continue;
      }
      if (m[1].length <= level) break;
    }
    if (level !== null) got.push(line);
  }
  return got;
}

export type SeeRef = { file: string; heading: string };

/** A section that says only `see <file> -> <heading>`. */
export function seeRef(lines: Lines): SeeRef | null {
  const body = lines.filter((l) => l.trim() !== "");
  if (body.length !== 1) return null;
  const m = /^\s*(?:[-*]\s+)?see\s+`?([^`\s]+)`?\s*(?:→|->)\s*(.+?)\s*$/i.exec(body[0]);
  if (!m) return null;
  return { file: m[1], heading: m[2].replace(/^[`# ]+|[`# ]+$/g, "") };
}

export type Rule = { pattern: string; words: string; valid: boolean };

/** Bullets like: - `regex`: words. Patterns that match everything are left out, as the guard does. */
export function rules(lines: Lines): Rule[] {
  const out: Rule[] = [];
  for (const line of lines) {
    const m = /^\s*[-*]\s+`([^`]+)`\s*(?:[:—–-]+\s*(.*))?$/.exec(line);
    if (!m) continue;
    let valid = true;
    try {
      // Python and JavaScript differ on a few constructs; a pattern that
      // does not compile here is shown, marked, not dropped.
      if (new RegExp(m[1]).test("")) continue;
    } catch {
      valid = false;
    }
    out.push({ pattern: m[1], words: (m[2] ?? "").trim(), valid });
  }
  return out;
}

/** `key: value` lines, first match of a key (case-insensitive). */
export function field(lines: Lines, key: string): string | null {
  const want = key.toLowerCase();
  for (const line of lines) {
    const m = /^\s*([A-Za-z][\w ]*?)\s*:\s*(.*\S)\s*$/.exec(line);
    if (m && m[1].toLowerCase() === want) return m[2];
  }
  return null;
}

export function bullets(lines: Lines): string[] {
  const out: string[] = [];
  for (const line of lines) {
    const m = /^\s*[-*]\s+(.*\S)\s*$/.exec(line);
    if (m) out.push(m[1]);
  }
  return out;
}

export type PortName = { name: string; value: string };

/** `NAME = base+N` and `NAME = text {base+N}` bullets, as the guard reads them. */
export function portNames(lines: Lines): PortName[] {
  const out: PortName[] = [];
  for (const line of lines) {
    const m = /^\s*[-*]\s+`?([A-Za-z_][A-Za-z0-9_]*)`?\s*=\s*`?(.+?)`?\s*$/.exec(line);
    if (m) out.push({ name: m[1], value: m[2] });
  }
  return out;
}

/** The settings file the guard writes block values to: `.env` unless the section names another. */
export function settingsFile(lines: Lines): { file: string; named: boolean } {
  for (const line of lines) {
    const m = /^\s*settings file:\s*`?([^`\s]+)`?\s*$/i.exec(line);
    if (m) return { file: m[1], named: true };
  }
  return { file: ".env", named: false };
}

export type SectionKey =
  | "plans" | "testing" | "docs" | "redocument" | "review" | "live" | "spending"
  | "freshcopy" | "ports" | "needsblock" | "needssetting" | "never" | "askfirst" | "mayrun" | "grantcover" | "otherholds";

export type SectionDef = {
  key: SectionKey;
  file: "method" | "shared";
  heading: string;
  title: string;
  /** What it means when the repository left the section out. */
  fallback: string;
};

export const SECTIONS: SectionDef[] = [
  { key: "plans", file: "method", heading: "plans", title: "Plans", fallback: "plans go where the repository's instructions keep them" },
  { key: "testing", file: "method", heading: "testing", title: "Testing", fallback: "the crew picks tests from the repository's instructions" },
  { key: "docs", file: "method", heading: "docs", title: "Docs", fallback: "no docs check" },
  { key: "redocument", file: "method", heading: "re-document", title: "Re-document", fallback: "once, at the end of the increment" },
  { key: "review", file: "method", heading: "review", title: "Review", fallback: "standard: one independent review before every merge card" },
  { key: "live", file: "method", heading: "live", title: "Live", fallback: "the crew works out from the instructions how to run a change live" },
  { key: "spending", file: "method", heading: "spending", title: "Spending", fallback: "the first mate estimates each run and asks for approval first" },
  { key: "freshcopy", file: "shared", heading: "fresh copy", title: "Fresh copy", fallback: "nothing a new copy needs once" },
  { key: "ports", file: "shared", heading: "ports", title: "Ports", fallback: "no port names, no port blocks" },
  { key: "needsblock", file: "shared", heading: "needs a block", title: "Needs a port block", fallback: "no command asks for a block" },
  { key: "needssetting", file: "shared", heading: "needs a setting", title: "Needs a setting", fallback: "no command is held for a missing setting" },
  { key: "never", file: "shared", heading: "never from a crewmate", title: "Never from a crewmate", fallback: "nothing is stopped" },
  { key: "askfirst", file: "shared", heading: "ask the captain first", title: "Ask the captain first", fallback: "no stopped command waits for a yes" },
  { key: "mayrun", file: "shared", heading: "crewmates may run", title: "Crewmates may run", fallback: "no held command goes without a yes" },
  { key: "grantcover", file: "shared", heading: "a grant may cover", title: "A grant may cover", fallback: "no grant can be made" },
  { key: "otherholds", file: "shared", heading: "other holds", title: "Other holds", fallback: "nothing held" },
];

export type Section = {
  def: SectionDef;
  /** The lines the checks see, after following one `see`. */
  lines: Lines;
  set: boolean;
  /** Short trailing text for the row. */
  summary: string;
  /** A `see` that points at something that is gone. */
  seeMissing: SeeRef | null;
  see: SeeRef | null;
};

export function summarize(key: SectionKey, lines: Lines): string {
  const n = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;
  const list = (v: string | null) => (v ? v.split(",").map((s) => s.trim()).filter(Boolean).length : 0);
  switch (key) {
    case "plans": return field(lines, "where") ?? "set";
    case "testing": {
      const part = field(lines, "Part tests") !== null;
      const epic = field(lines, "Epic gate") !== null;
      const gate = field(lines, "Whole gate") !== null;
      const got = [part ? "part" : "", epic ? "epic" : "", gate ? "gate" : ""].filter(Boolean);
      return got.length ? got.join(" · ") : "set";
    }
    case "docs": {
      const c = list(field(lines, "code"));
      const d = list(field(lines, "docs"));
      return c || d ? `${c} code · ${d} docs` : "set";
    }
    case "redocument": return field(lines, "when") ?? "set";
    case "review": {
      const level = field(lines, "increments");
      const epics = field(lines, "epics");
      return level && epics ? `${level} · epics: ${epics}` : level ?? (epics ? `epics: ${epics}` : "set");
    }
    case "live": {
      const how = field(lines, "how") !== null;
      const gates = field(lines, "human gates") !== null;
      const got = [how ? "how" : "", gates ? "human gates" : ""].filter(Boolean);
      return got.length ? got.join(" · ") : "set";
    }
    case "spending": return "set";
    case "freshcopy": return n(bullets(lines).length, "step", "steps");
    case "ports": return n(portNames(lines).length, "name", "names");
    case "needsblock": return n(rules(lines).length, "rule", "rules");
    case "needssetting": return n(bullets(lines).length, "rule", "rules");
    case "never": return n(rules(lines).length, "rule", "rules");
    case "askfirst": return n(rules(lines).length, "rule", "rules");
    case "mayrun": return n(rules(lines).length, "rule", "rules");
    case "grantcover": return n(rules(lines).length, "entry", "entries");
    case "otherholds": return n(rules(lines).length, "hold", "holds");
  }
}

export type Files = { method: string | null; shared: string | null };
export type Fetcher = (file: string) => Promise<string | null>;

/** Reads every section, following one `see` level through `fetch`. */
export async function readSections(files: Files, fetch: Fetcher): Promise<Section[]> {
  const parsed = {
    method: files.method === null ? null : sections(files.method),
    shared: files.shared === null ? null : sections(files.shared),
  };
  const out: Section[] = [];
  for (const def of SECTIONS) {
    const own = parsed[def.file];
    let lines = own?.[def.heading] ?? null;
    let see: SeeRef | null = null;
    let seeMissing: SeeRef | null = null;
    if (lines !== null) {
      see = seeRef(lines);
      if (see) {
        const text = await fetch(see.file);
        if (text === null) {
          lines = [];
          seeMissing = see;
        } else {
          lines = headingBlock(text, see.heading);
          if (lines.every((l) => l.trim() === "")) seeMissing = see;
        }
      }
    }
    const has = lines !== null && lines.some((l) => l.trim() !== "");
    out.push({
      def,
      lines: lines ?? [],
      set: has,
      summary: has ? summarize(def.key, lines ?? []) : "default",
      see,
      seeMissing,
    });
  }
  return out;
}

/** Decodes the contents answer's base64 as UTF-8. */
export function decodeBase64(b64: string): string {
  const bin = atob(b64.replace(/\s+/g, ""));
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return new TextDecoder().decode(bytes);
}

export function clip(text: string, max: number): string {
  return text.length > max ? text.slice(0, max - 1).trimEnd() + "…" : text;
}
