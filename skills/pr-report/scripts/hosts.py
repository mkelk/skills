"""Add-ons for where a repository lives: how a finished change is found by number, and how code is linked.
Nothing is fetched from the host: git history and the copy's own refs are all that is read."""
import hashlib, re, urllib.parse
from common import git, rev


class Host:
    """A plain git repository: branches and commits, no numbers and no web pages."""
    kind, noun, sign, inner_merge = "git", "Change", "#", None

    def __init__(self, web_url):
        self.web = web_url

    def label(self, number):
        return "%s %s%d" % (self.noun, self.sign, number)

    def refs(self, number):
        return []

    def fetch_hint(self, number):
        return None

    def merged(self, repo, number, main):
        """(commit before the change, commit after it) of a change whose number the host itself wrote into the
        history, or None. A number that a person or an app may have typed is not enough: it can be an issue's."""
        return None

    def titled(self, repo, number, main):
        """A commit of the main branch whose title ends with the number, whatever the number names, or None."""
        return None

    def link(self, sha, path, start=None, end=None):
        # Nowhere to open, but each place still needs its own name so that the page can show its lines.
        return "#%s:%s:%d" % (sha[:10], path, start or 0)

    def change_url(self, number):
        return ""

    def diff_url(self, number, path):
        return ""


class GitLab(Host):
    kind, noun, sign = "gitlab", "Merge request", "!"
    inner_merge = r"^See merge request \S*!(\d+)\s*$"

    def refs(self, n):
        return ["refs/merge-requests/%d/head" % n, "origin/merge-requests/%d" % n, "mr-%d" % n]

    def fetch_hint(self, n):
        return "git fetch origin +merge-requests/%d/head:mr-%d" % (n, n)

    def merged(self, repo, n, main):
        found = git(repo, "log", "--all", "--merges", "--extended-regexp",
                    "--grep=See merge request .*!%d$" % n, "--format=%H").split()
        return (git(repo, "rev-parse", found[-1] + "^1").strip(), found[-1]) if found else None

    def link(self, sha, path, start=None, end=None):
        url = "%s/-/blob/%s/%s" % (self.web, sha, urllib.parse.quote(path))
        return url + ("#L%d-%d" % (start, end or start) if start else "")

    def change_url(self, n):
        return "%s/-/merge_requests/%d" % (self.web, n)

    def diff_url(self, n, path):
        return "%s/diffs#%s" % (self.change_url(n), hashlib.sha1(path.encode()).hexdigest())


class GitHub(Host):
    kind, noun, sign = "github", "Pull request", "#"
    inner_merge = r"^Merge pull request #(\d+) "

    def refs(self, n):
        return ["refs/pull/%d/head" % n, "origin/pr/%d" % n, "pr-%d" % n]

    def fetch_hint(self, n):
        return "git fetch origin +pull/%d/head:pr-%d" % (n, n)

    def merged(self, repo, n, main):
        found = git(repo, "log", main, "--merges", "--extended-regexp",
                    "--grep=^Merge pull request #%d " % n, "--format=%H").split()
        return (git(repo, "rev-parse", found[0] + "^1").strip(), found[0]) if found else None

    def titled(self, repo, n, main):
        for row in git(repo, "log", "--first-parent", "--format=%H%x09%s", main).split("\n"):
            sha, _, subject = row.partition("\t")
            if subject.endswith("(#%d)" % n):
                return sha
        return None

    def link(self, sha, path, start=None, end=None):
        url = "%s/blob/%s/%s" % (self.web, sha, urllib.parse.quote(path))
        return url + ("#L%d-L%d" % (start, end or start) if start else "")

    def change_url(self, n):
        return "%s/pull/%d" % (self.web, n)

    def diff_url(self, n, path):
        return "%s/files#diff-%s" % (self.change_url(n), hashlib.sha256(path.encode()).hexdigest())


def host(rules):
    return {h.kind: h for h in (Host, GitLab, GitHub)}[rules["host"]](rules["web_url"])
