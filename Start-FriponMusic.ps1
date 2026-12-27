[CmdletBinding()]
param(
    [switch]$Install,
    [switch]$Remote,
    [ValidateSet('cuda','cpu')][string]$Device = 'cuda'
)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

function Check-Exit($Step) {
    if ($LASTEXITCODE -ne 0) { throw "$Step a echoue (code $LASTEXITCODE)." }
}
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue) -or
    -not (Get-Command ffprobe -ErrorAction SilentlyContinue)) {
    throw 'FFmpeg et FFprobe sont requis. Installe via winget install Gyan.FFmpeg, puis ouvre un nouveau terminal.'
}
$Python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if ($Install) {
    if (-not (Test-Path $Python)) {
        & py -3.12 -m venv .venv
        Check-Exit 'Creation du venv Python 3.12'
    }
    & $Python -m pip install --upgrade pip
    Check-Exit 'Mise a jour pip'
    $Index = if ($Device -eq 'cuda') { 'cu126' } else { 'cpu' }
    & $Python -m pip install torch==2.8.0 torchaudio==2.8.0 --index-url "https://download.pytorch.org/whl/$Index"
    Check-Exit 'Installation PyTorch'
    & $Python -m pip install -r requirements-web.txt -r requirements-engine.txt
    Check-Exit 'Installation des dependances'
}
if (-not (Test-Path $Python)) {
    throw 'Premier lancement : .\Start-FriponMusic.ps1 -Install'
}
if ($Device -eq 'cuda') {
    & $Python -c 'import torch; assert torch.cuda.is_available(), "CUDA indisponible"; print(torch.cuda.get_device_name(0))'
    Check-Exit 'Verification RTX CUDA'
}
$env:STEMLAB_DEVICE = $Device
$env:STEMLAB_PORT = '8765'
# Clear remote variables for explicit local-only runs.
Remove-Item Env:STEMLAB_TAILSCALE_ORIGIN,Env:STEMLAB_TAILSCALE_LOGIN -ErrorAction SilentlyContinue
if ($Remote) {
    $ts = Get-Command tailscale.exe -ErrorAction SilentlyContinue
    $Tailscale = if ($ts) { $ts.Source } else { Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe' }
    if (-not (Test-Path $Tailscale)) { throw 'Installe Tailscale sur le PC, connecte ton compte et relance.' }
    $json = & $Tailscale status --json
    Check-Exit 'Lecture du statut Tailscale'
    $status = ($json -join "`n") | ConvertFrom-Json
    if ($status.BackendState -ne 'Running' -or -not $status.Self.DNSName) {
        throw 'Tailscale doit etre connecte avec MagicDNS actif.'
    }
    $DnsName = $status.Self.DNSName.TrimEnd('.')
    $profile = $status.User.PSObject.Properties[[string]$status.Self.UserID]
    if (-not $profile -or -not $profile.Value.LoginName) {
        throw 'Compte Tailscale personnel introuvable. Utilise un appareil non tague.'
    }
    $env:STEMLAB_TAILSCALE_ORIGIN = "https://${DnsName}:8443"
    $env:STEMLAB_TAILSCALE_LOGIN = $profile.Value.LoginName
    Write-Host "URL privee : $env:STEMLAB_TAILSCALE_ORIGIN" -ForegroundColor Green
    Write-Host 'Dans un DEUXIEME PowerShell administrateur, si le port 8443 est libre :'
    Write-Host '  tailscale serve --https=8443 http://127.0.0.1:8765'
    Write-Host "N'utilise pas Tailscale Funnel. Garde les deux terminaux ouverts."
} else {
    Write-Host 'URL locale : http://127.0.0.1:8765' -ForegroundColor Green
}
$Origin = if ($Remote) { $env:STEMLAB_TAILSCALE_ORIGIN } else { 'http://127.0.0.1:8765' }
Write-Host "OAuth callback a enregistrer : $Origin/auth/callback" -ForegroundColor Cyan
# The OAuth app is private to the owner's deployment. Never commit or write its secret.
$PromptId = -not $env:STEMLAB_GITHUB_CLIENT_ID
$PromptSecret = -not $env:STEMLAB_GITHUB_CLIENT_SECRET
try {
    if ($PromptId) { $env:STEMLAB_GITHUB_CLIENT_ID = Read-Host 'GitHub OAuth Client ID' }
    if ($PromptSecret) {
        $Secret = Read-Host 'GitHub OAuth Client Secret' -AsSecureString
        $Pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secret)
        try { $env:STEMLAB_GITHUB_CLIENT_SECRET = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Pointer) }
        finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Pointer); $Secret.Dispose() }
    }
    if (-not $env:STEMLAB_GITHUB_CLIENT_ID -or -not $env:STEMLAB_GITHUB_CLIENT_SECRET) {
        throw 'Identifiants OAuth requis. Consulte README.md pour creer l application OAuth privee.'
    }
    & $Python run.py
    Check-Exit 'Serveur Fripon Music'
} finally {
    if ($PromptId) { Remove-Item Env:STEMLAB_GITHUB_CLIENT_ID -ErrorAction SilentlyContinue }
    if ($PromptSecret) { Remove-Item Env:STEMLAB_GITHUB_CLIENT_SECRET -ErrorAction SilentlyContinue }
}
