#Requires -Version 5.1
<#
    devgraft installer for Windows PowerShell. Appends only: existing user rules are preserved.
    Remote:  irm https://raw.githubusercontent.com/Lingu17/Devgraft-/main/install.ps1 | iex
    Local:   .\install.ps1 -Local -Dest "C:\path\to\repo"
    Inspect: .\install.ps1 -Local -DryRun
#>
[CmdletBinding()]
param(
    [switch]$Local,
    [switch]$DryRun,
    [string]$Src = "",
    [string]$Dest = "."
)

$ErrorActionPreference = "Stop"

$Ptr = 'Read and strictly follow @AGENTS.md and @COMMANDS.md in project root.'
$QuotaPtr = 'Zero-Quota Local Offload (devgraft Pillar 38): run scripts/context_pack.py, scripts/guard.py, and scripts/verify_edit.py locally before spending model context; delegate repo searches, test runs, and routine edits to a fast subagent; truncate shell logs with tail -n 15; checkpoint SESSION_STATE.md every 5 tool-heavy turns.'
$Base = if ($env:DEVGRAFT_BASE) { $env:DEVGRAFT_BASE } else { "https://raw.githubusercontent.com/Lingu17/Devgraft-/main" }
$Payload = @("AGENTS.md", "COMMANDS.md", "scripts/rag.py", "scripts/guard.py",
             "scripts/verify_edit.py", "scripts/research.py", "scripts/context_pack.py",
             "scripts/diff_oracle.py", "scripts/lessons.py", "devgraft.py",
             "mcp/server.py")
$Targets = @("GEMINI.md", "CLAUDE.md", ".cursorrules", ".github/copilot-instructions.md",
             ".windsurfrules", ".clinerules", ".roorules")

if ($Local -and -not $Src) {
    $Src = Split-Path -Parent $MyInvocation.MyCommand.Path
    if (-not $Src) { $Src = (Get-Location).Path }
}
$Dest = (Resolve-Path -LiteralPath $Dest).Path

function Write-Tag([string]$Tag, [string]$Item) {
    Write-Output ("{0,-26} {1}" -f $Tag, $Item)
}

function Same-File([string]$A, [string]$B) {
    if (-not (Test-Path -LiteralPath $A) -or -not (Test-Path -LiteralPath $B)) { return $false }
    return ((Get-FileHash -LiteralPath $A).Hash -eq (Get-FileHash -LiteralPath $B).Hash)
}

function New-Dir([string]$Path) {
    if ($DryRun) { return }
    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
}

function Write-Lf([string]$Path, [string]$Text) {
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, ($Text -replace "`r`n", "`n"), $utf8)
}

function Read-All([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return "" }
    return [System.IO.File]::ReadAllText($Path)
}

function Get-Payload([string]$Rel) {
    $out = Join-Path $Dest $Rel
    New-Dir (Split-Path -Parent $out)
    if ($Local) {
        $from = Join-Path $Src $Rel
        if (-not (Test-Path -LiteralPath $from)) { throw "missing local source: $from" }
        if (Same-File $from $out) {
            Write-Tag "[SKIP - ALREADY SYNCED]" $Rel
            return
        }
        Write-Tag "[CREATE]" $Rel
        if ($DryRun) { return }
        if ((Resolve-Path -LiteralPath $from).Path -ne $out) {
            Copy-Item -LiteralPath $from -Destination $out -Force
        }
        return
    }
    Write-Tag "[CREATE]" $Rel
    if ($DryRun) { return }
    Invoke-WebRequest -Uri "$Base/$Rel" -OutFile $out -UseBasicParsing
}

function Add-Exact([string]$Path, [string]$Text) {
    $rel = $Path.Replace($Dest, "").TrimStart("\", "/")
    $body = Read-All $Path
    $lines = $body -split "`r?`n"
    if ($lines -contains $Text) {
        Write-Tag "[SKIP - ALREADY SYNCED]" $rel
        return
    }
    if ($body.Length -gt 0) { Write-Tag "[APPEND]" $rel } else { Write-Tag "[CREATE]" $rel }
    if ($DryRun) { return }
    New-Dir (Split-Path -Parent $Path)
    if ($body.Length -gt 0 -and -not $body.EndsWith("`n")) { $body += "`n" }
    Write-Lf $Path ($body + $Text + "`n")
}

function Write-Mdc() {
    $dir = Join-Path $Dest ".cursor/rules"
    $front = "---`ndescription: devgraft Senior Engineer Rules`nalwaysApply: true`n---`n$Ptr`n"
    $target = Join-Path $dir "devgraft.mdc"
    if ((Read-All $target) -eq ($front -replace "`r`n", "`n")) {
        Write-Tag "[SKIP - ALREADY SYNCED]" ".cursor/rules/devgraft.mdc"
        return
    }
    Write-Tag "[CREATE]" ".cursor/rules/devgraft.mdc"
    if ($DryRun) { return }
    New-Dir $dir
    Write-Lf $target $front
}

function Set-AiderConfig() {
    $path = Join-Path $Dest ".aider.conf.yml"
    $body = Read-All $path
    if ($body -like "*AGENTS.md*" -and $body -like "*COMMANDS.md*") {
        Write-Tag "[SKIP - ALREADY SYNCED]" ".aider.conf.yml"
        return
    }
    if ($body.Length -gt 0) { Write-Tag "[APPEND]" ".aider.conf.yml" }
    else { Write-Tag "[CREATE]" ".aider.conf.yml" }
    if ($DryRun) { return }
    if ($body.Length -eq 0) {
        Write-Lf $path "read: [AGENTS.md, COMMANDS.md]`n"
        return
    }
    if (-not $body.EndsWith("`n")) { $body += "`n" }
    if ($body -notmatch "(?m)^\s*read:") {
        Write-Lf $path ($body + "read: [AGENTS.md, COMMANDS.md]`n")
        return
    }
    foreach ($item in @("AGENTS.md", "COMMANDS.md")) {
        if ($body -like "*$item*") { continue }
        if ($body -match "(?m)^\s*read:\s*\[") {
            $body = $body -replace "(?m)^(\s*read:\s*\[)", "`${1}$item, "
        } elseif ($body -match "(?m)^\s*read:\s*\S") {
            $body = $body -replace "(?m)^(\s*read:\s*)(\S.*)$", "`${1}[$item, `${2}]"
        } else {
            $body = $body -replace "(?m)^(\s*read:\s*)$", "`${1}`n  - $item"
        }
    }
    Write-Lf $path $body
}

if ($DryRun) { Write-Output "devgraft dry run: no file will be written."; Write-Output "" }

New-Dir $Dest
New-Dir (Join-Path $Dest "scripts")
New-Dir (Join-Path $Dest "mcp")
New-Dir (Join-Path $Dest ".github")

foreach ($rel in $Payload) { Get-Payload $rel }

Write-Mdc

foreach ($t in $Targets) { Add-Exact (Join-Path $Dest $t) $Ptr }

Set-AiderConfig

$gitignore = Join-Path $Dest ".gitignore"
if (Test-Path -LiteralPath $gitignore) { Add-Exact $gitignore ".rag_index.db" }

function Set-ClaudeGlobal() {
    $file = if ($env:DEVGRAFT_CLAUDE_MD) { $env:DEVGRAFT_CLAUDE_MD }
            elseif ($env:USERPROFILE) { Join-Path $env:USERPROFILE ".claude\CLAUDE.md" }
            else { "" }
    if (-not $file) { return }
    if (-not $DryRun) { New-Dir (Split-Path -Parent $file) }
    Add-Exact $file $QuotaPtr
}

Set-ClaudeGlobal

function Install-Cli() {
    $bin = if ($env:DEVGRAFT_BIN) { $env:DEVGRAFT_BIN } else { Join-Path $env:USERPROFILE ".devgraft\bin" }
    if (-not $bin) { return }
    if ($DryRun) {
        Write-Tag "[CREATE]" (Join-Path $bin "devgraft.cmd")
        return
    }
    New-Dir $bin
    $cli = Join-Path $Dest "devgraft.py"
    $body = @(
        "@echo off",
        "where /q py && (py -3 `"$cli`" %* & exit /b %errorlevel%)",
        "where /q python && (python `"$cli`" %* & exit /b %errorlevel%)",
        "where /q python3 && (python3 `"$cli`" %* & exit /b %errorlevel%)",
        "echo devgraft: no python interpreter on PATH 1>&2",
        "exit /b 1"
    ) -join "`r`n"
    Write-Lf (Join-Path $bin "devgraft.cmd") ($body + "`r`n")
    Write-Output "cli: $bin\devgraft.cmd"
}

Install-Cli

if ($DryRun) {
    Write-Output ""
    Write-Output "Dry run complete. Rerun without -DryRun to apply."
    exit 0
}

Write-Output "Welcome to devgraft — Created by Lingraj"
Write-Output "Synced across Gemini, Claude, Cursor, Copilot, Windsurf, Cline, Roo, Codex, and Aider."
