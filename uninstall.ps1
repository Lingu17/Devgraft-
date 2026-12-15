#Requires -Version 5.1
<#
    devgraft uninstaller for Windows PowerShell.
    Removes only what devgraft installed. Rules you wrote yourself are kept.
    .\uninstall.ps1 -Dest "C:\path\to\repo" [-PurgeConfig]
#>
[CmdletBinding()]
param(
    [switch]$Local,
    [string]$Dest = ".",
    [switch]$PurgeConfig
)

$ErrorActionPreference = "Stop"

$Ptr = 'Read and strictly follow @AGENTS.md and @COMMANDS.md in project root.'
$Managed = @("AGENTS.md", "COMMANDS.md", "scripts/rag.py", "devgraft.py", "mcp/server.py",
             ".cursor/rules/devgraft.mdc", ".rag_index.db")
$Targets = @("GEMINI.md", "CLAUDE.md", ".cursorrules", ".github/copilot-instructions.md",
             ".windsurfrules", ".clinerules", ".roorules")

$Dest = (Resolve-Path -LiteralPath $Dest).Path

function Write-Lf([string]$Path, [string]$Text) {
    $utf8 = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($Path, ($Text -replace "`r`n", "`n"), $utf8)
}

function Remove-Line([string]$Path, [string]$Text) {
    if (-not (Test-Path -LiteralPath $Path)) { return }
    $kept = @([System.IO.File]::ReadAllText($Path) -split "`r?`n" | Where-Object { $_ -ne $Text })
    while ($kept.Count -gt 0 -and $kept[-1] -eq "") { $kept = $kept[0..($kept.Count - 2)] }
    if ($kept.Count -eq 0) {
        Remove-Item -LiteralPath $Path -Force
        return
    }
    Write-Lf $Path (($kept -join "`n") + "`n")
}

function Clear-AiderConfig() {
    $path = Join-Path $Dest ".aider.conf.yml"
    if (-not (Test-Path -LiteralPath $path)) { return }
    $body = [System.IO.File]::ReadAllText($path)
    $body = $body -replace "AGENTS\.md, ", "" -replace "COMMANDS\.md, ", ""
    $body = $body -replace ", AGENTS\.md\]", "]" -replace ", COMMANDS\.md\]", "]"
    $body = $body -replace "\[AGENTS\.md\]", "[]" -replace "\[COMMANDS\.md\]", "[]"
    $kept = @($body -split "`r?`n" | Where-Object {
        $_ -ne "  - AGENTS.md" -and $_ -ne "  - COMMANDS.md" -and $_ -notmatch "^\s*read:\s*\[\s*\]\s*$"
    })
    while ($kept.Count -gt 0 -and $kept[-1] -eq "") { $kept = $kept[0..($kept.Count - 2)] }
    if ($kept.Count -eq 0) {
        Remove-Item -LiteralPath $path -Force
        return
    }
    Write-Lf $path (($kept -join "`n") + "`n")
}

foreach ($rel in $Managed) {
    $path = Join-Path $Dest $rel
    if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
}

foreach ($t in $Targets) { Remove-Line (Join-Path $Dest $t) $Ptr }

Clear-AiderConfig

Remove-Line (Join-Path $Dest ".gitignore") ".rag_index.db"

foreach ($dir in @(".cursor/rules", ".cursor", "mcp", "scripts")) {
    $path = Join-Path $Dest $dir
    if ((Test-Path -LiteralPath $path) -and -not (Get-ChildItem -LiteralPath $path -Force)) {
        Remove-Item -LiteralPath $path -Force
    }
}

if ($PurgeConfig) {
    $cfg = Join-Path $env:USERPROFILE ".devgraft"
    if (Test-Path -LiteralPath $cfg) { Remove-Item -LiteralPath $cfg -Recurse -Force }
    Write-Output "Removed the saved provider config and the devgraft CLI wrapper."
}

Write-Output "devgraft removed from $Dest"
Write-Output "Your own rules in the agent files were kept. Created by Lingraj."
