# Jalankan Notulen Live dalam mode publik dan buka lewat ngrok.
#
# Pemakaian (dari folder notulen-live):
#   .\scripts\start_public.ps1                                   # link ngrok acak
#   .\scripts\start_public.ps1 -Domain nama-kamu.ngrok-free.app  # domain tetap dari dashboard ngrok
#
# Sekali per laptop: daftar di ngrok.com, lalu  ngrok config add-authtoken <TOKEN>
# Tekan Ctrl+C di jendela ini untuk mematikan ngrok dan server.

param(
    [string]$Domain = "",
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

# Python dari .venv (conda atau venv)
$python = @("$root\.venv\python.exe", "$root\.venv\Scripts\python.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $python) { throw "Python .venv tidak ditemukan. Ikuti bagian Setup di README." }
if (-not (Get-Command ngrok -ErrorAction SilentlyContinue)) { throw "ngrok belum terpasang. Lihat README bagian 'Demo online lewat ngrok'." }

if (-not (Test-Path "$root\frontend\dist\index.html")) {
    Write-Host "Frontend belum di-build, build dulu..."
    Push-Location "$root\frontend"; npm run build; Pop-Location
}

$env:NOTULEN_PUBLIC = "1"
Write-Host "Menyalakan server di port $Port (memuat model bisa sampai 1 menit)..."
$server = Start-Process -FilePath $python -ArgumentList "-m", "uvicorn", "app.server:app", "--port", "$Port" `
    -WorkingDirectory $root -NoNewWindow -PassThru

try {
    # Tunggu server menjawab sebelum membuka tunnel.
    for ($i = 0; $i -lt 120; $i++) {
        try { Invoke-RestMethod "http://127.0.0.1:$Port/api/health" -TimeoutSec 2 | Out-Null; break }
        catch { if ($server.HasExited) { throw "Server berhenti. Cek pesan error di atas." }; Start-Sleep 1 }
    }
    Write-Host ""
    Write-Host "Server jalan. Membuka ngrok. Bagikan link 'Forwarding' https://... ke penguji." -ForegroundColor Green
    Write-Host "Lokal: http://localhost:$Port"
    Write-Host ""
    if ($Domain) { ngrok http $Port --url "https://$Domain" } else { ngrok http $Port }
}
finally {
    if (-not $server.HasExited) { Stop-Process -Id $server.Id -Force }
    Write-Host "Server dimatikan."
}
