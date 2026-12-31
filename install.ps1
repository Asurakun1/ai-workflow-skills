param(
  [switch]$Symlink,
  [string]$Target = (Join-Path $HOME ".gemini\config\skills"),
  [string]$Skill = "",
  [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillsRoot = Join-Path $repoRoot "skills"

if (-not (Test-Path $skillsRoot)) {
  throw "Skills directory not found: $skillsRoot"
}

$skillDirs = Get-ChildItem -Path $skillsRoot -Directory | Sort-Object Name
if ($Skill) {
  $skillDirs = $skillDirs | Where-Object { $_.Name -eq $Skill }
  if (-not $skillDirs) {
    throw "Skill '$Skill' not found under $skillsRoot"
  }
}

if (-not $DryRun) {
  New-Item -ItemType Directory -Force -Path $Target | Out-Null
}

foreach ($dir in $skillDirs) {
  $dest = Join-Path $Target $dir.Name
  if ($Symlink) {
    if ($DryRun) {
      Write-Host "[DRY-RUN] Would junction '$dest' -> '$($dir.FullName)'"
    } else {
      if (Test-Path $dest) {
        Remove-Item -Path $dest -Recurse -Force
      }
      New-Item -ItemType Junction -Path $dest -Target $dir.FullName | Out-Null
      Write-Host "Linked '$($dir.Name)' -> '$dest' (junction)"
    }
  } else {
    if ($DryRun) {
      Write-Host "[DRY-RUN] Would sync-copy '$($dir.FullName)' -> '$dest'"
    } else {
      if (Test-Path $dest) {
        Remove-Item -Path $dest -Recurse -Force
      }
      Copy-Item -Path $dir.FullName -Destination $dest -Recurse -Force
      Write-Host "Installed '$($dir.Name)' -> '$dest' (copy)"
    }
  }
}

if ($DryRun) {
  Write-Host "Dry run complete. No files were modified."
} else {
  Write-Host "Done. Start a new Antigravity chat to use installed skills."
}
