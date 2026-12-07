function New-AnsibleRoleScaffold {
    [Diagnostics.CodeAnalysis.SuppressMessageAttribute('PSUseShouldProcessForStateChangingFunctions', '', Justification = '-WhatIf support for the files it writes is not implemented yet')]
    [CmdletBinding()]
    param (
        # Directory the role directory is created under.
        [Parameter(Mandatory)]
        [string] $Path,

        [Parameter(Mandatory)]
        [string] $RoleName,

        # The STIG profile (Get-PowerStigProfile). The scaffolding names variables and asserts the
        # target OS from it, so it must be the STIG the generated files are built from.
        [Parameter(Mandatory)]
        $StigProfile
    )

    $rolePath = Join-Path $Path $RoleName

    # Scaffold only when the role is not already there. The plaster template writes the
    # hand-editable files (tasks/main.yml, defaults/main/main.yml, vars, handlers), so
    # re-running it over an existing role would discard whatever the user changed. The
    # generated files are written separately and are always replaced.
    if (-not (Test-Path -Path $rolePath)) {
        $plasterParams = @{
            TemplatePath = Join-Path $PSScriptRoot 'Roles'
            DestinationPath = $Path
            RoleName = $RoleName
            VariablePrefix = $StigProfile.VariablePrefix
            OsPattern = $StigProfile.OsPattern
            OsDescription = $StigProfile.OsDescription
            OsFamily = $StigProfile.OsFamily
            OsMajorVersion = if ($StigProfile.OsMajorVersion) { $StigProfile.OsMajorVersion } else { '' }
            NoLogo = $true
            Force = $true
        }

        $null = Invoke-Plaster @plasterParams

        # Plaster appends a newline to each template, leaving a blank last line yamllint rejects.
        foreach ($file in Get-ChildItem -Path $rolePath -Filter '*.yml' -Recurse -File) {
            $content = Get-Content -Path $file.FullName -Raw
            $newline = if ($content.Contains("`r`n")) { "`r`n" } else { "`n" }
            Set-Content -Path $file.FullName -Value ($content.TrimEnd() + $newline) -NoNewline
        }
    }
    else {
        Add-AnsibleEnvFact -Path (Join-Path $rolePath 'tasks/main.yml') -StigProfile $StigProfile
    }

    $taskPath = Join-Path $rolePath 'tasks'
    $defaultPath = Join-Path $rolePath 'defaults' | Join-Path -ChildPath 'main'
    $handlerPath = Join-Path $rolePath 'handlers'

    foreach ($required in $taskPath, $defaultPath, $handlerPath) {
        if (-not (Test-Path -Path $required)) {
            $null = New-Item -Path $required -ItemType Directory -Force
        }
    }

    [pscustomobject] @{
        Path = $rolePath
        TaskPath = $taskPath
        DefaultPath = $defaultPath
        HandlerPath = $handlerPath
    }
}

function Add-AnsibleEnvFact {
    <#
    .SYNOPSIS
        Adds the env fact to a Windows role's tasks/main.yml when it lacks one.
    .DESCRIPTION
        tasks/main.yml is hand-editable and written once, so a role scaffolded before the env fact
        existed never gets it from the template. The task is copied from the template so the two
        cannot drift, and inserted ahead of the CAT imports. See #149 and docs/adr/0017.
    #>
    [CmdletBinding()]
    param (
        [Parameter(Mandatory)]
        [string] $Path,

        [Parameter(Mandatory)]
        $StigProfile
    )

    if (-not (Test-Path -Path $Path -PathType Leaf) -or $StigProfile.OsFamily -ne 'Windows') {
        return
    }

    $prefix = $StigProfile.VariablePrefix
    $content = Get-Content -Path $Path -Raw
    if ($content -match ('(?m)^\s*{0}_env\s*:' -f [regex]::Escape($prefix))) {
        return
    }

    $template = Get-Content -Path (Join-Path $PSScriptRoot 'Roles/main_task.yml') -Raw
    $block = [regex]::Match($template, "(?ms)(^#[^\r\n]*\r?\n)?^- name: Index the target's environment.*?^  tags: always\r?\n\r?\n")
    if (-not $block.Success) {
        return
    }

    $task = $block.Value.Replace('<%= $PLASTER_PARAM_VariablePrefix %>', $prefix)
    $newline = if ($content.Contains("`r`n")) { "`r`n" } else { "`n" }
    $task = $task -replace '\r?\n', $newline

    $anchor = [regex]::Match($content, '(?m)^- name: Execute the CAT 1 tasks')
    $updated = if ($anchor.Success) {
        $content.Insert($anchor.Index, $task)
    }
    else {
        $content.TrimEnd() + $newline + $newline + $task.TrimEnd() + $newline
    }

    Set-Content -Path $Path -Value $updated -NoNewline
}
