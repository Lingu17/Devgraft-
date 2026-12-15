#Requires -Version 5.1
<#
    devgraft installer for Windows PowerShell. Appends only: existing user rules are preserved.
    Remote:  irm https://raw.githubusercontent.com/Lingu17/Devgraft-/main/install.ps1 | iex
    Local:   .\install.ps1 -Local -Dest "C:\path\to\repo"
#>
[CmdletBinding()]
param(
    [switch]$Local,
    [string]$Src = "",
    [string]$Dest = "."
)

$ErrorActionPreference = "Stop"

$Ptr = 'Read and strictly follow @AGENTS.md and @COMMANDS.md in project root.'
$Base = if ($env:DEVGRAFT_BASE) { $env:DEVGRAFT_BASE } else { "https://raw.githubusercontent.com/Lingu17/Devgraft-/main" }
$Payload = @("AGENTS.md", "COMMANDS.md", "scripts/rag.py", "devgraft.py", "mcp/server.py")
$Targets = @("GEMINI.md", "CLAUDE.md", ".cursorrules", ".github/copilot-instructions.md",
             ".windsurfrules", ".clinerules", ".roorules")

if ($Local -and -not $Src) {
    $Src = Split-Path -Parent $MyInvocation.MyCommand.Path
    if (-not $Src) { $Src = (Get-Location).Path }
}
$Dest = (Resolve-Path -LiteralPath $Dest).Path

function New-Dir([string]$Path) {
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
        if ((Resolve-Path -LiteralPath $from).Path -ne $out) {
            Copy-Item -LiteralPath $from -Destination $out -Force
        }
        return
    }
    Invoke-WebRequest -Uri "$Base/$Rel" -OutFile $out -UseBasicParsing
}

function Add-Exact([string]$Path, [string]$Text) {
    New-Dir (Split-Path -Parent $Path)
    $body = Read-All $Path
    $lines = $body -split "`r?`n"
    if ($lines -contains $Text) { return }
    if ($body.Length -gt 0 -and -not $body.EndsWith("`n")) { $body += "`n" }
    Write-Lf $Path ($body + $Text + "`n")
}

function Write-Mdc() {
    $dir = Join-Path $Dest ".cursor/rules"
    New-Dir $dir
    $front = "---`ndescription: devgraft Senior Engineer Rules`nalwaysApply: true`n---`n$Ptr`n"
    Write-Lf (Join-Path $dir "devgraft.mdc") $front
}

function Set-AiderConfig() {
    $path = Join-Path $Dest ".aider.conf.yml"
    $body = Read-All $path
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

function Install-Cli() {
    $bin = if ($env:DEVGRAFT_BIN) { $env:DEVGRAFT_BIN } else { Join-Path $env:USERPROFILE ".devgraft\bin" }
    if (-not $bin) { return }
    New-Dir $bin
    $cli = Join-Path $Dest "devgraft.py"
    Write-Lf (Join-Path $bin "devgraft.cmd") "@echo off`r`npython `"$cli`" %*`r`n"
    Write-Output "cli: $bin\devgraft.cmd"
}

Install-Cli

Write-Output "Welcome to devgraft — Created by Lingraj"
Write-Output "Synced across Gemini, Claude, Cursor, Copilot, Windsurf, Cline, Roo, Codex, and Aider."
