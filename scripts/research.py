#!/usr/bin/env python3
"""Evidence gathering for Pillar 37: top 3 high-signal sources, no third-party packages."""
import html, json, re, sys, urllib.error, urllib.parse, urllib.request

TIMEOUT = 15
TOP = 3
UA = {"User-Agent": "devgraft-research/1.0", "Accept": "application/json"}
GH = "https://api.github.com/search/issues?per_page=3&q=is:issue+"
SE = ("https://api.stackexchange.com/2.3/search/advanced?site=stackoverflow&order=desc"
      "&sort=relevance&pagesize=3&filter=default&q=")
TAG = re.compile(r"<(script|style)[^>]*>.*?</\1>|<[^>]+>", re.S | re.I)
GAP = re.compile(r"\n{3,}")


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
        return res.read().decode("utf-8", "replace")


def summarize(text, lines=3):
    flat = GAP.sub("\n\n", html.unescape(TAG.sub(" ", text or "")))
    words = " ".join(flat.split())
    out, step = [], 110
    for i in range(0, min(len(words), step * lines), step):
        out.append(words[i:i + step].strip())
    return "\n".join(out) or "no summary available"


def show(source, title, url, body):
    print("[%s] %s | %s" % (source, " ".join((title or "untitled").split())[:96], url))
    print(summarize(body))
    print("")


def from_github(query):
    data = json.loads(get(GH + urllib.parse.quote(query)))
    return [("GITHUB", it.get("title"), it.get("html_url"), it.get("body") or "")
            for it in (data.get("items") or [])[:TOP]]


def from_stack(query):
    data = json.loads(get(SE + urllib.parse.quote(query)))
    return [("STACKEXCHANGE", it.get("title"), it.get("link"),
             "score %s, %s answers, accepted: %s" % (it.get("score"), it.get("answer_count"),
                                                     bool(it.get("is_answered"))))
            for it in (data.get("items") or [])[:TOP]]


def offline(query, err):
    print("[OFFLINE] no network for research: %s" % err)
    print("Search these by hand, then paste the two best sources back:")
    print("  https://github.com/search?type=issues&q=" + urllib.parse.quote(query))
    print("  https://stackoverflow.com/search?q=" + urllib.parse.quote(query))
    return 0


def query(text):
    if not text.strip():
        print("research: empty query", file=sys.stderr)
        return 2
    found = []
    for fn in (from_stack, from_github):
        try:
            found += fn(text)
        except (urllib.error.URLError, urllib.error.HTTPError, ValueError, OSError) as err:
            if not found:
                last = err
                continue
    if not found:
        return offline(text, last)
    for source, title, url, body in found[:TOP]:
        show(source, title, url, body)
    print("%d evidence item(s). Pillar 37 needs 2 independent sources before you act." % min(len(found), TOP))
    return 0


def fetch(url):
    if not url.startswith("https://"):
        print("research: https urls only", file=sys.stderr)
        return 2
    try:
        body = get(url)
    except (urllib.error.URLError, urllib.error.HTTPError, OSError) as err:
        return offline(url, err)
    show("DOC", url.rsplit("/", 1)[-1] or url, url, body)
    return 0


def main(argv):
    if len(argv) < 3 or argv[1] not in ("query", "fetch"):
        print("usage: research.py query \"<error or topic>\" | research.py fetch \"<url>\"",
              file=sys.stderr)
        return 2
    text = " ".join(argv[2:]).strip()
    return query(text) if argv[1] == "query" else fetch(text)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
