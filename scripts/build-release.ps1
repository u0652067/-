# Build the immutable release image of a commit on origin/main: aqt-backend:main-<12 hex of the commit>.
# Built from `git archive` of that commit, so the checked-out branch and local edits cannot get in.
# A tag is never rebuilt with other content. Prints the tag and image id; put the tag in .env as AQT_IMAGE.
param([string]$Commit = 'origin/main')
. "$PSScriptRoot\_common.ps1"
Assert-Docker
if ((Test-Native git fetch -q origin) -ne 0) { throw "git fetch origin failed: origin/main may be stale, refusing to build a release image from it." }
$full = (& git rev-parse "$Commit^{commit}").Trim()
if ($LASTEXITCODE -ne 0) { throw "Unknown commit $Commit" }
if ((Test-Native git merge-base --is-ancestor $full origin/main) -ne 0) { throw "$full is not on origin/main: only main commits become release images." }
$short = $full.Substring(0, 12)
$tag = "aqt-backend:main-$short"
if ((Test-Native docker image inspect $tag) -eq 0) {
    $rev = Get-ImageRevision $tag
    if ($rev -ne $full) { throw "$tag exists with revision $rev" }
    Write-Host "$tag already exists (same commit); not rebuilding."
} else {
    # the label is set here as well, so commits older than the Dockerfile ARG (rollback images) carry it too.
    # cmd.exe because PowerShell 5.1 pipelines corrupt binary data.
    & cmd /c "git archive --format=tar ${full}:backend | docker build -t $tag --build-arg AQT_BUILD_COMMIT=$full --label org.opencontainers.image.revision=$full -"
    if ($LASTEXITCODE -ne 0) { throw "docker build failed" }
}
$id = & docker image inspect $tag --format '{{.Id}}'
New-DataDirs
$manifest = [ordered]@{ tag = $tag; commit = $full; image_id = $id; built_at = (Get-Date).ToString('o') }
$dir = Join-Path $Root 'data\reports\releases'
New-Item -ItemType Directory -Force $dir | Out-Null
$manifest | ConvertTo-Json | Set-Content -Encoding utf8 (Join-Path $dir "main-$short.json")
Write-Host "Release image: $tag"
Write-Host "Commit:        $full"
Write-Host "Image id:      $id"
Write-Host "Set AQT_IMAGE=$tag in .env to use it."
