#requires -Modules @{ ModuleName = 'Pester'; ModuleVersion = '6.2.0' }

BeforeAll {
    . $PSScriptRoot/Initialize-TestModule.ps1

    function New-Scaffold {
        param ($Path, $RoleName, $StigName)

        InModuleScope -ModuleName PowerStigConverter -Parameters @{
            Path = $Path; RoleName = $RoleName; StigName = $StigName
        } {
            param ($Path, $RoleName, $StigName)
            New-AnsibleRoleScaffold -Path $Path -RoleName $RoleName -StigProfile (Get-PowerStigProfile -StigName $StigName) 6>$null
        }
    }
}

Describe 'New-AnsibleRoleScaffold' {

    Context 'laying out a new role' {

        BeforeAll {
            $script:root = Join-Path $TestDrive 'new'
            $null = New-Item -Path $root -ItemType Directory -Force
            $script:scaffold = New-Scaffold -Path $root -RoleName 'my_role' -StigName 'WindowsServer-2022-MS'
        }

        It 'creates the role directory under the path it was given' {
            $scaffold.Path | Should-Be (Join-Path $root 'my_role')
            $scaffold.Path | Should -Exist
        }

        It 'reports where the generated files go' {
            $scaffold.TaskPath | Should-Be (Join-Path $scaffold.Path 'tasks')
            $scaffold.DefaultPath | Should-Be (Join-Path $scaffold.Path 'defaults' | Join-Path -ChildPath 'main')
            $scaffold.HandlerPath | Should-Be (Join-Path $scaffold.Path 'handlers')
        }

        It 'creates the hand-editable <RelativePath>' -ForEach @(
            @{ RelativePath = 'tasks/main.yml' }
            @{ RelativePath = 'defaults/main/main.yml' }
            @{ RelativePath = 'vars/main.yml' }
            @{ RelativePath = 'handlers/main.yml' }
            @{ RelativePath = 'meta/main.yml' }
        ) {
            Join-Path $scaffold.Path $RelativePath | Should -Exist
        }

        # Plaster appends a newline to each template; a blank last line fails yaml[empty-lines].
        It 'ends <RelativePath> with one newline' -ForEach @(
            @{ RelativePath = 'tasks/main.yml' }
            @{ RelativePath = 'defaults/main/main.yml' }
            @{ RelativePath = 'vars/main.yml' }
            @{ RelativePath = 'handlers/main.yml' }
            @{ RelativePath = 'meta/main.yml' }
        ) {
            Get-Content -Path (Join-Path $scaffold.Path $RelativePath) -Raw | Should-MatchString '\S\r?\n\z'
        }

        # ansible-lint's schema[meta] requires an author and a license.
        It 'names an author and a license in the galaxy metadata' {
            Join-Path $scaffold.Path 'meta/main.yml' | Should -FileContentMatch '^  author: \S'
            Join-Path $scaffold.Path 'meta/main.yml' | Should -FileContentMatch '^  license: \S'
        }

        It 'declares the collections every Windows task generator targets' {
            $meta = Get-Content -Path (Join-Path $scaffold.Path 'meta/main.yml') -Raw

            $meta | Should-BeLikeString '*platforms:*'
            $meta | Should-BeLikeString '*name: Windows*'
            $meta | Should-BeLikeString '*ansible.windows*'
            $meta | Should-BeLikeString '*community.windows*'
        }

        It 'creates the directories the generated files are written into' {
            $scaffold.TaskPath | Should -Exist
            $scaffold.DefaultPath | Should -Exist
            $scaffold.HandlerPath | Should -Exist
        }

        # The hand-editable one is written once and never again, so the generated handlers go in
        # a file of their own that it imports.
        It 'has the hand-editable handler file import the generated one' {
            Join-Path $scaffold.Path 'handlers/main.yml' | Should -FileContentMatch 'import_tasks: generated.yml'
        }
    }

    # The scaffolding and the generated files have to agree on variable names, so the template
    # is handed the same prefix the generators derive.
    Context 'naming things from the STIG' {

        It 'uses the prefix derived from the STIG throughout the scaffolding' {
            $root = Join-Path $TestDrive 'named'
            $null = New-Item -Path $root -ItemType Directory -Force
            $scaffold = New-Scaffold -Path $root -RoleName 'named_role' -StigName 'WindowsClient-11'

            $main = Get-Content -Path (Join-Path $scaffold.Path 'tasks/main.yml') -Raw
            $defaults = Get-Content -Path (Join-Path $scaffold.Path 'defaults/main/main.yml') -Raw

            $main | Should-BeLikeString '*stig_client_11_cat1*'
            $defaults | Should-BeLikeString '*stig_client_11_server_core*'
        }

        # The fact a Permission path's variable resolves through. See docs/adr/0017.
        It 'indexes the target environment by lowercased name' {
            $root = Join-Path $TestDrive 'env'
            $null = New-Item -Path $root -ItemType Directory -Force
            $scaffold = New-Scaffold -Path $root -RoleName 'env_role' -StigName 'WindowsServer-2022-MS'

            $main = Get-Content -Path (Join-Path $scaffold.Path 'tasks/main.yml') -Raw

            $main | Should-MatchString ([regex]::Escape(
                "stig_server_2022_env: `"{{ dict(ansible_facts['env'].keys() | map('lower') | zip(ansible_facts['env'].values())) }}`""))
        }

        It 'asserts the OS the STIG is for' {
            $root = Join-Path $TestDrive 'os'
            $null = New-Item -Path $root -ItemType Directory -Force
            $scaffold = New-Scaffold -Path $root -RoleName 'os_role' -StigName 'WindowsServer-2012R2-DC'

            Get-Content -Path (Join-Path $scaffold.Path 'tasks/main.yml') -Raw |
                Should-BeLikeString '*Microsoft Windows Server 2012 R2*'
        }

        # ansible-core 2.19 rejects a conditional that is not a boolean, which the regex_search
        # filter's matched string is not; the search test is.
        It 'matches the <OsFamily> product name with a test, not a filter' -ForEach @(
            @{ OsFamily = 'Windows'; StigName = 'WindowsServer-2022-MS' }
            @{ OsFamily = 'RedHat'; StigName = 'RHEL-9' }
        ) {
            $root = Join-Path $TestDrive "match_$OsFamily"
            $null = New-Item -Path $root -ItemType Directory -Force
            $scaffold = New-Scaffold -Path $root -RoleName 'match_role' -StigName $StigName

            $main = Get-Content -Path (Join-Path $scaffold.Path 'tasks/main.yml') -Raw

            $main | Should-MatchString "ansible_facts\['distribution'\] is search\("
            $main | Should-NotBeLikeString '*regex_search*'
        }

        # -e <toggle>=false passes a string, which ansible-core 2.19+ rejects uncast. See #196.
        It 'casts the <OsFamily> severity toggles to booleans' -ForEach @(
            @{ OsFamily = 'Windows'; StigName = 'WindowsServer-2022-MS' }
            @{ OsFamily = 'RedHat'; StigName = 'RHEL-9' }
        ) {
            $root = Join-Path $TestDrive "severity_$OsFamily"
            $null = New-Item -Path $root -ItemType Directory -Force
            $scaffold = New-Scaffold -Path $root -RoleName 'severity_role' -StigName $StigName

            $main = Get-Content -Path (Join-Path $scaffold.Path 'tasks/main.yml') -Raw

            foreach ($category in 'cat1', 'cat2', 'cat3') {
                $main | Should-MatchString ('(?m)^  when: \w+_{0} \| bool\r?$' -f $category)
            }
        }

        # INJECT_FACTS_AS_VARS goes away in ansible-core 2.24; see #150.
        It 'reads no fact as a top-level ansible_ variable (<OsFamily>)' -ForEach @(
            @{ OsFamily = 'Windows'; StigName = 'WindowsServer-2022-MS' }
            @{ OsFamily = 'RedHat'; StigName = 'RHEL-9' }
        ) {
            $root = Join-Path $TestDrive "toplevel_$OsFamily"
            $null = New-Item -Path $root -ItemType Directory -Force
            $scaffold = New-Scaffold -Path $root -RoleName 'tl_role' -StigName $StigName

            $main = Get-Content -Path (Join-Path $scaffold.Path 'tasks/main.yml') -Raw
            ($main -match 'ansible_(?!facts\b)') | Should-BeFalse
        }
    }

    # Re-running New-AnsiblePlaybook must not discard edits to the four scaffolding files, so
    # the template is only ever run when the role is not already there.
    Context 'a role that already exists' {

        BeforeAll {
            $script:existingRoot = Join-Path $TestDrive 'existing'
            $null = New-Item -Path $existingRoot -ItemType Directory -Force
            $script:first = New-Scaffold -Path $existingRoot -RoleName 'again' -StigName 'WindowsServer-2022-MS'

            Set-Content -Path (Join-Path $first.Path 'vars/main.yml') -Value '# hand written'
            $script:second = New-Scaffold -Path $existingRoot -RoleName 'again' -StigName 'WindowsServer-2022-MS'
        }

        It 'leaves the existing scaffolding files untouched' {
            Get-Content -Path (Join-Path $first.Path 'vars/main.yml') -Raw |
                Should-BeLikeString '*hand written*'
        }

        It 'still reports the same paths, so the caller can carry on writing into them' {
            $second.Path | Should-Be $first.Path
            $second.TaskPath | Should-Be $first.TaskPath
            $second.DefaultPath | Should-Be $first.DefaultPath
        }
    }

    # A role scaffolded before #137 has no env fact, and tasks/main.yml is written once. See #149.
    Context 'a role that predates the env fact' {

        BeforeAll {
            $script:envLine = 'stig_server_2022_env:'
        }

        BeforeEach {
            $script:oldRoot = Join-Path $TestDrive ([guid]::NewGuid())
            $null = New-Item -Path $oldRoot -ItemType Directory -Force
            $script:old = New-Scaffold -Path $oldRoot -RoleName 'old' -StigName 'WindowsServer-2022-MS'
            $script:oldMain = Join-Path $old.Path 'tasks/main.yml'

            $text = (Get-Content -Path $oldMain -Raw) -replace '(?ms)^# A Permission path.*?tags: always\r?\n\r?\n', ''
            $text = $text.Replace('- name: Execute the CAT 1 tasks', "- name: Hand written`n  ansible.builtin.debug:`n    msg: mine`n`n- name: Execute the CAT 1 tasks")
            Set-Content -Path $oldMain -Value $text -NoNewline
        }

        It 'sets the env fact when regenerated, keeping the hand edits' {
            Get-Content -Path $oldMain -Raw | Should-NotBeLikeString "*$envLine*"

            $null = New-Scaffold -Path $oldRoot -RoleName 'old' -StigName 'WindowsServer-2022-MS'

            $main = Get-Content -Path $oldMain -Raw
            $main | Should-BeLikeString "*$envLine*"
            $main | Should-BeLikeString '*msg: mine*'
            $main.IndexOf($envLine) | Should -BeLessThan $main.IndexOf('Execute the CAT 1 tasks')
        }

        It 'changes nothing on a second regeneration' {
            $null = New-Scaffold -Path $oldRoot -RoleName 'old' -StigName 'WindowsServer-2022-MS'
            $once = Get-Content -Path $oldMain -Raw
            $null = New-Scaffold -Path $oldRoot -RoleName 'old' -StigName 'WindowsServer-2022-MS'

            Get-Content -Path $oldMain -Raw | Should-Be $once
        }

        It 'leaves a file that already sets it alone, edits included' {
            $null = New-Scaffold -Path $oldRoot -RoleName 'old' -StigName 'WindowsServer-2022-MS'
            $edited = (Get-Content -Path $oldMain -Raw).Replace('msg: mine', 'msg: edited')
            Set-Content -Path $oldMain -Value $edited -NoNewline
            $null = New-Scaffold -Path $oldRoot -RoleName 'old' -StigName 'WindowsServer-2022-MS'

            Get-Content -Path $oldMain -Raw | Should-Be $edited
        }

        It 'does not add it to a Linux role' {
            $root = Join-Path $TestDrive 'oldlinux'
            $null = New-Item -Path $root -ItemType Directory -Force
            $r = New-Scaffold -Path $root -RoleName 'l' -StigName 'RHEL-9'
            $null = New-Scaffold -Path $root -RoleName 'l' -StigName 'RHEL-9'

            Get-Content -Path (Join-Path $r.Path 'tasks/main.yml') -Raw | Should-NotBeLikeString '*_env:*'
        }
    }

    # ADR 0007: a Linux STIG gets the Linux templates instead, selected by Plaster's own
    # condition attribute on OsFamily rather than a second TemplatePath.
    Context 'a Linux STIG' {

        BeforeAll {
            $script:linuxRoot = Join-Path $TestDrive 'linux'
            $null = New-Item -Path $linuxRoot -ItemType Directory -Force
            $script:linux = New-Scaffold -Path $linuxRoot -RoleName 'linux_role' -StigName 'RHEL-9'
        }

        It 'asserts the RedHat family and major version instead of Windows' {
            $main = Get-Content -Path (Join-Path $linux.Path 'tasks/main.yml') -Raw

            $main | Should-MatchString "ansible_facts\['os_family'\] == 'RedHat'"
            $main | Should-MatchString "ansible_facts\['distribution_major_version'\] == '9'"
            $main | Should-NotBeLikeString '*Windows*'
        }

        It 'sets no Server Core fact, which does not exist on Linux' {
            Get-Content -Path (Join-Path $linux.Path 'tasks/main.yml') -Raw |
                Should-NotBeLikeString '*Server Core*'
            Get-Content -Path (Join-Path $linux.Path 'defaults/main/main.yml') -Raw |
                Should-NotBeLikeString '*server_core*'
        }

        It 'sets no env fact, since Permission is the only rule type that reads one and targets Windows' {
            Get-Content -Path (Join-Path $linux.Path 'tasks/main.yml') -Raw |
                Should-NotBeLikeString '*_env:*'
        }

        It 'scaffolds no reboot handler, since no in-scope Linux rule notifies one' {
            Get-Content -Path (Join-Path $linux.Path 'handlers/main.yml') -Raw |
                Should-NotBeLikeString '*win_reboot*'
        }

        It 'declares the EL platform by major version and no collections, since every Linux task generator targets ansible.builtin only' {
            $meta = Get-Content -Path (Join-Path $linux.Path 'meta/main.yml') -Raw

            $meta | Should-BeLikeString '*name: EL*'
            $meta | Should-BeLikeString '*- "9"*'
            $meta | Should-NotBeLikeString '*collections:*'
        }
    }

    # A role whose directories were partly removed, or one that predates the defaults/main
    # layout, still has to end up with somewhere to write the generated files.
    Context 'a role missing the generated directories' {

        It 'recreates the directories without re-running the template' {
            $root = Join-Path $TestDrive 'partial'
            $null = New-Item -Path $root -ItemType Directory -Force
            $scaffold = New-Scaffold -Path $root -RoleName 'partial_role' -StigName 'WindowsServer-2022-MS'

            Set-Content -Path (Join-Path $scaffold.Path 'handlers/main.yml') -Value '# hand written'
            Remove-Item -Path $scaffold.TaskPath -Recurse -Force
            Remove-Item -Path $scaffold.DefaultPath -Recurse -Force

            $repaired = New-Scaffold -Path $root -RoleName 'partial_role' -StigName 'WindowsServer-2022-MS'

            $repaired.TaskPath | Should -Exist
            $repaired.DefaultPath | Should -Exist
            Get-Content -Path (Join-Path $scaffold.Path 'handlers/main.yml') -Raw |
                Should-BeLikeString '*hand written*'
        }
    }
}
