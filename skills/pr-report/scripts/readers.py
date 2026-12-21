#!/usr/bin/env python3
"""Keeps the two readings apart: the second reader's list stays sealed until the first reader has handed in its own.

  readers.py seal <work folder>      the second reader, once second.json is written: checks it and seals it
  readers.py open <work folder>      the first reader, once first.json is written: hands it in, then opens the second
                                     list; --unsealed opens a second.json its reader finished without sealing
  readers.py restore <work folder>   puts both lists back as they were when the second list was opened

A seal keeps the list out of sight; it is no lock. What it makes checkable is the order: readings.json records the
first list as it was handed in, page.py refuses a list changed afterwards, and the page says whether the second reader
sealed its list.
"""
import base64, datetime, hashlib, json, os, sys, zlib
from check import Refused, READINGS, SEALED, reader_list, range_words


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def path(work, name):
    return os.path.join(work, name)


def checked_list(work, who):
    """The bytes of first.json or second.json, once its shape holds and each range takes in a changed line."""
    name, key = ("first.json", "places") if who == "first" else ("second.json", "findings")
    try:
        with open(path(work, name), "rb") as f:
            raw = f.read()
        value = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError) as e:
        raise Refused("%s cannot be read: %s" % (name, e))
    try:
        with open(path(work, "facts.json"), encoding="utf-8") as f:
            files = {x["path"]: x for x in json.load(f)["files"]}
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise Refused("facts.json cannot be read: %s; run facts.py first" % e)
    slips = ["%s %s %s, “%s”, points at %s, where nothing changed." % (
        name, "place" if who == "first" else "finding", ident, title, " and ".join(range_words(r) for r in bad))
        for ident, title, _, bad in reader_list(value, key, who, files) if bad]
    if slips:
        raise Refused("%s\nGive each a range that takes in changed lines, as candidates.md lists them, then run "
                      "readers.py %s again." % ("\n".join(slips), "seal" if who == "second" else "open"))
    return raw


def seal_bytes(work, who, raw, by_reader):
    with open(path(work, SEALED[who]), "w", encoding="utf-8") as f:
        json.dump({"sha256": hashlib.sha256(raw).hexdigest(), "sealed_at": now(), "by_reader": by_reader,
                   "data": base64.b64encode(zlib.compress(raw)).decode("ascii")}, f)


def unseal(work, who):
    try:
        with open(path(work, SEALED[who]), encoding="utf-8") as f:
            sealed = json.load(f)
        raw = zlib.decompress(base64.b64decode(sealed["data"]))
    except (OSError, ValueError, KeyError, TypeError, zlib.error) as e:
        raise Refused("%s cannot be read: %s" % (SEALED[who], e))
    if hashlib.sha256(raw).hexdigest() != sealed.get("sha256"):
        raise Refused("%s is damaged" % SEALED[who])
    return raw, sealed


def write(work, name, raw):
    with open(path(work, name), "wb") as f:
        f.write(raw)


def seal(work):
    if os.path.exists(path(work, READINGS)):
        raise Refused("the second list was opened already; it is not sealed again")
    if not os.path.exists(path(work, "second.json")):
        raise Refused("there is no second.json in %s to seal" % work)
    raw = checked_list(work, "second")
    seal_bytes(work, "second", raw, True)
    os.remove(path(work, "second.json"))
    return "second.json is sealed in %s. Reply only that the list is written." % SEALED["second"]


def open_lists(work, unsealed=False):
    if os.path.exists(path(work, READINGS)):
        raise Refused("first.json was handed in already. If a list has changed since, run readers.py restore")
    if not os.path.exists(path(work, "first.json")):
        raise Refused("there is no first.json yet: write it first, by \"Your reading\" in references/reading.md")
    first = checked_list(work, "first")
    plain, sealed = (os.path.exists(path(work, n)) for n in ("second.json", SEALED["second"]))
    if plain and sealed:
        raise Refused("second.json was written again after the list was sealed: ask the second reader to run readers.py "
                      "seal again")
    if plain and not unsealed:
        raise Refused("second.json is there but not sealed. The second reader may still be writing it: wait until it "
                      "replies. If it has replied, run readers.py open --unsealed, and the page will say that the list "
                      "was not sealed")
    if plain:
        with open(path(work, "second.json"), "rb") as f:
            second, at = f.read(), None
        seal_bytes(work, "second", second, False)
    elif sealed:
        second, kept = unseal(work, "second")
        at = kept["sealed_at"]
    else:
        raise Refused("there is no second list yet: wait until the second reader replies that its list is written")
    seal_bytes(work, "first", first, False)
    opened = now()
    with open(path(work, READINGS), "w", encoding="utf-8") as f:
        json.dump({"first": {"sha256": hashlib.sha256(first).hexdigest(), "handed_in": opened},
                   "second": {"sha256": hashlib.sha256(second).hexdigest(), "sealed_by_reader": at is not None,
                              "sealed_at": at, "opened": opened}}, f, indent=1)
    write(work, "second.json", second)
    return ("first.json is handed in and second.json is open. Do not change first.json again; put the two lists "
            "together in judgement.json.")


def restore(work):
    if not os.path.exists(path(work, READINGS)):
        raise Refused("nothing was handed in yet, so there is nothing to restore")
    for who in ("first", "second"):
        write(work, who + ".json", unseal(work, who)[0])
    return "first.json and second.json are back as they were when the second list was opened."


def main():
    args = sys.argv[1:]
    unsealed = "--unsealed" in args
    args = [a for a in args if a != "--unsealed"]
    if len(args) != 2 or args[0] not in ("seal", "open", "restore") or (unsealed and args[0] != "open"):
        raise SystemExit(__doc__)
    try:
        print({"seal": seal, "restore": restore}.get(args[0], lambda w: open_lists(w, unsealed))(args[1]))
    except Refused as e:
        raise SystemExit("Refused: %s" % e)


if __name__ == "__main__":
    main()
