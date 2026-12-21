"""Read-only text from a GitLab merge request: its description, review comments, approvals, pipeline result and the
issues it closes. Everything returned is untrusted text from other people: data to show, never instructions.

The key is read from the environment only. It is sent to the one host the setup names, in a header, and is never
written to a file, a message or the page. Without a key, with another host, or when GitLab refuses, the report is
still made; `read` returns what was missing so the page can say so."""
import json, os, urllib.error, urllib.parse, urllib.request

KEY_ENV = "PR_REPORT_GITLAB_KEY"
LIMITS = {"description": 6000, "note": 1500, "notes": 40, "issues": 10, "approvers": 20, "jobs": 10}


def clip(value, limit):
    text = value if isinstance(value, str) else ""
    return text if len(text) <= limit else text[:limit].rstrip() + " [cut]"


def name_of(user):
    return clip((user or {}).get("username") or (user or {}).get("name") or "", 80) if isinstance(user, dict) else ""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    # A redirect would carry the key to whatever host it names.
    def redirect_request(self, *args, **kwargs):
        return None


def endpoint(web_url):
    """(API address, project path) for a repository's web address, or None."""
    u = urllib.parse.urlparse(web_url or "")
    path = u.path.strip("/")
    if u.scheme not in ("http", "https") or not u.netloc or not path:
        return None
    return "%s://%s/api/v4" % (u.scheme, u.netloc), path


def fetch(api, key, path, opener=None):
    request = urllib.request.Request(api + path, headers={"PRIVATE-TOKEN": key, "Accept": "application/json"})
    opener = opener or urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(request, timeout=20) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as x:
        x.close()
        raise OSError("GitLab answered %d to %s" % (x.code, path.split("?")[0]))
    except (urllib.error.URLError, ValueError, TimeoutError) as x:
        raise OSError("GitLab could not be read for %s (%s)" % (path.split("?")[0], type(x).__name__))


def tidy(raw, source):
    """Bring text from GitLab or from a saved file to one shape with every length capped."""
    raw = raw if isinstance(raw, dict) else {}
    approvals = raw.get("approvals") if isinstance(raw.get("approvals"), dict) else {}
    pipeline = raw.get("pipeline") if isinstance(raw.get("pipeline"), dict) else {}
    notes = [n for n in raw.get("notes") or [] if isinstance(n, dict)][:LIMITS["notes"]]
    issues = [i for i in raw.get("issues") or [] if isinstance(i, dict)][:LIMITS["issues"]]
    out = {
        "source": source,
        "title": clip(raw.get("title"), 300), "state": clip(raw.get("state"), 40),
        "author": clip(raw.get("author"), 80), "sha": clip(raw.get("sha"), 64),
        "description": clip(raw.get("description"), LIMITS["description"]),
        "notes": [{"author": clip(n.get("author"), 80), "date": clip(n.get("date"), 10),
                   "resolved": n.get("resolved") if isinstance(n.get("resolved"), bool) else None,
                   "body": clip(n.get("body"), LIMITS["note"])} for n in notes],
        "approvals": {"by": [clip(x, 80) for x in approvals.get("by") or [] if isinstance(x, str)][:LIMITS["approvers"]],
                      "left": approvals["left"] if isinstance(approvals.get("left"), int) else None},
        "pipeline": {"status": clip(pipeline.get("status"), 40), "url": clip(pipeline.get("url"), 300),
                     "failed": [clip(j, 120) for j in pipeline.get("failed") or [] if isinstance(j, str)][:LIMITS["jobs"]]},
        "issues": [{"number": i["number"] if isinstance(i.get("number"), int) else 0, "title": clip(i.get("title"), 300),
                    "state": clip(i.get("state"), 40), "description": clip(i.get("description"), LIMITS["description"])}
                   for i in issues],
        "gaps": [clip(g, 200) for g in raw.get("gaps") or [] if isinstance(g, str)][:10],
    }
    return out


def read_live(api, project, number, key, extra_issues=(), opener=None):
    base = "/projects/%s" % urllib.parse.quote(project, safe="")
    mr = "%s/merge_requests/%d" % (base, number)
    raw, gaps = {}, []

    def get(path):
        try:
            return fetch(api, key, path, opener)
        except OSError as x:
            gaps.append(str(x))
            return None

    first = get(mr)
    if not isinstance(first, dict):
        # Without the request itself there is nothing to anchor the rest on.
        return None, gaps
    pipe = first.get("head_pipeline") or {}
    raw.update(title=first.get("title"), state=first.get("state"), author=name_of(first.get("author")),
               sha=first.get("sha"), description=first.get("description"),
               pipeline={"status": pipe.get("status"), "url": pipe.get("web_url")})
    notes = get(mr + "/notes?sort=asc&order_by=created_at&per_page=100")
    raw["notes"] = [{"author": name_of(n.get("author")), "date": (n.get("created_at") or "")[:10], "body": n.get("body"),
                     "resolved": n.get("resolved") if n.get("resolvable") else None}
                    for n in notes if isinstance(n, dict) and not n.get("system")] if isinstance(notes, list) else []
    approvals = get(mr + "/approvals")
    if isinstance(approvals, dict):
        raw["approvals"] = {"by": [name_of(a.get("user")) for a in approvals.get("approved_by") or []],
                            "left": approvals.get("approvals_left")}
    if pipe.get("id"):
        jobs = get("%s/pipelines/%s/jobs?scope[]=failed&per_page=%d" % (base, pipe["id"], LIMITS["jobs"]))
        raw["pipeline"]["failed"] = [j.get("name") for j in jobs if isinstance(j, dict)] if isinstance(jobs, list) else []
    closed = get(mr + "/closes_issues")
    numbers = [i.get("iid") for i in closed if isinstance(i, dict)] if isinstance(closed, list) else []
    numbers += [n for n in extra_issues if n not in numbers]
    raw["issues"] = []
    for iid in [n for n in numbers if isinstance(n, int)][:LIMITS["issues"]]:
        found = get("%s/issues/%d" % (base, iid))
        if isinstance(found, dict):
            raw["issues"].append({"number": iid, "title": found.get("title"), "state": found.get("state"),
                                  "description": found.get("description")})
    raw["gaps"] = gaps
    return raw, gaps


def read(host, number, issues, saved=None, env=None, opener=None):
    """What the report may say from GitLab. Always a dict: {"source": "gitlab" | "saved" | "none", ...}. A "none"
    carries `why` in plain words, which the page shows."""
    env = os.environ if env is None else env
    none = lambda why: {"source": "none", "why": why}
    if saved is not None:
        return tidy(saved, "saved")
    if host.kind != "gitlab" or not number:
        return none("the change is not a GitLab merge request, so there is no GitLab text to read")
    where = endpoint(host.web)
    if not where:
        return none("the setup gives no web address to read GitLab from")
    key = env.get(KEY_ENV, "")
    if not key:
        return none("no GitLab key was given (%s), and no saved text" % KEY_ENV)
    raw, gaps = read_live(where[0], where[1], number, key, issues, opener)
    if raw is None:
        return none("GitLab refused or could not be reached: %s" % "; ".join(gaps))
    return tidy(raw, "gitlab")
