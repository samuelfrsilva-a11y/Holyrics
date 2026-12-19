# Atualiza uma instalação existente do AD Kasper (edição Igreja, porta 17358) sem mexer nos dados do navegador.
# Faz backup dos arquivos que vai trocar, confere cada arquivo por SHA-256 e desfaz tudo sozinho se algo falhar.
param(
    [string]$Pasta = '',          # pasta da instalação (a que tem Abrir-AD-Kasper.exe e index.html)
    [string]$PastaBackup = '',    # onde guardar o backup (padrão: <instalação>\Backup-AD-Kasper)
    [switch]$SemExe,              # não troca o Abrir-AD-Kasper.exe
    [switch]$Sim,                 # não pergunta nada (usa a pasta encontrada)
    [switch]$Forcar               # ignora a checagem de edição (não recomendado)
)
$ErrorActionPreference = 'Stop'
# Se este script foi aberto a partir de outro PowerShell (7), o caminho de módulos dele atrapalha o do Windows.
if ($PSVersionTable.PSEdition -eq 'Desktop' -and $env:PSModulePath) {
    $env:PSModulePath = (($env:PSModulePath -split ';') | Where-Object { $_ -and $_ -notlike '*\PowerShell\7*' -and $_ -notlike '*Program Files\PowerShell*' }) -join ';'
}
$aqui = Split-Path -Parent $MyInvocation.MyCommand.Path
$pacote = Join-Path $aqui 'pacote'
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
function Fail($texto) { Say ('ERRO: ' + $texto) 'Red'; exit 1 }

Say '== Atualização do AD Kasper ==' 'Cyan'
$manifestoCaminho = Join-Path $pacote 'MANIFEST.json'
if (-not (Test-Path -LiteralPath $manifestoCaminho)) { Fail 'Pacote incompleto: falta pacote\MANIFEST.json.' }
$manifesto = [IO.File]::ReadAllText($manifestoCaminho, $utf8) | ConvertFrom-Json

# 1. O pacote chegou inteiro?
foreach ($item in $manifesto.arquivos) {
    $origem = Join-Path $pacote ($item.caminho -replace '/', '\')
    if (-not (Test-Path -LiteralPath $origem)) { Fail ('Pacote incompleto: falta ' + $item.caminho) }
    $h = Hash $origem
    if ($h -eq '') { Fail ('Não consegui ler o arquivo do pacote (algum programa o está usando): ' + $item.caminho + '. Tente de novo em instantes.') }
    if ($h -ne $item.sha256) { Fail ('Arquivo do pacote corrompido: ' + $item.caminho + '. Baixe o pacote de novo.') }
}
Say ('Pacote conferido: ' + @($manifesto.arquivos).Count + ' arquivos, versão ' + $manifesto.versao + ' (' + $manifesto.commit + ').') 'Green'

# 2. Onde está a instalação?
function PareceInstalacao($p) {
    return ($p -and (Test-Path -LiteralPath (Join-Path $p 'index.html')) -and (Test-Path -LiteralPath (Join-Path $p 'Abrir-AD-Kasper.exe')) -and (Test-Path -LiteralPath (Join-Path $p 'js')))
}
if (-not $Pasta) {
    $achadas = @()
    $raizes = @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:USERPROFILE 'Downloads'), (Join-Path $env:USERPROFILE 'Documents'), 'C:\', 'D:\')
    foreach ($raiz in $raizes) {
        if (-not (Test-Path -LiteralPath $raiz)) { continue }
        Get-ChildItem -LiteralPath $raiz -Directory -Depth 2 -ErrorAction SilentlyContinue | ForEach-Object {
            if ((PareceInstalacao $_.FullName) -and ($_.FullName -notlike '*\Backup-AD-Kasper*') -and ($_.FullName -notlike '*AD-Kasper-Atualizacao*')) { $achadas += $_.FullName }
        }
        if (PareceInstalacao $raiz) { $achadas += $raiz }
    }
    $achadas = @($achadas | Select-Object -Unique)
    if ($achadas.Count -eq 1) { $Pasta = $achadas[0]; Say ('Instalação encontrada: ' + $Pasta) 'Green' }
    elseif ($achadas.Count -gt 1 -and -not $Sim) {
        Say 'Foram encontradas várias instalações:' 'Yellow'
        for ($i = 0; $i -lt $achadas.Count; $i++) { Say ('  [' + ($i + 1) + '] ' + $achadas[$i]) }
        $n = Read-Host 'Digite o número da instalação a atualizar'
        if ($n -match '^\d+$' -and [int]$n -ge 1 -and [int]$n -le $achadas.Count) { $Pasta = $achadas[[int]$n - 1] }
    }
    if (-not $Pasta -and -not $Sim) { $Pasta = Read-Host 'Cole o caminho da pasta onde está o Abrir-AD-Kasper.exe' }
}
$Pasta = $Pasta.Trim('"').TrimEnd('\')
if (-not (PareceInstalacao $Pasta)) { Fail ('Esta pasta não parece uma instalação do AD Kasper (precisa de Abrir-AD-Kasper.exe, index.html e a pasta js): ' + $Pasta) }

# 3. É a edição Igreja? (a edição de distribuição não tem a identidade da igreja e usa a porta 17359)
$indexAtual = [IO.File]::ReadAllText((Join-Path $Pasta 'index.html'), $utf8)
if (-not $Forcar -and $indexAtual -notmatch 'Assembleia de Deus') { Fail 'Esta instalação não é a edição Igreja. Nada foi alterado.' }
$exeAtual = Join-Path $Pasta 'Abrir-AD-Kasper.exe'
$bytesExe = [IO.File]::ReadAllBytes($exeAtual)
$textoExe = [Text.Encoding]::ASCII.GetString($bytesExe)
if (-not $Forcar -and $textoExe.Contains('17359')) { Fail 'O executável desta pasta usa a porta 17359 (edição Distribuição). Nada foi alterado.' }

# 4. O AD Kasper está aberto?
$rodando = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -like 'Abrir-AD-Kasper*' })
if ($rodando.Count -gt 0) { Fail 'O AD Kasper está aberto. Feche a janela preta do iniciador (Abrir-AD-Kasper) e as janelas do painel e da projeção, e rode de novo.' }

# 5. O que vai mudar?
$alvos = @()
foreach ($item in $manifesto.arquivos) {
    if ($item.caminho -eq 'Abrir-AD-Kasper.exe' -and $SemExe) { continue }
    $destino = Join-Path $Pasta ($item.caminho -replace '/', '\')
    $existe = Test-Path -LiteralPath $destino
    if ($item.preservar -and $existe) { continue }          # config.js e o acervo da Harpa da igreja não são sobrescritos
    if ($existe -and ((Hash $destino) -eq $item.sha256)) { continue }
    $alvos += [pscustomobject]@{ caminho = $item.caminho; sha256 = $item.sha256; existia = $existe; destino = $destino; origem = (Join-Path $pacote ($item.caminho -replace '/', '\')) }
}
if ($alvos.Count -eq 0) { Say 'Esta instalação já está na versão do pacote. Nada a fazer.' 'Green'; exit 0 }
Say ('Arquivos a atualizar: ' + $alvos.Count) 'Yellow'
foreach ($a in $alvos) { Say ('  ' + $(if ($a.existia) { 'trocar ' } else { 'novo   ' }) + $a.caminho) }
if (-not $Sim) {
    $r = Read-Host 'Continuar? (S/N)'
    if ($r -notmatch '^[sSyY]') { Say 'Cancelado. Nada foi alterado.' 'Yellow'; exit 0 }
}

# 6. Backup
$carimbo = Get-Date -Format 'yyyyMMdd-HHmmss'
if (-not $PastaBackup) { $PastaBackup = Join-Path $Pasta 'Backup-AD-Kasper' }
$backup = Join-Path $PastaBackup $carimbo
New-Item -ItemType Directory -Path (Join-Path $backup 'arquivos') -Force | Out-Null
$registro = @()
foreach ($a in $alvos) {
    if ($a.existia) {
        $copia = Join-Path (Join-Path $backup 'arquivos') ($a.caminho -replace '/', '\')
        New-Item -ItemType Directory -Path (Split-Path -Parent $copia) -Force | Out-Null
        Copy-Item -LiteralPath $a.destino -Destination $copia -Force
        if ((Hash $copia) -ne (Hash $a.destino)) { Fail ('Falha ao copiar o backup de ' + $a.caminho + '. Nada foi alterado.') }
    }
    $registro += [pscustomobject]@{ caminho = $a.caminho; existia = $a.existia; sha256Antes = $(if ($a.existia) { Hash $a.destino } else { '' }) }
}
$info = [pscustomobject]@{ instalacao = $Pasta; criadoEm = $carimbo; versaoPacote = $manifesto.versao; commit = $manifesto.commit; arquivos = $registro }
[IO.File]::WriteAllText((Join-Path $backup 'backup.json'), ($info | ConvertTo-Json -Depth 5), $utf8)
Copy-Item -LiteralPath (Join-Path $aqui 'Reverter-AD-Kasper.ps1') -Destination $backup -Force
Copy-Item -LiteralPath (Join-Path $aqui 'Reverter-AD-Kasper.bat') -Destination $backup -Force
Say ('Backup criado em: ' + $backup) 'Green'

# 7. Aplicar, conferindo cada arquivo; qualquer falha desfaz tudo
function Desfazer() {
    Say 'Desfazendo a atualização...' 'Yellow'
    & (Join-Path $backup 'Reverter-AD-Kasper.ps1') -PastaBackup $backup -Sim -ComExe   # volta ao estado exato de antes, inclusive o iniciador
}
try {
    foreach ($a in $alvos) {
        New-Item -ItemType Directory -Path (Split-Path -Parent $a.destino) -Force | Out-Null
        Copy-Item -LiteralPath $a.origem -Destination $a.destino -Force
        if ((Hash $a.destino) -ne $a.sha256) { throw ('Conferência falhou em ' + $a.caminho) }
    }
} catch {
    Say ('ERRO: ' + $_.Exception.Message) 'Red'
    Desfazer
    exit 1
}
# Confere o resultado final inteiro, inclusive o que não foi trocado
foreach ($item in $manifesto.arquivos) {
    if ($item.preservar -or ($item.caminho -eq 'Abrir-AD-Kasper.exe' -and $SemExe)) { continue }
    $destino = Join-Path $Pasta ($item.caminho -replace '/', '\')
    if (-not (Test-Path -LiteralPath $destino) -or (Hash $destino) -ne $item.sha256) {
        Say ('ERRO: conferência final falhou em ' + $item.caminho) 'Red'
        Desfazer
        exit 1
    }
}
Say ''
Say 'Atualização concluída e conferida.' 'Green'
Say 'Seus dados (favoritos, roteiros, louvores, traduções e aprendizado) ficam no navegador e não foram tocados.'
if ($SemExe -and -not $textoExe.Contains('/atualizar')) {
    Say 'Atenção: o iniciador desta instalação é antigo e não confere o cache do navegador. A versão nova só passa a valer depois de FECHAR todas as janelas do AD Kasper (com o Chrome ainda aberto) e abrir de novo.' 'Yellow'
} else {
    Say 'Agora é só abrir o Abrir-AD-Kasper.exe: o iniciador novo confere o cache do navegador e carrega sozinho a versão nova, mesmo que o Chrome tenha sido fechado por inteiro.'
}
Say ('Para voltar à versão anterior: ' + (Join-Path $backup 'Reverter-AD-Kasper.bat'))
exit 0
