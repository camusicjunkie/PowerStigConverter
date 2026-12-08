<#
.SYNOPSIS
    Lists the resources and adapters a PowerShell/DSC release ships, from their manifests (#258).

.EXAMPLE
    ./0258-dscv3-resources.ps1 -Ref v3.3.0
    ./0258-dscv3-resources.ps1 -Ref v3.4.0-preview.4
#>
param(
    # A tag, branch or commit of github.com/PowerShell/DSC.
    [string] $Ref = 'main'
)

$tree = gh api "repos/PowerShell/DSC/git/trees/$($Ref)?recursive=1" -q '.tree[].path'
$manifests = $tree | Where-Object {
    $_ -match '^(adapters|resources)/.+\.dsc\.(resource|manifests)\.json$' -and $_ -notmatch '/tests?/'
}
foreach ($path in $manifests) {
    $json = gh api "repos/PowerShell/DSC/contents/$($path)?ref=$Ref" -H 'Accept: application/vnd.github.raw' |
        ConvertFrom-Json
    # A .manifests.json file holds several resources; a .resource.json file is one.
    foreach ($manifest in @(if ($json.resources) { $json.resources } else { $json })) {
        if (-not $manifest.type) { continue }
        [pscustomobject]@{
            Type       = $manifest.type
            Kind       = if ($manifest.kind) { $manifest.kind } else { 'resource' }
            # Without 'test', DSC runs get and compares it with the desired state.
            Operations = (@('get', 'set', 'test', 'delete', 'export', 'whatIf') | Where-Object { $manifest.$_ }) -join ','
            Platforms  = ($manifest.tags | Where-Object { $_ -match '^(windows|linux|macos)$' }) -join ','
            Manifest   = $path
        }
    }
}
