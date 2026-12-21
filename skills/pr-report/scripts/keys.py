"""Fixed scan for keys and passwords in changed lines. The value is never kept: only its kind and a mask.

A fixed rule, not a reading: no reader can switch it off, and a line it finds must be in a point.
"""
import re

# kind, pattern whose group "v" is the secret value. Fixed prefixes of public key formats may be shown.
FORMATS = [
    ("an AWS access key", re.compile(r"\b(?P<v>(?:AKIA|ASIA)[0-9A-Z]{16})\b")),
    ("a GitHub token", re.compile(r"\b(?P<v>(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,}))")),
    ("a GitLab token", re.compile(r"\b(?P<v>glpat-[A-Za-z0-9_-]{20,})")),
    ("a Slack token", re.compile(r"\b(?P<v>xox[abprs]-[A-Za-z0-9-]{10,})")),
    ("a Stripe key", re.compile(r"\b(?P<v>[sr]k_(?:live|test)_[A-Za-z0-9]{16,})")),
    ("a Google API key", re.compile(r"\b(?P<v>AIza[0-9A-Za-z_-]{35})")),
]
PASSWORD = re.compile(
    r"(?i)\b(?:[\w-]*(?:pass(?:word|wd)?|pwd|secret|api[_-]?key|access[_-]?key|auth[_-]?token|token))[\"']?\s*(?:[!=]=|[:=]>?)\s*"
    r"(?:[\"'](?P<q>[^\"'\s]{6,})[\"']|(?P<u>[^\s\"',;(){}\[\]$<>%]{6,}))")
URL_PASSWORD = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@]+:(?P<v>[^\s@/]{3,})@")
PRIVATE_BEGIN = re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----")
PRIVATE_END = re.compile(r"-----END (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----")
ENV_FILE = re.compile(r"(^|/)\.env(\.[\w.-]+)?$")
ENV_TEMPLATE = re.compile(r"\.(example|sample|template|dist|defaults?)$")
ENV_LINE = re.compile(r"^\s*(?:export\s+)?[A-Za-z_]\w*\s*=\s*(?P<v>[^\s#]\S*)")
# An unquoted value is a literal only in files that are settings, not in code, where it is usually an expression.
SETTINGS_FILE = re.compile(r"(\.(ya?ml|ini|properties|toml|conf|cfg|env)|(^|/)\.env[\w.-]*)$")
HIDDEN = "\u2039hidden\u203a"
# A value that is a stand-in or a reference to where the real one lives.
PLACEHOLDER = re.compile(r"(?i)^(?:\$|\{\{|<|%|\*+$|x{3,}|\.{3}|change-?me|changeit|example|sample|dummy|placeholder|"
                         r"your[_-]|my[_-]|null$|none$|nil$|true$|false$|undefined$|env\b|process\.|os\.|"
                         r"secrets?\.|vault|\$\{)")


def real(value):
    return bool(value) and not PLACEHOLDER.search(value) and not re.fullmatch(r"(.)\1*", value)


def mask(kind, value):
    """Enough to tell which key it is, never enough to use it. Only a key format with a public prefix shows any of it."""
    head = value[:4] if kind in {k for k, _ in FORMATS} else ""
    return "%s\u2026 (%d characters)" % (head, len(value)) if head else "hidden (%d characters)" % len(value)


def one(path, text):
    """(kind, value) of the first key or password in one line, or None."""
    for kind, rx in FORMATS:
        m = rx.search(text)
        if m:
            return kind, m.group("v")
    m = URL_PASSWORD.search(text)
    if m and real(m.group("v")):
        return "a password in an address", m.group("v")
    m = PASSWORD.search(text)
    if m:
        value = m.group("q") or (m.group("u") if SETTINGS_FILE.search(path) else None)
        if value and real(value):
            return "a password or secret", value
    return None


def scan(path, lines):
    """Hits among {line number: text} of added lines: [{"line", "kind", "masked"}], in line order.
    A private key block counts line by line, since its body is the key."""
    out, inside = [], False
    env = ENV_FILE.search(path) and not ENV_TEMPLATE.search(path)
    for n in sorted(lines):
        text = lines[n]
        if inside:
            out.append({"line": n, "kind": "a private key", "masked": "hidden"})
            inside = not PRIVATE_END.search(text)
            continue
        if PRIVATE_BEGIN.search(text):
            out.append({"line": n, "kind": "a private key", "masked": "hidden"})
            inside = not PRIVATE_END.search(text)
            continue
        found = one(path, text)
        if found:
            out.append({"line": n, "kind": found[0], "masked": mask(*found)})
        elif env:
            m = ENV_LINE.match(text)
            if m and real(m.group("v").strip("\"'")):
                out.append({"line": n, "kind": "a value in a committed .env file", "masked": mask("a password", m.group("v"))})
    return out


def hide(path, text):
    """The line with the value of any key or password in it replaced, so that it can be shown."""
    for _ in range(4):
        found = one(path, text)
        if not found:
            break
        text = text.replace(found[1], HIDDEN)
    env = ENV_FILE.search(path) and not ENV_TEMPLATE.search(path)
    if env:
        m = ENV_LINE.match(text)
        if m and real(m.group("v").strip("\"'")):
            text = text[:m.start("v")] + HIDDEN
    return text
