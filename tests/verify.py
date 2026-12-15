#!/usr/bin/env python3
"""devgraft verification suite: static audit, sandbox installs, RAG audit, idempotency."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PTR = "Read and strictly follow @AGENTS.md and @COMMANDS.md in project root."
TARGETS = ["GEMINI.md", "CLAUDE.md", ".cursorrules", ".github/copilot-instructions.md",
           ".windsurfrules", ".clinerules", ".roorules"]
PAYLOAD = ["AGENTS.md", "COMMANDS.md", "scripts/rag.py"]
TRACKED = ["AGENTS.md", "COMMANDS.md", "SYSTEM_PROMPT.md", "install.sh", "scripts/rag.py",
           "benchmarks/before_after.md", "tests/verify.py", "README.md", "LICENSE"]
COMMANDS = ["/prompt", "/trim", "/teach", "/life", "/save", "/rag", "/doctor", "/update"]
PRIORITY = ["Destructive/Secret Firewall", "Honest Debug & Proof-of-Execution",
            "Blast-Radius & Package Shield", "Speed, RAG & Token Diet",
            "3-Pivot Web/Tool Execution", "Senior Human Fingerprint & Code Diet"]
PIPE_KEYS = ["Goal:", "Steps:", "Edge Cases:", "1 -> 2 -> 3", "Run these steps now?"]
BREAK_KEYS = ["error signature", "Strike 1", "Strike 2", "2-strike", "third attempt", "lateral shift"]
PIPE_DOCS = ["AGENTS.md", "COMMANDS.md", "SYSTEM_PROMPT.md", "README.md"]
BANNED = ["del" + "ve", "seam" + "less", "rob" + "ust", "lever" + "age", "tape" + "stry",
          "game-" + "changer", "piv" + "otal", "unle" + "ash"]
STUB = "TO" + "DO"
CODE_SPAN = re.compile(r"`[^`]*`")
FENCE = re.compile(r"```.*?```", re.S)
NOT_JUST = re.compile(r"[Nn]ot just .{1,40}, but ")
DIVIDER = re.compile(r"(//|#)\s*={3,}")
STEP_NOTE = re.compile(r"(//|#)\s*[Ss]tep\s*\d+\b")
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2190-\u21FF\u2300-\u27BF\uFE0F\u2B00-\u2BFF]")
ALLOWED_WIDE = {"\u2014"}


class Report:
    def __init__(self):
        self.total = 0
        self.fails = []
        self.sections = []

    def check(self, cond, msg):
        self.total += 1
        if not cond:
            self.fails.append(msg)
        return bool(cond)

    def mark(self, name, start_total, start_fails):
        self.sections.append((name, self.total - start_total, len(self.fails) - start_fails))


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def run(cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def strip_quoted(rel, text):
    if rel.endswith(".md"):
        return CODE_SPAN.sub("", FENCE.sub("", text))
    return text


def scan_text(r, rel, text):
    body = strip_quoted(rel, text)
    low = body.lower()
    for w in BANNED:
        r.check(w not in low, "%s: banned word %s" % (rel, w))
    r.check(STUB not in body, "%s: stub marker" % rel)
    r.check(not NOT_JUST.search(body), "%s: filler phrase" % rel)
    r.check(not DIVIDER.search(body), "%s: divider banner" % rel)
    r.check(not STEP_NOTE.search(body), "%s: step comment" % rel)
    r.check(not EMOJI.search(text), "%s: emoji" % rel)
    odd = {c for c in text if ord(c) > 126 and c not in ALLOWED_WIDE}
    r.check(not odd, "%s: non-ascii %r" % (rel, sorted(odd)[:4]))
    r.check("\r" not in text, "%s: carriage return" % rel)
    r.check(text.endswith("\n"), "%s: missing trailing newline" % rel)


def static_audit(r):
    t, f = r.total, len(r.fails)
    for rel in TRACKED:
        p = os.path.join(ROOT, rel)
        if not r.check(os.path.isfile(p), "missing file %s" % rel):
            continue
        text = read(p)
        r.check(len(text.strip()) > 0, "%s: empty" % rel)
        scan_text(r, rel, text)
    agents = read(os.path.join(ROOT, "AGENTS.md"))
    r.check(len(agents.splitlines()) <= 68, "AGENTS.md over 68 lines")
    r.check(agents.splitlines()[0].startswith("# devgraft"), "AGENTS.md title")
    for i in range(1, 15):
        r.check("Pillar %d " % i in agents, "AGENTS.md missing pillar %d" % i)
    for item in PRIORITY:
        r.check(item in agents, "AGENTS.md priority item %s" % item)
    cmds = read(os.path.join(ROOT, "COMMANDS.md"))
    sysp = read(os.path.join(ROOT, "SYSTEM_PROMPT.md"))
    for c in COMMANDS:
        r.check("## %s" % c in cmds, "COMMANDS.md missing %s" % c)
        r.check(c in sysp, "SYSTEM_PROMPT.md missing %s" % c)
        r.check(c in agents, "AGENTS.md missing %s" % c)
    for i in range(1, 15):
        r.check("Pillar %d " % i in sysp, "SYSTEM_PROMPT.md missing pillar %d" % i)
    r.check("valid YAML frontmatter" in cmds or "YAML frontmatter" in cmds, "COMMANDS.md doctor yaml")
    r.check("githubusercontent.com" in cmds, "COMMANDS.md update source")
    static_docs(r, agents)
    r.mark("Static, frontmatter and token audit", t, f)


def static_docs(r, agents):
    readme = read(os.path.join(ROOT, "README.md"))
    for key in ["Created by Lingraj", "curl -sL https://githubusercontent.com | bash",
                "install.sh --local", "VERIFICATION_REPORT.md", "Codex", "Aider", "Windsurf",
                "Cline", "Roo", "Copilot", "Cursor", "Gemini", "Session Bootloader"]:
        r.check(key in readme, "README.md missing %s" % key)
    for i in range(1, 15):
        r.check("Pillar %d" % i in readme, "README.md missing pillar %d" % i)
    for c in COMMANDS:
        r.check(c in readme, "README.md missing %s" % c)
    lic = read(os.path.join(ROOT, "LICENSE"))
    r.check("MIT License" in lic, "LICENSE not MIT")
    r.check("Lingraj" in lic, "LICENSE attribution")
    r.check("WITHOUT WARRANTY OF ANY KIND" in lic.upper(), "LICENSE warranty clause")
    bench = read(os.path.join(ROOT, "benchmarks", "before_after.md"))
    for key in ["Code Diet", "Fingerprint", "RAG", "Before", "After", "Tokens"]:
        r.check(key in bench, "benchmarks missing %s" % key)
    r.check(bench.count("## ") >= 3, "benchmarks needs 3 proofs")
    inst = os.path.join(ROOT, "install.sh")
    r.check(os.access(inst, os.X_OK), "install.sh not executable")
    r.check(run(["bash", "-n", inst]).returncode == 0, "install.sh syntax")
    r.check(read(inst).startswith("#!/usr/bin/env bash"), "install.sh shebang")
    rag = read(os.path.join(ROOT, "scripts", "rag.py"))
    r.check("fts5" in rag, "rag.py fts5")
    r.check("LIKE" in rag, "rag.py like fallback")
    for mod in ["os", "re", "sqlite3", "sys"]:
        r.check(re.search(r"\b%s\b" % mod, rag) is not None, "rag.py stdlib %s" % mod)
    r.check("import requests" not in rag and "pip install" not in rag, "rag.py dependency")
    r.check(agents.count("Pillar ") >= 14, "AGENTS.md pillar count")


def breaker_titles(r):
    for rel in ("AGENTS.md", "SYSTEM_PROMPT.md"):
        paras = [" ".join(b.split()) for b in read(os.path.join(ROOT, rel)).split("\n\n")]
        p7 = next((b for b in paras if b.startswith("Pillar 7 ")), "")
        p10 = next((b for b in paras if b.startswith("Pillar 10 ")), "")
        r.check("2-Strike Circuit Breaker" in p7, "%s: pillar 7 breaker title" % rel)
        r.check("3-Pivot" in p7, "%s: pillar 7 pivot title" % rel)
        r.check("error signature" in p7, "%s: pillar 7 signature" % rel)
        r.check("Step-by-Step Pipeline" in p10, "%s: pillar 10 pipeline title" % rel)
        r.check("always active" in p10, "%s: pillar 10 always active" % rel)
        r.check("Run these steps now?" in p10, "%s: pillar 10 prompt gate" % rel)
    cmds = read(os.path.join(ROOT, "COMMANDS.md"))
    block = cmds.split("## /prompt", 1)[-1].split("## /trim", 1)[0]
    r.check("Run these steps now?" in block, "COMMANDS.md: /prompt gate line")
    r.check("Goal:" in block and "Steps:" in block, "COMMANDS.md: /prompt spec blocks")
    r.check("Edge Cases:" in block, "COMMANDS.md: /prompt edge cases")
    r.check("Open Questions:" in block, "COMMANDS.md: /prompt open questions")
    r.check("## Always-On Pipeline" in cmds, "COMMANDS.md: always-on section")


def pipeline_audit(r):
    t, f = r.total, len(r.fails)
    for rel in PIPE_DOCS:
        text = read(os.path.join(ROOT, rel))
        low = text.lower()
        for k in PIPE_KEYS:
            r.check(k in text, "%s: pipeline key %s" % (rel, k))
        for k in BREAK_KEYS:
            r.check(k.lower() in low, "%s: breaker key %s" % (rel, k))
        order = [text.find(x) for x in ("Goal:", "Steps:", "Edge Cases:")]
        r.check(min(order) >= 0 and order == sorted(order), "%s: spec block order" % rel)
        r.check("100 percent" in low, "%s: completion clause" % rel)
        r.check("strike 3" not in low and "3-strike" not in low, "%s: strike count drift" % rel)
        r.check("one step at a time" in low or "one at a time" in low, "%s: sequential clause" % rel)
    breaker_titles(r)
    r.mark("Step pipeline and circuit breaker audit", t, f)


def mdc_checks(r, tag, root):
    p = os.path.join(root, ".cursor", "rules", "devgraft.mdc")
    if not r.check(os.path.isfile(p), "%s: mdc missing" % tag):
        for n in ["open", "description", "always", "close", "body", "newline"]:
            r.check(False, "%s: mdc %s" % (tag, n))
        return
    text = read(p)
    lines = text.splitlines()
    r.check(lines[0] == "---", "%s: mdc frontmatter open" % tag)
    r.check(lines[1] == "description: devgraft Senior Engineer Rules", "%s: mdc description" % tag)
    r.check(lines[2] == "alwaysApply: true", "%s: mdc alwaysApply" % tag)
    r.check(lines[3] == "---", "%s: mdc frontmatter close" % tag)
    r.check(lines[4] == PTR, "%s: mdc pointer body" % tag)
    r.check(text.endswith("\n"), "%s: mdc trailing newline" % tag)


def project_checks(r, tag, root, seed, out):
    r.check("Welcome to devgraft" in out, "%s: banner line 1" % tag)
    r.check("Created by Lingraj" in out, "%s: banner line 2" % tag)
    r.check("Synced across" in out, "%s: banner line 3" % tag)
    r.check(not EMOJI.search(out), "%s: banner emoji" % tag)
    for rel in PAYLOAD:
        p = os.path.join(root, rel)
        same = os.path.isfile(p) and read(p) == read(os.path.join(ROOT, rel))
        r.check(same, "%s: payload %s" % (tag, rel))
    mdc_checks(r, tag, root)
    for rel in TARGETS:
        p = os.path.join(root, rel)
        n = read(p).splitlines().count(PTR) if os.path.isfile(p) else 0
        r.check(n == 1, "%s: pointer count %d in %s" % (tag, n, rel))
    aider = os.path.join(root, ".aider.conf.yml")
    if r.check(os.path.isfile(aider), "%s: aider config" % tag):
        conf = read(aider)
        r.check("AGENTS.md" in conf, "%s: aider AGENTS.md" % tag)
        r.check("COMMANDS.md" in conf, "%s: aider COMMANDS.md" % tag)
    gi = os.path.join(root, ".gitignore")
    if ".gitignore" in seed:
        ok = os.path.isfile(gi) and ".rag_index.db" in read(gi).splitlines()
        r.check(ok, "%s: gitignore entry" % tag)
    else:
        r.check(not os.path.exists(gi), "%s: gitignore created without need" % tag)
    for rel, body in seed.items():
        if rel in PAYLOAD:
            continue
        p = os.path.join(root, rel)
        cur = read(p) if os.path.isfile(p) else ""
        if rel == ".aider.conf.yml":
            kept = all(t in cur for t in re.findall(r"[\w./-]+", body))
        else:
            kept = bool(cur) and all(l in cur for l in body.splitlines() if l.strip())
        r.check(kept, "%s: preserved %s" % (tag, rel))


def base_projects():
    return [
        ("empty", {}),
        ("react_cursorrules", {"package.json": '{"name":"app"}\n', ".cursorrules": "# house rules\nuse pnpm only\n"}),
        ("python_no_newline", {"requirements.txt": "flask\n", "GEMINI.md": "# gemini\nprefer uv", "CLAUDE.md": "# claude\nterse replies"}),
        ("monorepo_copilot", {".github/copilot-instructions.md": "# copilot\nuse tabs\n", "pnpm-workspace.yaml": "packages:\n  - apps/*\n"}),
        ("aider_flow", {".aider.conf.yml": "model: gpt-4o\nread: [NOTES.md]\n"}),
        ("aider_block", {".aider.conf.yml": "model: sonnet\nread:\n  - NOTES.md\n"}),
        ("aider_scalar", {".aider.conf.yml": "read: NOTES.md\n"}),
        ("aider_no_read", {".aider.conf.yml": "model: sonnet\nauto-commits: false\n"}),
        ("gitignore_plain", {".gitignore": "node_modules\ndist\n"}),
        ("gitignore_no_newline", {".gitignore": "node_modules"}),
        ("windsurf_cline_roo", {".windsurfrules": "keep diffs small", ".clinerules": "no new deps", ".roorules": "ask before refactor"}),
        ("go_service", {"go.mod": "module svc\n", "main.go": "package main\n"}),
        ("rust_crate", {"Cargo.toml": "[package]\nname = \"x\"\n", "src/main.rs": "fn main() {}\n"}),
        ("all_pointers_present", {t: "# pre-existing\nkeep me\n" for t in TARGETS}),
        ("deep_nested_ts", {"a/b/c/d.ts": "export const x = 1\n"}),
        ("existing_agents_md", {"AGENTS.md": "# old agents\nreplace me\n", "SESSION_STATE.md": "Working: none\n"}),
        ("mixed_no_newline", {"GEMINI.md": "g", ".cursorrules": "c", ".roorules": "r", ".gitignore": "dist"}),
    ]


def scenarios():
    out = []
    for name, seed in base_projects():
        for suffix in ["plain", "with spaces", "dash-case"]:
            out.append(("%s [%s]" % (name, suffix), "%s %s" % (name, suffix) if suffix == "with spaces" else "%s-%s" % (name, suffix), seed))
    return out


def seed_project(root, seed):
    for rel, body in seed.items():
        p = os.path.join(root, rel)
        if os.path.dirname(rel):
            os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(body)


def install(root):
    return run(["bash", os.path.join(ROOT, "install.sh"), "--local", "--src", ROOT, "--dest", root])


def sandbox_sim(r, work):
    t, f = r.total, len(r.fails)
    for tag, folder, seed in scenarios():
        root = os.path.join(work, "sim", folder)
        os.makedirs(root, exist_ok=True)
        seed_project(root, seed)
        res = install(root)
        r.check(res.returncode == 0, "%s: exit %d %s" % (tag, res.returncode, res.stderr.strip()[:120]))
        project_checks(r, tag, root, seed, res.stdout)
    r.mark("Real-user sandbox simulation", t, f)


def mock_codebase(root):
    tree = {
        "app/server.py": "def boot_server(cfg):\n    return cfg\n" + "x = 1\n" * 60,
        "app/auth.ts": "export function verifyToken(req) { return req.token }\n" + "// pad\n" * 40,
        "lib/parse.go": "func ParsePayload(b []byte) error { return nil }\n",
        "lib/cache.rs": "fn warm_cache() -> u32 { 7 }\n",
        "docs/guide.md": "# Guide\nuse the queue_worker helper\n",
        "node_modules/pkg/index.js": "module.exports = function secretBundle() {}\n",
        ".git/config": "[core]\n",
        "notes.txt": "ignored_extension_marker\n",
    }
    for rel, body in tree.items():
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(body)


def rag_audit(r, work):
    t, f = r.total, len(r.fails)
    root = os.path.join(work, "rag")
    os.makedirs(root, exist_ok=True)
    mock_codebase(root)
    rag = os.path.join(ROOT, "scripts", "rag.py")
    t0 = time.time()
    res = run([sys.executable, rag, "index", "."], cwd=root)
    idx_s = time.time() - t0
    r.check(res.returncode == 0, "rag index exit %d: %s" % (res.returncode, res.stderr[:120]))
    r.check("indexed" in res.stdout, "rag index output")
    r.check(os.path.isfile(os.path.join(root, ".rag_index.db")), "rag db created")
    r.check(idx_s < 1.0, "rag index slow: %.2fs" % idx_s)
    probes = [("boot_server", "app/server.py"), ("verifyToken", "app/auth.ts"),
              ("ParsePayload", "lib/parse.go"), ("warm_cache", "lib/cache.rs"),
              ("queue_worker", "docs/guide.md")]
    for term, want in probes:
        t1 = time.time()
        out = run([sys.executable, rag, "search", term], cwd=root)
        took = time.time() - t1
        r.check(out.returncode == 0, "rag search %s exit" % term)
        r.check(want in out.stdout, "rag search %s missed %s" % (term, want))
        r.check(re.search(r"%s:\d+-\d+" % re.escape(want), out.stdout) is not None, "rag header %s" % term)
        heads = re.findall(r"^\S+:\d+-\d+$", out.stdout, re.M)
        r.check(len(heads) <= 3, "rag top-3 cap %s" % term)
        r.check(len(heads) >= 1, "rag empty result %s" % term)
        r.check(took < 1.0, "rag search slow %s: %.2fs" % (term, took))
        r.check("node_modules" not in out.stdout, "rag leaked node_modules on %s" % term)
        r.check(".git/" not in out.stdout, "rag leaked .git on %s" % term)
        r.check("ignored_extension_marker" not in out.stdout, "rag indexed .txt on %s" % term)
    miss = run([sys.executable, rag, "search", "zzz_no_such_symbol_zzz"], cwd=root)
    r.check(miss.returncode == 0 and "no match" in miss.stdout, "rag miss path")
    bad = run([sys.executable, rag, "explode"], cwd=root)
    r.check(bad.returncode == 2, "rag usage exit code")
    fresh = os.path.join(work, "rag_empty")
    os.makedirs(fresh, exist_ok=True)
    cold = run([sys.executable, rag, "search", "anything"], cwd=fresh)
    r.check(cold.returncode == 1, "rag missing-index exit code")
    r.check("no index" in cold.stderr, "rag missing-index message")
    r.mark("Local RAG indexing and retrieval audit", t, f)


def idempotency(r, work):
    t, f = r.total, len(r.fails)
    picks = ["react_cursorrules", "aider_flow", "aider_block", "all_pointers_present", "mixed_no_newline"]
    bases = dict(base_projects())
    for name in picks:
        seed = bases[name]
        root = os.path.join(work, "idem", name)
        os.makedirs(root, exist_ok=True)
        seed_project(root, seed)
        for i in range(10):
            res = install(root)
            tag = "%s run %d" % (name, i + 1)
            r.check(res.returncode == 0, "%s: exit %d" % (tag, res.returncode))
            for rel in TARGETS:
                n = read(os.path.join(root, rel)).splitlines().count(PTR)
                r.check(n == 1, "%s: %s has %d pointers" % (tag, rel, n))
            conf = read(os.path.join(root, ".aider.conf.yml"))
            r.check(conf.count("AGENTS.md") == 1, "%s: aider AGENTS.md duplicated" % tag)
            r.check(conf.count("COMMANDS.md") == 1, "%s: aider COMMANDS.md duplicated" % tag)
            mdc = read(os.path.join(root, ".cursor", "rules", "devgraft.mdc"))
            r.check(mdc.count(PTR) == 1, "%s: mdc duplicated" % tag)
            r.check(mdc.count("---") == 2, "%s: mdc frontmatter corrupt" % tag)
            if ".gitignore" in seed:
                gi = read(os.path.join(root, ".gitignore")).splitlines()
                r.check(gi.count(".rag_index.db") == 1, "%s: gitignore duplicated" % tag)
    r.mark("Idempotency stress test", t, f)


def write_report(r, secs):
    lines = ["# devgraft Verification Report", "",
             "Created by Lingraj. Generated by `python3 tests/verify.py`.", "",
             "Date (UTC): %s" % time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()),
             "Runtime: %.1fs" % secs,
             "Python: %s" % sys.version.split()[0], "",
             "## Totals", "",
             "Assertions run: %d" % r.total,
             "Passed: %d" % (r.total - len(r.fails)),
             "Failed: %d" % len(r.fails), "",
             "## Sections", "",
             "| Section | Assertions | Failures |", "| --- | --- | --- |"]
    for name, n, bad in r.sections:
        lines.append("| %s | %d | %d |" % (name, n, bad))
    lines += ["", "## Scope", "",
              "Static audit covers every tracked file for banned words, stub markers, divider",
              "banners, step comments, emojis, stray non-ascii bytes, CRLF, the AGENTS.md 68-line",
              "budget, all 14 pillars, all 8 commands, and the Cursor rule frontmatter contract.",
              "The pipeline audit cross-checks AGENTS.md, COMMANDS.md, SYSTEM_PROMPT.md and README.md",
              "for the Goal/Steps/Edge Cases spec block, the /prompt gate line, and a 2-strike breaker",
              "that is stated identically in all four, with no drift to a third attempt.",
              "Words quoted inside backticks are read as specification, not as output, so the ban",
              "list in AGENTS.md is exempt from its own scan.",
              "Sandbox simulation installs into %d generated projects under /tmp, including folder" % len(scenarios()),
              "names with spaces, files with no trailing newline, and pre-existing agent rules.",
              "Idempotency runs the installer 10 times per project and counts pointer lines.", "",
              "## Result", ""]
    if r.fails:
        lines.append("FAIL: %d assertion(s) below." % len(r.fails))
        lines += ["", "```text"] + r.fails[:200] + ["```"]
    else:
        lines.append("PASS: %d of %d assertions passed with exit code 0." % (r.total, r.total))
    with open(os.path.join(ROOT, "VERIFICATION_REPORT.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def main():
    r = Report()
    t0 = time.time()
    work = tempfile.mkdtemp(prefix="devgraft_verify_")
    try:
        static_audit(r)
        pipeline_audit(r)
        sandbox_sim(r, work)
        rag_audit(r, work)
        idempotency(r, work)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    write_report(r, time.time() - t0)
    for msg in r.fails[:30]:
        print("FAIL %s" % msg)
    print("%d/%d assertions passed in %.1fs" % (r.total - len(r.fails), r.total, time.time() - t0))
    return 1 if r.fails else 0


if __name__ == "__main__":
    sys.exit(main())
