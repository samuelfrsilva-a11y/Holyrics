# Desfaz uma atualização do AD Kasper usando a pasta de backup criada por Atualizar-AD-Kasper.ps1.
param(
    [string]$PastaBackup = '',    # a pasta <instalação>\Backup-AD-Kasper\<data-hora> (padrão: a pasta deste script)
    [string]$Instalacao = '',     # sobrescreve a pasta da instalação registrada no backup
    [switch]$Sim,
    [switch]$ComExe               # restaura também o Abrir-AD-Kasper.exe (por padrão ele fica: o novo cuida sozinho do cache do navegador)
)
$ErrorActionPreference = 'Stop'
# Se este script foi aberto a partir de outro PowerShell (7), o caminho de módulos dele atrapalha o do Windows.
if ($PSVersionTable.PSEdition -eq 'Desktop' -and $env:PSModulePath) {
    $env:PSModulePath = (($env:PSModulePath -split ';') | Where-Object { $_ -and $_ -notlike '*\PowerShell\7*' -and $_ -notlike '*Program Files\PowerShell*' }) -join ';'
}
$utf8 = New-Object System.Text.UTF8Encoding($false)
function Say($texto, $cor = 'White') { Write-Host $texto -ForegroundColor $cor }
function Hash($caminho) {
    # SHA-256 por .NET (não depende de módulos do PowerShell). O antivírus pode segurar um arquivo recém-copiado por
    # instantes: tenta de novo antes de desistir.
    for ($i = 0; $i -lt 8; $i++) {
        try {
            $sha = [System.Security.Cryptography.SHA256]::Create()
            $fs = [System.IO.File]::Open($caminho, 'Open', 'Read', 'ReadWrite')
            try { return ([BitConverter]::ToString($sha.ComputeHash($fs)) -replace '-', '').ToLower() }
            finally { $fs.Close(); $sha.Dispose() }
        } catch { Start-Sleep -Milliseconds 400 }
    }
    return ''
}

if (-not $PastaBackup) { $PastaBackup = Split-Path -Parent $MyInvocation.MyCommand.Path }
$jsonCaminho = Join-Path $PastaBackup 'backup.json'
if (-not (Test-Path -LiteralPath $jsonCaminho)) { Say ('Não achei backup.json em ' + $PastaBackup) 'Red'; exit 1 }
$info = [IO.File]::ReadAllText($jsonCaminho, $utf8) | ConvertFrom-Json
$pasta = $(if ($Instalacao) { $Instalacao } else { $info.instalacao })
if (-not (Test-Path -LiteralPath (Join-Path $pasta 'index.html'))) { Say ('A instalação não está em ' + $pasta) 'Red'; exit 1 }
$rodando = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -like 'Abrir-AD-Kasper*' })
if ($rodando.Count -gt 0) { Say 'O AD Kasper está aberto. Feche o iniciador e as janelas e rode de novo.' 'Red'; exit 1 }
Say ('== Reverter o AD Kasper para o estado de ' + $info.criadoEm + ' ==') 'Cyan'
if (-not $Sim) {
    $r = Read-Host 'Restaurar os arquivos do backup? (S/N)'
    if ($r -notmatch '^[sSyY]') { Say 'Cancelado.' 'Yellow'; exit 0 }
}
$falhas = 0
foreach ($item in $info.arquivos) {
    if ($item.caminho -eq 'Abrir-AD-Kasper.exe' -and -not $ComExe) { continue }
    $destino = Join-Path $pasta ($item.caminho -replace '/', '\')
    if ($item.existia) {
        if ((Test-Path -LiteralPath $destino) -and ((Hash $destino) -eq $item.sha256Antes)) { continue }   # já está como antes
        $copia = Join-Path (Join-Path $PastaBackup 'arquivos') ($item.caminho -replace '/', '\')
        try { Copy-Item -LiteralPath $copia -Destination $destino -Force } catch { Say ('Falha ao restaurar ' + $item.caminho + ': ' + $_.Exception.Message) 'Red'; $falhas++; continue }
        if ((Hash $destino) -ne $item.sha256Antes) { Say ('Falha ao restaurar ' + $item.caminho) 'Red'; $falhas++ }
    } elseif (Test-Path -LiteralPath $destino) {
        Remove-Item -LiteralPath $destino -Force      # arquivo que a atualização criou e a instalação não tinha
    }
}
if ($falhas -gt 0) { Say ('Concluído com ' + $falhas + ' falha(s). Os arquivos originais continuam na pasta do backup: ' + $PastaBackup) 'Red'; exit 1 }
Say 'Versão anterior restaurada e conferida.' 'Green'
if ($ComExe) {
    Say 'O iniciador antigo também foi restaurado. Ele não confere o cache do navegador: se o painel continuar na versão nova,' 'Yellow'
    Say 'feche todas as janelas do AD Kasper (com o Chrome ainda aberto) e abra de novo.' 'Yellow'
} else {
    Say 'O iniciador (Abrir-AD-Kasper.exe) foi mantido de propósito: ao abrir, ele percebe que o cache do navegador é de outra versão e carrega sozinho os arquivos restaurados.'
    Say 'Para restaurar também o iniciador antigo: Reverter-AD-Kasper.bat -ComExe'
}
Say 'Abra o Abrir-AD-Kasper.exe normalmente.'
exit 0
