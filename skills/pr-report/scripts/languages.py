"""Add-ons that name functions and classes. A file of a language without an add-on is counted by file only,
and the page says so."""
import re

METHOD = re.compile(r"^\s*(?:\[[^\]]*\]\s*)*(?!new\s+(?!(?:public|private|protected|internal|static|async|override|virtual|abstract)\b))(?:(?:public|private|protected|internal|static|async|override|virtual|sealed|abstract|new|partial|extern)\s+)+[\w<>\[\],.?() ]*?\b(\w+)\s*(?:<[^>]*>)?\(")
JS_METHOD = re.compile(r"^\s*(?:(?:async|static|get|set)\s+)*(\w+)\s*\([^;]*\)\s*(?::\s*[\w<>\[\]|?. ,]+)?\s*\{")
JS_FIELD_ARROW = re.compile(r"^\s*(?:(?:public|private|protected|static|readonly)\s+)*(\w+)\s*=\s*(?:async\s+)?\([^)]*\)\s*=>")
FUNCTION = re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+(\w+)")
ARROW = re.compile(r"^\s*(?:export\s+)?(?:const|let)\s+(\w+)\s*(?::[^=]+)?=\s*(?:async\s*)?(?:\([^)]*\)|\w+)?\s*(?::[^=]+)?=>")
OPENING = re.compile(r"^(?:export\s+)?(?:const|let)\s+(\w+)\s*(?::\s*React\.\w+[^=]*)?=\s*\($")
TYPE = re.compile(r"^\s*(?:public\s+|internal\s+|private\s+|export\s+|static\s+|sealed\s+|partial\s+)*(?:class|record|interface|enum)\s+(\w+)")

# Lines that are not code: comments, imports and lone punctuation.
def not_code(*kinds):
    return r"^\ufeff?\s*(?:%s)\s*$" % "|".join(kinds)


CSHARP_NOT_CODE = not_code(
    r"[{}();,]*",
    r"//.*",
    r"using\s+(?:static\s+)?[\w.]+(?:\s*=\s*[\w.<>]+)?;",
    r"namespace\b.*")
SCRIPT_NOT_CODE = not_code(r"[{}();,\[\]]*", r"//.*", r"/?\*.*", r"import\b.*", r"export \{.*")

LANGUAGES = {
    "csharp": ((".cs", ".cshtml", ".razor"), (METHOD, TYPE), CSHARP_NOT_CODE),
    "typescript": ((".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".html", ".vue", ".svelte"),
                   (METHOD, JS_METHOD, JS_FIELD_ARROW, FUNCTION, ARROW, OPENING, TYPE), SCRIPT_NOT_CODE),
}
ORDER = (METHOD, JS_METHOD, JS_FIELD_ARROW, FUNCTION, ARROW, OPENING, TYPE)


class Languages:
    def __init__(self, add_ons):
        chosen = [LANGUAGES[a] for a in LANGUAGES if a in add_ons]
        self.suffixes = tuple(s for suffixes, _, _ in chosen for s in suffixes)
        self.declarations = [rx for rx in ORDER if any(rx in found for _, found, _ in chosen)]
        self.not_code = [(suffixes, rx) for suffixes, _, rx in chosen]

    def names(self, path):
        """Whether functions of this file can be named."""
        return path.lower().endswith(self.suffixes) if self.suffixes else False

    def is_code(self, path, line):
        rx = next(rx for suffixes, rx in self.not_code if path.lower().endswith(suffixes))
        return not re.match(rx, line)

    def declared(self, line):
        """The function or class a line declares, or None."""
        for rx in self.declarations:
            m = rx.match(line)
            if m and m.group(1) not in ("if", "for", "foreach", "while", "switch", "catch", "using", "lock"):
                return m.group(1)
