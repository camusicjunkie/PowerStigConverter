function ConvertTo-AnsibleYaml {
    <#
    .SYNOPSIS
        A task, handler or assert as yaml that ansible-lint's production profile accepts.
    .DESCRIPTION
        Sequences are indented under their key, and every task, however deeply it sits in a block,
        runs name first and block, rescue and always last (key-order[task]). See #249.
    #>
    [CmdletBinding()]
    [OutputType([string])]
    param (
        [Parameter(Mandatory)]
        [object] $Task
    )

    ConvertTo-Yaml (Format-AnsibleTaskKeyOrder -Task $Task) -KeepArray -Options WithIndentedSequences
}

function Format-AnsibleTaskKeyOrder {
    param ($Task)

    $nested = 'block', 'rescue', 'always'

    $ordered = [ordered] @{}
    if ($Task.Contains('name')) { $ordered['name'] = $Task['name'] }
    foreach ($key in $Task.Keys) {
        if ($key -ne 'name' -and $key -notin $nested) { $ordered[$key] = $Task[$key] }
    }
    foreach ($key in $nested) {
        if ($Task.Contains($key)) {
            $ordered[$key] = @(foreach ($member in $Task[$key]) { Format-AnsibleTaskKeyOrder -Task $member })
        }
    }

    $ordered
}
