param(
    [Parameter(Mandatory = $true)]
    [string] $RepositoryPath
)

$ErrorActionPreference = 'Stop'
$resolvedPath = (Resolve-Path -LiteralPath $RepositoryPath).Path

git -C $resolvedPath rev-parse --show-toplevel *> $null
if ($LASTEXITCODE -ne 0) {
    throw "Not a Git repository: $resolvedPath"
}

git -C $resolvedPath config --local user.name 'Raj-max-pixal'
if ($LASTEXITCODE -ne 0) { throw 'Could not set repository-local Git author name.' }

git -C $resolvedPath config --local user.email '256284238+Raj-max-pixal@users.noreply.github.com'
if ($LASTEXITCODE -ne 0) { throw 'Could not set repository-local Git author email.' }

Write-Output "Configured repository-local commit identity for Raj-max-pixal in $resolvedPath."
