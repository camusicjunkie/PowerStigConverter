function ConvertTo-AnsibleTask {
    <#
    .SYNOPSIS
        Turns rules of one rule type into task items, using that type's adapter for the part that
        differs.
    .DESCRIPTION
        Owns everything every rule type does the same way: the duplicate skip, resolving the
        organization value, naming, the conditional toggle, the condition a rule's check text puts
        on where it applies (docs/adr/0026), grouping sub-rules, attaching the assert and the
        shape handed on to the exporters.

        Build-Ansible<Type>Task supplies only what differs - the ansible module and the fields
        mapped into it. Nothing here branches on rule type; if it ever needs to, the adapter
        contract is the thing that is wrong.

        An adapter may put a when in a standalone task's Body; the toggle is ANDed in front of it
        as a when list. An adapter returning First puts its rule ahead of the rest of its severity
        file (#232).
    #>
    [CmdletBinding()]
    param (
        [Parameter(Mandatory, ValueFromPipeline)]
        [object] $InputObject,

        [Parameter(Mandatory)]
        [string] $RuleType,

        # The STIG profile (Get-PowerStigProfile), handed to every adapter.
        [Parameter(Mandatory)]
        $StigProfile,

        [hashtable] $OrganizationalSetting = @{},

        # Collects a record (RuleId, Reason) for each rule set aside here. See #243.
        [System.Collections.Generic.List[object]] $Skipped
    )

    begin {
        $adapter = 'Build-Ansible{0}Task' -f $RuleType
        $converted = [System.Collections.ArrayList]::new()
    }
    process {
        foreach ($rule in $InputObject) {
            # A duplicate is covered by the rule it points at.
            if (-not [string]::IsNullOrEmpty($rule.DuplicateOf)) { Add-AnsibleSkippedRule $Skipped $rule.Id 'Duplicate'; continue }

            # An unparsed rule carries no fields to build a task from. See CONTEXT.md.
            if ($rule.DscResource -eq 'None') {
                Write-Warning ('{0}: PowerStig could not parse this {1} rule - skipping.' -f $rule.Id, $RuleType)
                Add-AnsibleSkippedRule $Skipped $rule.Id 'Unparsed'
                continue
            }

            # Guarded on the data, not on the type name - a rule type OrganizationData.psd1 says
            # nothing about has no organization value to resolve.
            $resolution = if ($script:organizationData.ContainsKey($RuleType)) {
                Resolve-AnsibleOrganizationValue -Rule $rule -RuleType $RuleType -StigProfile $StigProfile `
                    -OrganizationalSetting $OrganizationalSetting
            }

            $built = & $adapter -Rule $rule -StigProfile $StigProfile -Resolution $resolution
            if ($null -eq $built) { Add-AnsibleSkippedRule $Skipped $rule.Id 'SkippedByGenerator'; continue }

            # What this rule declares in defaults/ and leaves unanswered - carried on its output, so
            # only a rule that produced a task can declare or refuse. See docs/adr/0016.
            $declaration = @($resolution.Variable.Declaration | Where-Object { $_ })
            $incomplete = @($resolution.Incomplete | Where-Object { $_ })

            $baseId = Get-PowerStigBaseRuleId -Id $rule.Id
            $severity = $rule.Severity.ToUpper()

            # An adapter names a task outright only where the generated role already did - the
            # members of a block a rule builds for itself. Everything else is prefixed.
            $tasks = @(foreach ($item in @($built.Task)) {
                $task = [ordered] @{
                    'name' = if ($item.Name) { $item.Name } else { '{0} | {1} | {2}' -f $rule.Id, $severity, $item.Detail }
                }
                foreach ($key in $item.Body.Keys) { $task[$key] = $item.Body[$key] }
                $task
            })

            # A generator names the role variables its tasks reference - the sites or app pools
            # the implementing site fills in. Carried through without branching on rule type, the
            # way the handler is: this is the single source for the reference, the defaults/
            # declaration and the assert guarding it. See #57.
            $roleVariables = @($built.RoleVariable | Where-Object { $_ })

            # A rule type that cannot be expressed as one task per rule returns a handler as
            # well - the single write several rules notify. It is named outright because notify
            # addresses it by name, and takes neither toggle nor assert: those guard the rule's
            # own task, which is the thing that notifies.
            $handlers = @(foreach ($item in @($built.Handler)) {
                if ($null -eq $item) { continue }

                $handler = [ordered] @{ 'name' = $item.Name }
                foreach ($key in $item.Body.Keys) { $handler[$key] = $item.Body[$key] }
                $handler
            })

            foreach ($task in $tasks) { Write-Verbose "  Task: $($task.name)" }

            # Sub-rules share a block so an operator switches the requirement off rather than one
            # of its halves; a rule that becomes several tasks needs one for the same reason.
            $group = $built.Group -or (Test-PowerStigSubRuleId -Id $rule.Id) -or $tasks.Count -gt 1

            # A rule of its own is toggled on its task, before the assert wraps it and takes the
            # toggle along. One assert per rule, on its first task - the one that consumes the value.
            # A condition the adapter set is kept, ANDed after the toggle as a when list. A grouped
            # rule carries its toggle on the block instead.
            if (-not $group) {
                $tasks[0]['when'] = Get-AnsibleRequirementCondition -TaskId $rule.Id -Rule $rule -StigProfile $StigProfile -Existing $tasks[0]['when']
            }
            if ($resolution) { $tasks[0] = Add-AnsibleOrganizationValueAssert -Task $tasks[0] -Resolution $resolution }

            $null = $converted.Add([pscustomobject] @{
                Rule = $rule
                BaseId = $baseId
                Severity = $severity
                GroupDetail = $built.GroupDetail
                Task = $tasks
                Group = $group
                First = [bool] $built.First
                # What the rule hands on beside its task, combined across a block.
                Carried = @{ RuleId = @($rule.Id); Handler = $handlers; RoleVariable = $roleVariables; Declaration = $declaration; Incomplete = $incomplete }
            })
        }
    }
    end {
        Merge-AnsibleRequirement -Converted $converted -StigProfile $StigProfile
    }
}

<#
.SYNOPSIS
    Records a rule dispatch set aside, and why, when the caller is collecting them.
#>
function Add-AnsibleSkippedRule {
    param ([System.Collections.Generic.List[object]] $Skipped, [string[]] $RuleId, [string] $Reason)

    if ($null -eq $Skipped) { return }
    foreach ($id in $RuleId) { $Skipped.Add([pscustomobject] @{ RuleId = $id; Reason = $Reason }) }
}

<#
.SYNOPSIS
    One output per requirement: a rule's own task, or one block for every sub-rule sharing a base
    id, in the order the requirements first appear.
.DESCRIPTION
    A block is named, filled, toggled and handed what every member carries in one place, so no
    member's handlers, role variables, declarations or unanswered values are lost. A rule of its
    own is the one-member case and passes through. See #125 and ADR 0015.
#>
function Merge-AnsibleRequirement {
    param ([System.Collections.ArrayList] $Converted, $StigProfile)

    $requirements = [System.Collections.Generic.List[object]]::new()
    $blocks = @{}
    foreach ($record in $Converted) {
        if (-not $record.Group) { $requirements.Add(@($record)); continue }

        if (-not $blocks.ContainsKey($record.BaseId)) {
            $blocks[$record.BaseId] = [System.Collections.Generic.List[object]]::new()
            $requirements.Add($blocks[$record.BaseId])
        }
        $blocks[$record.BaseId].Add($record)
    }

    foreach ($members in $requirements) {
        $first = $members[0]
        $output = @{ Rule = $first.Rule; First = [bool] ($members | Where-Object First) }
        # Flattened by hand: member enumeration over one member hands back its empty array whole.
        foreach ($key in $first.Carried.Keys) {
            $output[$key] = @(foreach ($member in $members) { foreach ($value in $member.Carried[$key]) { $value } })
        }

        if (-not $first.Group) {
            $output.Task = $first.Task[0]
            $output
            continue
        }

        $candidate = [System.Collections.Generic.List[object]]::new()
        foreach ($member in $members) { $candidate.Add(@($member.GroupDetail)) }

        # Sub-rules share their base rule's check text, so the first speaks for the block.
        $output.Task = [ordered] @{
            'name' = '{0} | {1} | {2}' -f $first.BaseId, $first.Severity, (Get-AnsibleBlockDetail -Candidate $candidate)
            'block' = @(foreach ($member in $members) { $member.Task })
            'when' = Get-AnsibleRequirementCondition -TaskId $first.BaseId -Rule $first.Rule -StigProfile $StigProfile
        }
        Write-Verbose "  TaskGroup: $($output.Task.name)"
        $output
    }
}

<#
.SYNOPSIS
    A requirement's when: its toggle, then where its check text says it applies (ADR 0026), then
    any condition the adapter set, a scalar when only the toggle remains. One that would run only
    on and off a domain at once fails the conversion, since it could never run. See ADR 0029.
#>
function Get-AnsibleRequirementCondition {
    param ([string] $TaskId, $Rule, $StigProfile, $Existing)

    $when = @(Get-AnsibleToggleCondition -TaskId $TaskId -StigProfile $StigProfile) + @(Get-AnsibleApplicabilityCondition -Rule $Rule)
    # ADR 0025's split may already have conditioned the task on the same fact.
    $when += @($Existing) | Where-Object { $null -ne $_ -and $when -notcontains $_ }

    if ($when -contains $script:domainMemberCondition -and $when -contains "not $script:domainMemberCondition") {
        throw ("{0} {1}: the rule would run only on a domain member and only off one, so it would never run. Correct the rule in RuleCorrection.psd1 (docs/adr/0020)." -f
            $StigProfile.StigName, $Rule.Id)
    }

    if ($when.Count -eq 1) { $when[0] } else { $when }
}

<#
.SYNOPSIS
    The block detail for one group: the strongest candidate its members agree on, else the union
    of their strongest.
.DESCRIPTION
    One candidate list per member of the group, each ordered strongest first. A candidate counts
    as agreed only when every member offers one at that rank and all of them are equal - a member
    offering fewer candidates than another cannot agree at a rank it does not reach.

    Falling through to the union is what a group whose members agree on nothing gets, and what a
    rule type offering one candidate always gets: the distinct strongest candidates, in the order
    the members appear. See ADR 0015.
#>
function Get-AnsibleBlockDetail {
    param ([System.Collections.Generic.List[object]] $Candidate)

    $rank = ($Candidate | ForEach-Object { $_.Count } | Measure-Object -Maximum).Maximum
    for ($i = 0; $i -lt $rank; $i++) {
        $atRank = @($Candidate | ForEach-Object { $_[$i] })
        if (@($atRank | Where-Object { [string]::IsNullOrEmpty($_) }).Count -gt 0) { continue }
        if (@($atRank | Sort-Object -Unique).Count -eq 1) { return $atRank[0] }
    }

    $union = [System.Collections.Generic.List[string]]::new()
    foreach ($list in $Candidate) {
        if ([string]::IsNullOrEmpty($list[0]) -or $union.Contains($list[0])) { continue }
        $union.Add($list[0])
    }

    $union -join ', '
}
