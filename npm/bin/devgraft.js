#!/usr/bin/env node
"use strict";
// Thin shim: npm only carries this file. The rules and scripts live in ~/.devgraft,
// synced on first run, so no workspace ever receives a .md or .py file.
const { spawnSync } = require("child_process");
const { existsSync } = require("fs");
const { join } = require("path");
const os = require("os");

const home = process.env.DEVGRAFT_HOME || join(os.homedir(), ".devgraft");
const repo = process.env.DEVGRAFT_REPO || "https://github.com/Lingu17/Devgraft-";

function python() {
  for (const cand of ["python3", "python", "py"]) {
    const probe = spawnSync(cand, ["-c", "import sys;sys.exit(0 if sys.version_info>=(3,8) else 1)"],
      { stdio: "ignore" });
    if (probe.status === 0) return cand;
  }
  return "";
}

function bundled() {
  // The published package carries the whole tree, so an install needs no network at all.
  const root = join(__dirname, "..", "..");
  return existsSync(join(root, "devgraft.py")) && existsSync(join(root, "mcp", "server.py"))
    ? root : "";
}

function sync() {
  if (existsSync(join(home, "devgraft.py"))) return true;
  const git = spawnSync("git", ["clone", "--depth", "1", "--quiet", repo, home], { stdio: "ignore" });
  return git.status === 0 && existsSync(join(home, "devgraft.py"));
}

const args = process.argv.slice(2);
// postinstall runs wire as a convenience. A build container without python must not
// fail the whole install over it, so that path reports and exits clean.
const optional = args[0] === "wire";
const py = python();
if (!py) {
  process.stderr.write("devgraft: needs python 3.8 or newer on PATH" +
    (optional ? ", skipping the wire step\n" : "\n"));
  process.exit(optional ? 0 : 1);
}
const root = bundled();
if (!root && !sync()) {
  process.stderr.write("devgraft: could not fetch " + repo + "\n");
  process.exit(optional ? 0 : 1);
}

const tree = root || home;
const sep = process.platform === "win32" ? ";" : ":";
const env = Object.assign({}, process.env, {
  PYTHONPATH: tree + (process.env.PYTHONPATH ? sep + process.env.PYTHONPATH : ""),
  DEVGRAFT_ROOT: tree,
  DEVGRAFT_HOME: home,
});
const run = spawnSync(py, ["-m", "devgraft"].concat(args), { stdio: "inherit", env });
process.exit(run.status === null ? 1 : run.status);
