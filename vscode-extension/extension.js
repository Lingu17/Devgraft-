// devgraft for VS Code, Copilot, and Windsurf. No dependencies, no bundler, no network calls.
const vscode = require("vscode");

const PY = process.platform === "win32" ? "py" : "python3";

function root() {
  const folders = vscode.workspace.workspaceFolders;
  if (!folders || folders.length === 0) {
    vscode.window.showErrorMessage("devgraft: open a folder first.");
    return "";
  }
  return folders[0].uri.fsPath;
}

function shell(name, line) {
  const dir = root();
  if (!dir) {
    return;
  }
  const term = vscode.window.createTerminal({ name: name, cwd: dir });
  term.show(true);
  term.sendText(line, true);
}

function activate(ctx) {
  ctx.subscriptions.push(
    vscode.commands.registerCommand("devgraft.init", function () {
      const unix = "curl -sL " +
        "https://raw.githubusercontent.com/Lingu17/Devgraft-/main/install.sh | bash";
      const win = "irm " +
        "https://raw.githubusercontent.com/Lingu17/Devgraft-/main/install.ps1 | iex";
      shell("devgraft install", process.platform === "win32" ? win : unix);
    }),
    vscode.commands.registerCommand("devgraft.doctor", function () {
      shell("devgraft doctor", PY + " devgraft.py doctor");
    })
  );
}

function deactivate() {}

module.exports = { activate, deactivate };
