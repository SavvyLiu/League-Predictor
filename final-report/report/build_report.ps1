param([string]$PythonExecutable = 'python')
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$build = Join-Path $repo 'tmp\pdfs\final-project'
$output = Join-Path $repo 'output\pdf'
New-Item -ItemType Directory -Path $build,$output -Force | Out-Null
foreach ($program in 'pdflatex','bibtex') {
    $command = Get-Command $program -ErrorAction SilentlyContinue
    $executable = if ($command) { $command.Source } else {
        Join-Path $env:LOCALAPPDATA "Programs\MiKTeX\miktex\bin\x64\$program.exe"
    }
    if (-not (Test-Path -LiteralPath $executable)) { throw "$program is required." }
    if ($program -eq 'pdflatex') { $latex = $executable } else { $bib = $executable }
}
Push-Location $PSScriptRoot
try {
    & $PythonExecutable (Join-Path $PSScriptRoot 'generate_tables.py')
    if ($LASTEXITCODE -ne 0) { throw 'Could not generate report tables.' }
    & $latex --enable-installer -interaction=nonstopmode -halt-on-error "-output-directory=$build" main.tex
    if ($LASTEXITCODE -ne 0) { throw 'First LaTeX pass failed.' }
    & $bib (Join-Path $build 'main')
    if ($LASTEXITCODE -ne 0) { throw 'Bibliography build failed.' }
    foreach ($pass in 1,2) {
        & $latex --enable-installer -interaction=nonstopmode -halt-on-error "-output-directory=$build" main.tex
        if ($LASTEXITCODE -ne 0) { throw 'LaTeX reference-resolution pass failed.' }
    }
    $destination = Join-Path $output 'Group27_FinalReport.pdf'
    Copy-Item -LiteralPath (Join-Path $build 'main.pdf') -Destination $destination -Force
    Write-Output $destination
} finally {
    Pop-Location
}
