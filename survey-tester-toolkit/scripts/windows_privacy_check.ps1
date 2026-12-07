# Is this folder private to the person running the check? See references/browser-host.md.
# Uses cmdlets, operators and Windows commands only, so that it also runs under PowerShell
# Constrained Language Mode. It holds no double quotation marks because the host passes it as text.
# It reads permissions. It changes them only when SFC_PROTECT_NEW_STATE is 1, on a folder the host has just made.
# Paths: SFC_PRIVATE_PATHS (a JSON list), or the current folder when run by hand.
# Last line: SFC-PRIVACY private | unchecked REASON | open REASON. No account is named.
$ErrorActionPreference = 'Stop'
$worst = 'private'
$why = ''
try {
  $system = Join-Path $env:SystemRoot 'System32'
  $line = (& (Join-Path $system 'whoami.exe') /user /fo csv /nh) -join ' '
  if (-not ($line -match '(S-1-[0-9-]+)\W*$')) { throw 'identity_unavailable' }
  $me = $line -replace '^.*(S-1-[0-9-]+)\W*$', '$1'
  $trusted = @($me, 'S-1-5-18', 'SY', 'S-1-5-32-544', 'BA', 'S-1-3-0', 'CO')
  $mine = @($me)
  # The short form of the built-in local administrator, when that is the account running the check.
  if ($me -match '-500$') { $trusted += 'LA'; $mine += 'LA' }
  if ($env:SFC_PRIVATE_PATHS) { $paths = ConvertFrom-Json $env:SFC_PRIVATE_PATHS } else { $paths = @((Get-Location).Path) }
  foreach ($p in $paths) {
    try {
      $item = Get-Item -Force -LiteralPath $p
      # 1024 marks a link, junction or other reparse point.
      if (($item.Attributes -band 1024) -ne 0) { $worst = 'open'; $why = 'link'; break }
      $sddl = (Get-Acl -LiteralPath $p).Sddl
      if (-not ($sddl -match '^O:([^:]+?)(?:G:|D:|S:)')) { throw 'permissions_unreadable' }
      if ($mine -notcontains $Matches[1]) { $worst = 'open'; $why = 'owner'; continue }
      if ($env:SFC_PROTECT_NEW_STATE -eq '1') {
        $grant = '*' + $me + ':(OI)(CI)F'
        $icacls = Join-Path $system 'icacls.exe'
        & $icacls $p /reset /q | Out-Null
        & $icacls $p /inheritance:r /grant:r $grant /q | Out-Null
        $sddl = (Get-Acl -LiteralPath $p).Sddl
        if (-not ($sddl -match 'D:[A-Z]*P[A-Z]*\(')) {
          if ($worst -eq 'private') { $worst = 'unchecked'; $why = 'new_folder_not_made_private' }
        }
      }
      if ($sddl -match 'D:[A-Z]*NO_ACCESS_CONTROL') { $worst = 'open'; $why = 'access'; continue }
      if (-not ($sddl -match 'D:[A-Z]*(\(.*)$')) { throw 'permissions_unreadable' }
      foreach ($rule in ($Matches[1] -split '\(')) {
        if ($rule -eq '') { continue }
        if (-not ($rule -match '^(A|D|OA|OD|XA|XD|ZA);[^;]*;[^;]*;[^;]*;[^;]*;([^;)]+)')) {
          if ($worst -eq 'private') { $worst = 'unchecked'; $why = 'permissions_unreadable' }
          continue
        }
        $kind = $Matches[1]
        $who = $Matches[2]
        if ((@('D', 'OD', 'XD') -notcontains $kind) -and ($trusted -notcontains $who)) { $worst = 'open'; $why = 'access' }
      }
    } catch {
      if ($worst -eq 'private') { $worst = 'unchecked'; $why = 'check_could_not_run' }
    }
  }
} catch {
  # A folder already found open stays open. Nothing else that fails is called private.
  if ($worst -ne 'open') { $worst = 'unchecked'; $why = 'check_could_not_run' }
}
Write-Output ('SFC-PRIVACY ' + $worst + ' ' + $why)
