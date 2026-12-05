function New-AnsiblePlaybook {
    [Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseShouldProcessForStateChangingFunctions', '', Justification = '-WhatIf support for the files it writes is not implemented yet')]
    [CmdletBinding()]
    param (
        [Parameter(Mandatory)]
        [string] $StigName,

        [Parameter()]
        [string] $Path,

        [Parameter()]
        [string] $OutputPath,

        [Parameter()]
        [string] $RoleName,

        # Generate the role even though the org settings file leaves values for the organization
        # to decide still unanswered. Those values are emitted blank; see docs/adr/0001.
        [Parameter()]
        [switch] $AllowIncompleteOrganizationValue,

        # Return a summary of the conversion in place of the role: what was converted, what was
        # skipped and why, and what is left unanswered. See #243.
        [Parameter()]
        [switch] $PassThru
    )

    # The STIG's rules, already corrected and grouped by type, and its org settings, read once
    # and handed to the check, the generators and the exporter alike. See docs/adr/0002 and 0020.
    $stig = Import-PowerStigData -StigName $StigName -Path $Path
    $stigProfile = $stig.Profile

    if ([string]::IsNullOrWhiteSpace($RoleName)) { $RoleName = $stigProfile.RoleName }

    # Convert first and feed the gate and every exporter from the same tasks, so only a rule that
    # produced a task can refuse or declare anything. Converting writes nothing. See docs/adr/0016.
    $skipped = [System.Collections.Generic.List[object]]::new()
    $tasks = @($stig.Rules | ConvertTo-AnsiblePlaybook -StigProfile $stigProfile -OrganizationalSetting $stig.OrganizationalSetting -Skipped $skipped)

    # A value DISA leaves to the adopting organization is an outstanding decision, not a data
    # error. Refuse to write a role that would silently set an empty value, and do it before
    # New-AnsibleRoleScaffold puts anything on disk, so a refused conversion leaves no trace.
    $incomplete = @($tasks.Incomplete | Where-Object { $_ })

    if ($incomplete.Count -gt 0) {
        $message = Format-AnsibleIncompleteOrganizationValue -Variable $incomplete -StigName $StigName

        if (-not $AllowIncompleteOrganizationValue) {
            $exception = [System.InvalidOperationException]::new($message)
            $PSCmdlet.ThrowTerminatingError([System.Management.Automation.ErrorRecord]::new(
                $exception,
                'IncompleteOrganizationValue',
                [System.Management.Automation.ErrorCategory]::InvalidData,
                $incomplete
            ))
        }

        Write-Warning $message
    }

    $resolvedOutputPath = Resolve-AnsibleOutputPath -Path $OutputPath
    $role = New-AnsibleRoleScaffold -Path $resolvedOutputPath -RoleName $RoleName -StigProfile $stigProfile

    # The exporters decide what the role declares; writing it is this function's job, so a test
    # can read their answer without a filesystem. See #19.
    Save-AnsibleRoleFile -OutputPath $role.TaskPath -Content ($tasks | Export-AnsibleTaskBySeverity -StigProfile $stigProfile)
    Save-AnsibleRoleFile -OutputPath $role.DefaultPath -Content ($tasks | Export-AnsibleConditionalValue -StigProfile $stigProfile)
    Save-AnsibleRoleFile -OutputPath $role.DefaultPath -Content ($tasks | Export-AnsibleOrganizationValue -StigProfile $stigProfile)

    Save-AnsibleRoleFile -OutputPath $role.HandlerPath -Content ($tasks | Export-AnsibleHandler)

    # The scaffolding writes handlers/main.yml once and never again, so a role scaffolded before
    # the handler channel existed has no import of the generated file and would run none of it.
    $handlerMain = Join-Path $role.HandlerPath 'main.yml'
    if ((Test-Path -Path $handlerMain) -and (Get-Content -Path $handlerMain -Raw) -notlike '*generated.yml*') {
        Write-Warning ('{0} does not import generated.yml, so the generated handlers will never run. Add an "ansible.builtin.import_tasks: generated.yml" entry to it.' -f $handlerMain)
    }

    # tasks/main.yml is written once too, so a role scaffolded before #196 tests its severity
    # toggles bare, and -e <toggle>=false fails there on ansible-core 2.19+ instead of skipping.
    $taskMain = Join-Path $role.TaskPath 'main.yml'
    $bareToggle = '(?m)^\s*when:\s*{0}_cat[123]\s*$' -f [regex]::Escape($stigProfile.VariablePrefix)
    if ((Test-Path -Path $taskMain) -and (Get-Content -Path $taskMain -Raw) -match $bareToggle) {
        Write-Warning ('{0} tests its severity toggles without "| bool", so -e <toggle>=false fails on ansible-core 2.19+ instead of skipping. Add "| bool" to each "when:" on the CAT imports.' -f $taskMain)
    }

    if (-not $PassThru) { return $role }

    # Only reports what the conversion already decided: the loader's set-aside rules, then dispatch's.
    $allSkipped = @($stig.Skipped) + @($skipped)
    [pscustomobject] @{
        StigName = $StigName
        StigVersion = $stigProfile.Revision
        RoleName = $RoleName
        VariablePrefix = $stigProfile.VariablePrefix
        RuleCount = $stig.RuleCount
        Converted = @($tasks | ForEach-Object { $_.RuleId })
        Skipped = @($allSkipped | Group-Object -Property Reason | ForEach-Object {
            [pscustomobject] @{ Reason = $_.Name; RuleId = @($_.Group.RuleId) }
        })
        Unanswered = $incomplete
        Role = $role
    }
}
