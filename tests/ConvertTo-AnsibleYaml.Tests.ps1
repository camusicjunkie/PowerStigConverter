#requires -Modules @{ ModuleName = 'Pester'; ModuleVersion = '6.2.0' }

BeforeAll {
    . $PSScriptRoot/Initialize-TestModule.ps1

    function ConvertTo-Text {
        param ($Task)

        InModuleScope -ModuleName PowerStigConverter -Parameters @{ Task = $Task } {
            param ($Task)
            ConvertTo-AnsibleYaml -Task $Task
        }
    }
}

Describe 'ConvertTo-AnsibleYaml' {

    # ansible-lint's yaml[indentation] wants a sequence indented under its key.
    It 'indents a sequence under its key' {
        $yaml = ConvertTo-Text -Task ([ordered] @{ name = 'Assert'; 'ansible.builtin.assert' = [ordered] @{ that = @('a', 'b') } })

        $yaml | Should-MatchString '(?m)^    that:\r?\n      - a\r?\n      - b'
    }

    # ansible-lint's key-order[task] wants name first and block last.
    It 'puts a task name first and its block last' {
        $yaml = ConvertTo-Text -Task ([ordered] @{ block = @([ordered] @{ name = 'Inner'; debug = $null }); when = 'x'; name = 'Outer' })

        $keys = [regex]::Matches($yaml, '(?m)^(?:- |  )(\w+):') | ForEach-Object { $_.Groups[1].Value }
        $keys | Should-BeCollection @('name', 'when', 'block')
    }

    It 'orders the tasks inside a block the same way' {
        $inner = [ordered] @{ block = @([ordered] @{ name = 'Deepest'; debug = $null }); name = 'Inner'; when = 'inner_toggle' }
        $yaml = ConvertTo-Text -Task ([ordered] @{ name = 'Outer'; block = @($inner) })

        $yaml | Should-MatchString '(?m)^    - name: Inner\r?\n      when: inner_toggle\r?\n      block:'
    }

    It 'leaves a task without a block in the order it was built' {
        $yaml = ConvertTo-Text -Task ([ordered] @{ name = 'Set'; 'ansible.windows.win_regedit' = [ordered] @{ path = 'HKLM:\x' }; when = 'x' })

        $yaml | Should-MatchString '(?m)^  ansible\.windows\.win_regedit:[\s\S]*^  when: x'
    }
}
