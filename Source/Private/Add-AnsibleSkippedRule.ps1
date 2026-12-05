function Add-AnsibleSkippedRule {
    <#
    .SYNOPSIS
        Records rules the conversion sets aside, and why, when the caller is collecting them.
    .DESCRIPTION
        The one place a skip record is built, and its ValidateSet the one list of skip reasons
        (see CONTEXT.md). Nothing is recorded when -Skipped is not given. See #243.
    #>
    [CmdletBinding()]
    param (
        [AllowNull()]
        [System.Collections.Generic.List[object]] $Skipped,

        [AllowNull()]
        [string[]] $RuleId,

        [Parameter(Mandatory)]
        [ValidateSet('NoAdapter', 'WrongOsFamily', 'AdapterSkipped', 'Unparsed', 'Duplicate', 'Manual', 'Document')]
        [string] $Reason
    )

    if ($null -eq $Skipped) { return }
    foreach ($id in $RuleId) { $Skipped.Add([pscustomobject] @{ RuleId = $id; Reason = $Reason }) }
}
