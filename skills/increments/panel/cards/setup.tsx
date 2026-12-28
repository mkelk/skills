import type { PanelProps, PanelTaskBoard } from "@infinitary/contracts";
import { Button, Input, StatusDot } from "@infinitary/ui";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import styles from "../setup.css";
import {
  clip, field, portNames, readSections, rules, SECTIONS, settingsFile,
  type Files, type Section, type SectionKey,
} from "../parse";

type Project = { id: string; key: string; name: string; repo: string };

/** What the server answers for one project (see server.ts). */
type Read =
  | { found: false; repo: string; why: string }
  | {
      found: true;
      repo: string;
      path: string;
      /** project: the project's own folder in Infinitary; fetched: the most recently fetched of several clones; name: the only clone. */
      by: "project" | "fetched" | "name";
      /** Other clones of the same repository, not read. */
      others: string[];
      /** No origin: its own branch is read and there is nothing to fetch. */
      local: boolean;
      ref: string;
      method: string | null;
      shared: string | null;
      extra: Record<string, string | null>;
      fetchedAt: number | null;
      readAt: number;
    };
type Held = { base?: number; name: string; copy: string; until: number };
type Sheet = { start: number; blocks: number; size: number; ttlHours: number; holds: Held[]; other: Held[] };
type Verdict = { verdict: "never" | "setting" | "ask" | "standing" | "granted" | "block" | "hold" | "go" | "unknown"; words?: string; source?: string; missing?: string[]; read_as?: string | null; why?: string; grant_entries?: string[]; host?: string | null };

function age(at: number, now: number): string {
  const s = Math.max(0, Math.round((now - at) / 1000));
  if (s < 60) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 36) return `${h} h ago`;
  return `${Math.round(h / 24)} days ago`;
}

function hhmm(ms: number): string {
  return new Date(ms).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

const tilde = (path: string) => path.replace(/^\/(?:home|Users)\/[^/]+/, "~");

/** Which folder was read and why, for the line beside the chips. */
function readFrom(r: Extract<Read, { found: true }>, name: string, now: number): string {
  const why = r.by === "project" ? `${name}'s project folder` : r.by === "fetched" ? `most recently fetched of ${r.others.length + 1} clones` : null;
  const when = r.local ? "local only" : r.fetchedAt ? `fetched ${age(r.fetchedAt, now)}` : "never fetched";
  return [`${r.ref} in ${tilde(r.path)}`, why, when].filter(Boolean).join(" · ");
}

const isOn = (r: Read | undefined): boolean | null => (!r || !r.found ? null : r.method !== null || r.shared !== null);

export default function Setup(props: PanelProps) {
  const { reads, card, invoke, point } = props;
  const [projects, setProjects] = useState<Project[]>([]);
  const [boardLoaded, setBoardLoaded] = useState(false);
  const [got, setGot] = useState<Record<string, Read>>({});
  const [failed, setFailed] = useState<Record<string, string>>({});
  const [sel, setSel] = useState<string | null>((card?.kept as { sel?: string } | null)?.sel ?? null);
  const [sections, setSections] = useState<Section[] | null>(null);
  const [sheet, setSheet] = useState<Sheet | null>(null);
  const [sheetFailed, setSheetFailed] = useState(false);
  const [openRow, setOpenRow] = useState<SectionKey | null>(null);
  const [busy, setBusy] = useState(0);
  const [note, setNote] = useState<string | null>(null);
  const [command, setCommand] = useState("");
  const [verdict, setVerdict] = useState<{ key: string; command: string; v: Verdict } | null>(null);
  const [testing, setTesting] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const asked = useRef<Set<string>>(new Set());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    return reads.subscribe("tasks.board", { closed: false }, (board: PanelTaskBoard) => {
      const list: Project[] = [];
      for (const p of board.projects) {
        if (p.archived || !p.repo) continue;
        list.push({ id: p.id, key: p.key, name: p.name, repo: p.repo.name });
      }
      setProjects(list);
      setBoardLoaded(true);
    });
  }, [reads]);

  const load = useCallback(
    async (p: Project, fetch = false) => {
      setBusy((n) => n + 1);
      try {
        const r = await invoke<Read>("read", { repo: p.repo, key: p.key, fetch });
        setGot((cur) => ({ ...cur, [p.key]: r }));
        setFailed((cur) => {
          const { [p.key]: _gone, ...rest } = cur;
          return rest;
        });
      } catch (e) {
        setFailed((cur) => ({ ...cur, [p.key]: e instanceof Error ? e.message : "the read failed" }));
      } finally {
        setBusy((n) => n - 1);
        setNow(Date.now());
      }
    },
    [invoke],
  );

  const loadSheet = useCallback(async () => {
    try {
      setSheet(await invoke<Sheet>("ports"));
      setSheetFailed(false);
    } catch {
      setSheetFailed(true);
    }
  }, [invoke]);

  // Every project is read once when the card opens: local reads are instant, and the chips need on or off.
  useEffect(() => {
    for (const p of projects) {
      if (!asked.current.has(p.key)) {
        asked.current.add(p.key);
        void load(p);
      }
    }
  }, [projects, load]);
  useEffect(() => {
    void loadSheet();
  }, [loadSheet]);

  useEffect(() => {
    if (projects.length === 0) return;
    if (sel === null || !projects.some((p) => p.key === sel)) {
      const withOn = projects.find((p) => isOn(got[p.key]) === true);
      setSel((withOn ?? projects[0]).key);
    }
  }, [projects, sel, got]);

  const project = projects.find((p) => p.key === sel) ?? null;
  const current = project ? got[project.key] : undefined;
  const found = current && current.found ? current : null;

  useEffect(() => {
    let live = true;
    setSections(null);
    if (!found) return;
    void readSections({ method: found.method, shared: found.shared } as Files, async (f) => found.extra[f] ?? null).then((s) => {
      if (live) setSections(s);
    });
    return () => {
      live = false;
    };
  }, [found]);

  const choose = (key: string) => {
    setSel(key);
    setOpenRow(null);
    setNote(null);
    void Promise.resolve(card.keep({ sel: key })).catch(() => {});
  };

  const draft = async (words: string) => {
    if (!(await point.draft(words))) setNote("The message box is busy; try again in a moment.");
  };
  const openHooks = async () => {
    if (!(await point.openSettings("hooks"))) setNote("This window has no Settings section for Hooks.");
  };

  const test = async () => {
    if (!project || !command.trim() || testing) return;
    setTesting(true);
    try {
      const v = await invoke<Verdict>("test", { repo: project.repo, key: project.key, command });
      setVerdict({ key: project.key, command, v });
    } catch (e) {
      setVerdict({ key: project.key, command, v: { verdict: "unknown", why: e instanceof Error ? e.message : "the test failed" } });
    } finally {
      setTesting(false);
    }
  };

  const reread = () => {
    if (!project) return;
    void load(project, true);
    void loadSheet();
  };

  const by = useMemo(() => {
    const m = new Map<SectionKey, Section>();
    for (const s of sections ?? []) m.set(s.def.key, s);
    return m;
  }, [sections]);

  const name = project?.name ?? "";
  const on = isOn(current);
  const problem = project ? failed[project.key] ?? (current && !current.found ? current.why : null) : null;

  return (
    <div className="isv">
      <style>{styles}</style>
      {!boardLoaded ? null : projects.length === 0 ? (
        <p className="isv-note">No project with a repository yet.</p>
      ) : (
        <div className="isv-chips" role="group" aria-label="Project">
          {projects.map((p) => {
            const o = isOn(got[p.key]);
            const label = o === null ? (got[p.key] || failed[p.key] ? "no copy" : "reading") : o ? "on" : "off";
            return (
              <button key={p.key} type="button" className="isv-chip" aria-pressed={p.key === sel} onClick={() => choose(p.key)}>
                <StatusDot tone={o === true ? "ok" : "ring"} label={label} nativeTitle={false} />
                {p.name}
                <span className="w">{label}</span>
              </button>
            );
          })}
          {found && project ? (
            <span className="isv-meta" title={found.others.length > 0 ? `Also cloned in ${found.others.map(tilde).join(", ")}, not read` : undefined}>
              {readFrom(found, project.name, now)}
            </span>
          ) : null}
        </div>
      )}

      {problem ? (
        <p className="isv-problem" role="status">
          <StatusDot tone="warn" label="not read" nativeTitle={false} />
          <span>
            {name}: {problem}. This view reads the project's own folder in Infinitary, else the most recently fetched clone under ~/git and a few other usual folders.
          </span>
        </p>
      ) : null}

      {project && found && on === false ? (
        <div className="isv-off">
          <p className="isv-lead">Increments is off in {project.name}.</p>
          {found.local ? (
            <p>
              Neither <code>.increments/method.md</code> nor <code>.increments/shared.md</code> is on {found.ref} in {tilde(found.path)}, which has no remote to fetch. Switching it on looks at how {project.name} tests,
              documents and shares ports, then adds those two files.
            </p>
          ) : (
            <p>
              Neither <code>.increments/method.md</code> nor <code>.increments/shared.md</code> is on {found.ref} in {tilde(found.path)}, as last fetched {found.fetchedAt ? age(found.fetchedAt, now) : "never"}. Switching it on looks at how {project.name} tests,
              documents and shares ports, then opens one pull request with two files for you to merge.
            </p>
          )}
          <div>
            <p className="isv-label">
              Until then <span className="n">{SECTIONS.length} defaults</span>
            </p>
            <div className="isv-rows">
              {SECTIONS.map((d) => (
                <div className="isv-row" key={d.key} style={{ cursor: "default" }}>
                  <StatusDot tone="ring" label="default" nativeTitle={false} />
                  <span className="t def">{d.title}</span>
                  <span className="tr">{d.fallback}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      ) : null}

      {project && found && on === true && sections ? (
        <>
          <div className="isv-grid">
            <div>
              <p className="isv-label">A run in {project.name}</p>
              <Steps by={by} />
            </div>
            <div>
              <p className="isv-label">
                What {project.name} chose <span className="n">{sections.filter((s) => s.set).length} of {sections.length} set</span>
              </p>
              <div className="isv-rows">
                {sections.map((s) => (
                  <Row key={s.def.key} s={s} open={openRow === s.def.key} toggle={() => setOpenRow(openRow === s.def.key ? null : s.def.key)} />
                ))}
              </div>
            </div>
          </div>
          <div className="isv-grid">
            <Ports s={by.get("ports")} />
            <Blocks sheet={sheet} failed={sheetFailed} now={now} />
          </div>
          <div>
            <p className="isv-label">Try a command</p>
            <div className="isv-test">
              <Input
                mono
                value={command}
                placeholder="A command, as a crewmate would type it"
                onChange={(e) => setCommand(e.target.value)}
                onSend={() => void test()}
                style={{ flex: 1 }}
              />
              <Button size="sm" variant="secondary" pending={testing} pendingLabel="Testing..." onClick={() => void test()}>
                Test
              </Button>
            </div>
            {verdict && verdict.key === project.key ? <Said command={verdict.command} v={verdict.v} sheet={sheet} /> : null}
            <p className="isv-note">Nothing is run and no port block is taken. The rules are read from {found.ref} in {tilde(found.path)}, as the guard reads them.</p>
          </div>
        </>
      ) : null}

      {project && !found && on === null && !problem ? <p className="isv-note">Reading {project.name}.</p> : null}

      <div className="isv-foot">
        <span className="say">
          {note ??
            (on === false
              ? `Writes "Switch increments on in ${name}" for you to send.`
              : "Whether the two checks run is set in Settings.")}
        </span>
        {project ? (
          <Button size="sm" variant="ghost" pending={busy > 0} pendingLabel="Fetching..." onClick={reread}>
            Fetch and read again
          </Button>
        ) : null}
        {on === true ? (
          <>
            <Button size="sm" variant="ghost" onClick={() => void openHooks()}>Open Hooks settings</Button>
            <Button size="sm" variant="secondary" onClick={() => void draft(`Explain increments in ${name}`)}>Explain in depth</Button>
            <Button size="sm" variant="secondary" onClick={() => void draft(`In ${name}'s increments setup, change `)}>Change something…</Button>
          </>
        ) : null}
        {on === false ? <Button size="sm" variant="primary" onClick={() => void draft(`Switch increments on in ${name}`)}>Switch it on</Button> : null}
      </div>
    </div>
  );
}

function Said({ command, v, sheet }: { command: string; v: Verdict; sheet: Sheet | null }) {
  const free = sheet ? Math.max(0, sheet.blocks - sheet.holds.length) : null;
  let tone: "ok" | "warn" | "danger" | "ring" = "ok";
  let head = "";
  let body = "";
  switch (v.verdict) {
    case "go": tone = "ok"; head = "Goes"; body = v.why ?? "No rule matches it."; break;
    case "never": tone = "danger"; head = "Stopped"; body = v.words || "The repository reserves it for you."; break;
    case "setting": tone = "warn"; head = "Stopped until it sets " + (v.missing ?? []).join(" and "); body = v.words || "Without it the command reaches what another copy uses."; break;
    case "ask": tone = "warn"; head = "Held for your yes"; body = `${v.words ?? "The repository holds it for you."} Infinitary shows you this exact command on a consent card; one click lets that one call run.${v.grant_entries?.length ? " A grant could cover it." : ""}`; break;
    case "standing": tone = "ok"; head = "Goes, for every task"; body = v.words || "The repository lets crewmates run it without asking."; break;
    case "granted": tone = "ok"; head = "Goes under a grant"; body = "A live grant for this copy covers it, so no card is raised."; break;
    case "block": tone = "warn"; head = "Takes a port block"; body = `If this copy holds no block yet, its first call stops once while one is handed out and the same command then goes; with a block held it goes at once; with none free it stops.${free !== null ? ` ${free} of ${sheet?.blocks} blocks are free now.` : ""}`; break;
    case "hold": tone = "warn"; head = "Held"; body = `${v.words ?? "A named single thing"} is held for a time; if another copy holds it, the command stops until it is free.`; break;
    default: tone = "ring"; head = "Not tested"; body = v.why ?? "The guard gave no answer.";
  }
  return (
    <div className="isv-said" role="status">
      <StatusDot tone={tone} label={head} nativeTitle={false} />
      <span>
        <code>{clip(command, 120)}</code>
        <span className="h"> {head}.</span> <span className="words">{body}</span>
        {v.read_as ? <span className="more"> The guard read it as {clip(v.read_as, 120)}.</span> : null}
        {v.source ? <span className="more"> Rule from {v.source}.</span> : null}
      </span>
    </div>
  );
}

function Steps({ by }: { by: Map<SectionKey, Section> }) {
  const val = (k: SectionKey, f: string, long = 130) => {
    const s = by.get(k);
    const v = s?.set ? field(s.lines, f) : null;
    return v ? clip(v.replace(/`/g, ""), long) : null;
  };
  const review = val("review", "increments") ?? "standard";
  const epics = (val("review", "epics") ?? "check").toLowerCase();
  const epicGate = val("testing", "Epic gate");
  const epicStep =
    epics === "none"
      ? "nothing after each epic; all checking stays at the end"
      : epics === "review"
        ? "a read-only review, then a fix step, after each epic"
        : "one check after each epic: a fresh reader fixes, then runs the epic gate";
  const items: { h: string; s: string; def: boolean; badge?: string }[] = [
    { h: "Plan", s: val("plans", "where") ? `one plan card, kept at ${val("plans", "where")}` : "one plan card, kept where its instructions say", def: !val("plans", "where") },
    { h: "Each part tests", s: val("testing", "Part tests") ?? "the crew picks tests from the instructions", def: !val("testing", "Part tests") },
    { h: "After each epic", s: epicStep, def: !val("review", "epics") },
    { h: "Epic gate, after each check", s: epicGate ?? "the whole gate without its slow screen, picture or device steps", def: !epicGate },
    { h: "Whole gate, once", s: val("testing", "Whole gate") ?? "the crew picks the gate from the instructions", def: !val("testing", "Whole gate") },
    { h: "Re-document, once", s: (val("redocument", "when") ?? "increment") === "increment" ? "at the end of the increment" : `when: ${val("redocument", "when")}`, def: !val("redocument", "when") },
    { h: "Review", s: review === "careful" ? "a second crewmate, plus the careful review" : "a second crewmate", def: !val("review", "increments"), badge: review },
    { h: "Cost", s: "you approve an estimate before it starts", def: false },
  ];
  return (
    <ol className="isv-steps">
      {items.map((it, i) => (
        <li key={it.h}>
          <span className="num">{i + 1}</span>
          <span>
            <span className="h">{it.h}</span>
            {it.badge ? <span className="isv-badge">{it.badge}</span> : null}
            <span className={it.def ? "s def" : "s"}>{it.s}{it.def ? " (default)" : ""}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}

function Row({ s, open, toggle }: { s: Section; open: boolean; toggle: () => void }) {
  const lines = s.lines.filter((l) => l.trim() !== "");
  const ruleSection = s.def.key === "needsblock" || s.def.key === "never" || s.def.key === "askfirst" || s.def.key === "mayrun" || s.def.key === "grantcover" || s.def.key === "otherholds";
  const rs = ruleSection ? rules(s.lines) : [];
  const shown = ruleSection ? rs.slice(0, 3) : lines.slice(0, 6);
  const more = (ruleSection ? rs.length : lines.length) - shown.length;
  return (
    <>
      <button type="button" className="isv-row" aria-expanded={open} onClick={toggle}>
        <span className="chev">{open ? "⌄" : "›"}</span>
        <StatusDot tone={s.set ? "idle" : "ring"} label={s.set ? "set" : "default"} nativeTitle={false} />
        <span className={s.set ? "t" : "t def"}>{s.def.title}</span>
        <span className="tr">{s.set ? s.summary : `default: ${s.def.fallback}`}</span>
      </button>
      {open ? (
        <div className="isv-open">
          {s.seeMissing ? (
            <span className="bad">
              Points at {s.seeMissing.file} → {s.seeMissing.heading}, which is not there. The checks see nothing here.
            </span>
          ) : null}
          {s.see && !s.seeMissing ? (
            <span className="more">Follows {s.see.file} → {s.see.heading}</span>
          ) : null}
          {!s.set && !s.seeMissing ? <span className="words">Left at the default: {s.def.fallback}.</span> : null}
          {ruleSection
            ? (shown as typeof rs).map((r, i) => (
                <span key={r.pattern + i}>
                  <code>{clip(r.pattern, 90)}</code>
                  {r.words ? <span className="words"> · {clip(r.words, 200)}</span> : null}
                  {!r.valid ? <span className="bad"> (could not be checked here; the guard uses Python's pattern rules)</span> : null}
                </span>
              ))
            : (shown as string[]).map((l, i) => (
                <span key={i} className="words">{clip(l.replace(/^\s*[-*]\s+/, ""), 220)}</span>
              ))}
          {more > 0 ? <span className="more">{more} more</span> : null}
        </div>
      ) : null}
    </>
  );
}

function Ports({ s }: { s: Section | undefined }) {
  const names = s?.set ? portNames(s.lines) : [];
  const file = s?.set ? settingsFile(s.lines) : null;
  return (
    <div>
      <p className="isv-label">
        Port names <span className="n">{names.length}</span>
      </p>
      {names.length === 0 ? (
        <p className="isv-note" style={{ marginTop: 0 }}>No port names listed.</p>
      ) : (
        <div className="isv-ports">
          {names.map((n) => (
            <div className="p" key={n.name}>
              <span>{n.name}</span>
              <span>{n.value.replace(/`/g, "")}</span>
            </div>
          ))}
          <p className="isv-note">
            A copy that needs a block gets its values written into <code>{file?.file}</code>{file && !file.named ? " (the default)" : ""}.
          </p>
        </div>
      )}
    </div>
  );
}

function Blocks({ sheet, failed, now }: { sheet: Sheet | null; failed: boolean; now: number }) {
  if (!sheet) return <p className="isv-note">{failed ? "This computer's port sheet could not be read." : "Reading this computer's port sheet."}</p>;
  const end = sheet.start + sheet.blocks * sheet.size - 1;
  const cells = Array.from({ length: sheet.blocks }, (_, i) => {
    const base = sheet.start + i * sheet.size;
    return { base, hold: sheet.holds.find((h) => h.base === base) };
  });
  return (
    <div>
      <p className="isv-label">
        Port blocks on this computer <span className="n">{sheet.holds.length} of {sheet.blocks} in use · {sheet.start}-{end}</span>
      </p>
      <div className="isv-ruler" role="list" aria-label="Port blocks" style={{ gridTemplateColumns: `repeat(${Math.min(sheet.blocks, 10)}, minmax(0, 1fr))` }}>
        {cells.map((c) => (
          <div key={c.base} role="listitem" className={c.hold ? "cell used" : "cell"} title={c.hold ? `${c.hold.copy} until ${hhmm(c.hold.until)}` : "free"}>
            <span className="b">{c.base}</span>
            <span className="o">{c.hold ? clip(c.hold.copy, 14) : "free"}</span>
          </div>
        ))}
      </div>
      <p className="isv-note">
        Each block is {sheet.size} ports and is held for up to {sheet.ttlHours} hours, or until its copy is gone.
        {sheet.other.length > 0 ? ` Held now besides: ${sheet.other.map((h) => `${h.name} (${h.copy}, until ${hhmm(h.until)})`).join(", ")}.` : ""}
      </p>
    </div>
  );
}
