param(
  [switch]$Symlink,
  [string]$Target = (Join-Path $HOME ".gemini\config\skills"),
  [string]$Skill = "",
  [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillsRoot = Join-Path $repoRoot "skills"

if (-not (Test-Path -LiteralPath $skillsRoot)) {
  throw "Skills directory not found: $skillsRoot"
}

if (-not ("NativePathResolver" -as [type])) {
  Add-Type -TypeDefinition @"
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

public static class NativePathResolver {
  private const uint FILE_SHARE_READ = 0x00000001;
  private const uint FILE_SHARE_WRITE = 0x00000002;
  private const uint FILE_SHARE_DELETE = 0x00000004;
  private const uint OPEN_EXISTING = 3;
  private const uint FILE_FLAG_BACKUP_SEMANTICS = 0x02000000;
  private const uint VOLUME_NAME_DOS = 0x0;

  [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
  private static extern SafeFileHandle CreateFileW(
    string lpFileName,
    uint dwDesiredAccess,
    uint dwShareMode,
    IntPtr lpSecurityAttributes,
    uint dwCreationDisposition,
    uint dwFlagsAndAttributes,
    IntPtr hTemplateFile
  );

  [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
  private static extern uint GetFinalPathNameByHandleW(
    SafeFileHandle hFile,
    StringBuilder lpszFilePath,
    uint cchFilePath,
    uint dwFlags
  );

  public static string GetFinalPath(string path) {
    using (SafeFileHandle handle = CreateFileW(
      path,
      0,
      FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
      IntPtr.Zero,
      OPEN_EXISTING,
      FILE_FLAG_BACKUP_SEMANTICS,
      IntPtr.Zero
    )) {
      if (handle.IsInvalid) {
        throw new Win32Exception(Marshal.GetLastWin32Error(), "CreateFileW failed for: " + path);
      }
      StringBuilder sb = new StringBuilder(512);
      uint len = GetFinalPathNameByHandleW(handle, sb, (uint)sb.Capacity, VOLUME_NAME_DOS);
      if (len == 0) {
        throw new Win32Exception(Marshal.GetLastWin32Error(), "GetFinalPathNameByHandleW failed for: " + path);
      }
      if (len >= sb.Capacity) {
        sb = new StringBuilder((int)len + 1);
        len = GetFinalPathNameByHandleW(handle, sb, (uint)sb.Capacity, VOLUME_NAME_DOS);
        if (len == 0 || len >= sb.Capacity) {
          throw new Win32Exception(Marshal.GetLastWin32Error(), "GetFinalPathNameByHandleW failed for: " + path);
        }
      }
      return sb.ToString();
    }
  }
}
"@
}

function Normalize-WinPath {
  param([Parameter(Mandatory = $true)][string]$Path)
  $p = $Path
  if ($p.StartsWith('\\?\UNC\', [StringComparison]::OrdinalIgnoreCase)) {
    $p = '\\' + $p.Substring(8)
  } elseif ($p.StartsWith('\\?\', [StringComparison]::OrdinalIgnoreCase)) {
    $p = $p.Substring(4)
  }
  $p = $p.Replace('/', '\')
  $root = [IO.Path]::GetPathRoot($p)
  $rootLen = if ($root) { $root.Length } else { 0 }
  while ($p.Length -gt $rootLen -and $p.EndsWith('\')) {
    $p = $p.Substring(0, $p.Length - 1)
  }
  return $p
}

function Resolve-RealPath {
  param([Parameter(Mandatory = $true)][string]$Path)
  $stripped = Normalize-WinPath $Path
  $providerPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($stripped)
  $full = Normalize-WinPath ([IO.Path]::GetFullPath($providerPath))

  $tail = [System.Collections.Generic.List[string]]::new()
  $cur = $full
  while (-not ([IO.Directory]::Exists($cur) -or [IO.File]::Exists($cur))) {
    $parent = [IO.Path]::GetDirectoryName($cur)
    if ([string]::IsNullOrEmpty($parent) -or $parent -eq $cur) {
      break
    }
    $leaf = [IO.Path]::GetFileName($cur)
    if ($leaf) {
      $tail.Add($leaf)
    }
    $cur = $parent
  }

  if ([IO.Directory]::Exists($cur) -or [IO.File]::Exists($cur)) {
    $cur = Normalize-WinPath ([NativePathResolver]::GetFinalPath($cur))
  }

  for ($i = $tail.Count - 1; $i -ge 0; $i--) {
    $cur = Join-Path $cur $tail[$i]
  }
  return (Normalize-WinPath ([IO.Path]::GetFullPath($cur)))
}

function Test-PathSameOrUnder {
  param(
    [Parameter(Mandatory = $true)][string]$Candidate,
    [Parameter(Mandatory = $true)][string]$Base
  )
  $normCandidate = Normalize-WinPath $Candidate
  $normBase = Normalize-WinPath $Base
  if ($normCandidate.Equals($normBase, [StringComparison]::OrdinalIgnoreCase)) {
    return $true
  }
  $prefix = if ($normBase.EndsWith('\')) { $normBase } else { $normBase + '\' }
  return $normCandidate.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)
}

$resolvedSkillsRoot = Resolve-RealPath $skillsRoot
$resolvedTarget = Resolve-RealPath $Target
if (Test-PathSameOrUnder -Candidate $resolvedTarget -Base $resolvedSkillsRoot) {
  throw "Target directory '$resolvedTarget' must not equal or reside under '$resolvedSkillsRoot'"
}

function Assert-SafeDestination {
  param(
    [Parameter(Mandatory = $true)][string]$Path,
    [Parameter(Mandatory = $true)][string[]]$ProtectedRoots
  )
  try {
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
  } catch [System.Management.Automation.ItemNotFoundException] {
    return $null
  }
  if (-not ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
    $resolvedDest = Resolve-RealPath $item.FullName
    foreach ($root in $ProtectedRoots) {
      if (
        (Test-PathSameOrUnder -Candidate $resolvedDest -Base $root) -or
        (Test-PathSameOrUnder -Candidate $root -Base $resolvedDest)
      ) {
        throw "Destination '$resolvedDest' overlaps protected path '$root'"
      }
    }
  }
  return $item
}

function Remove-ExistingDestination {
  param(
    [Parameter(Mandatory = $true)][string]$Path,
    [Parameter(Mandatory = $true)][string[]]$ProtectedRoots
  )
  $item = Assert-SafeDestination -Path $Path -ProtectedRoots $ProtectedRoots
  if (-not $item) {
    return
  }
  if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
    if ($item.PSIsContainer) {
      [IO.Directory]::Delete($item.FullName)
    } else {
      [IO.File]::Delete($item.FullName)
    }
  } else {
    Remove-Item -LiteralPath $item.FullName -Recurse -Force
  }
}

$skillDirs = Get-ChildItem -LiteralPath $skillsRoot -Directory | Sort-Object Name
if ($Skill) {
  $skillDirs = $skillDirs | Where-Object { $_.Name -eq $Skill }
  if (-not $skillDirs) {
    throw "Skill '$Skill' not found under $skillsRoot"
  }
}

if (-not $DryRun) {
  [IO.Directory]::CreateDirectory($resolvedTarget) | Out-Null
}

foreach ($dir in $skillDirs) {
  $resolvedDir = Resolve-RealPath $dir.FullName
  $protectedRoots = @($resolvedSkillsRoot, $resolvedDir)
  $dest = Join-Path $resolvedTarget $dir.Name
  $null = Assert-SafeDestination -Path $dest -ProtectedRoots $protectedRoots

  if ($Symlink) {
    if ($DryRun) {
      Write-Host "[DRY-RUN] Would junction '$dest' -> '$resolvedDir'"
    } else {
      Remove-ExistingDestination -Path $dest -ProtectedRoots $protectedRoots
      New-Item -ItemType Junction -Path $dest -Target $resolvedDir | Out-Null
      Write-Host "Linked '$($dir.Name)' -> '$dest' (junction)"
    }
  } else {
    if ($DryRun) {
      Write-Host "[DRY-RUN] Would sync-copy '$resolvedDir' -> '$dest'"
    } else {
      Remove-ExistingDestination -Path $dest -ProtectedRoots $protectedRoots
      Copy-Item -LiteralPath $resolvedDir -Destination $dest -Recurse -Force
      Write-Host "Installed '$($dir.Name)' -> '$dest' (copy)"
    }
  }
}

if ($DryRun) {
  Write-Host "Dry run complete. No files were modified."
} else {
  Write-Host "Done. Start a new Antigravity chat to use installed skills."
}
