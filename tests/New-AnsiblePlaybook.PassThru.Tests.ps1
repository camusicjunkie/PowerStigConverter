#requires -Modules @{ ModuleName = 'Pester'; ModuleVersion = '6.2.0' }

<#
    -PassThru reports what one conversion decided, for the collection's CI to build its status
    table and CHANGELOG from (#243). Each STIG here is written out by hand so every rule's fate is
    known: one rule per way dispatch or the loader can set a rule aside.
#>

BeforeDiscovery {
    # The rule in each fixture set aside for each skip reason; together they cover every reason.
    $script:windowsSkip = @(
        @{ Reason = 'Duplicate'; RuleId = 'V-14' }
        @{ Reason = 'Unparsed'; RuleId = 'V-15' }
        @{ Reason = 'WrongOsFamily'; RuleId = 'V-16' }
        @{ Reason = 'NoAdapter'; RuleId = 'V-17' }
        @{ Reason = 'Manual'; RuleId = 'V-18' }
        @{ Reason = 'Document'; RuleId = 'V-19' }
    )
    $script:linuxSkip = @(
        @{ Reason = 'AdapterSkipped'; RuleId = 'V-900' }
        @{ Reason = 'WrongOsFamily'; RuleId = 'V-902' }
    )
}

BeforeAll {
    . $PSScriptRoot/Initialize-TestModule.ps1

    function New-StigSource {
        param ([string] $Root, [string] $FileName, [string] $Stig, [string] $OrgSetting)

        $processed = Join-Path $Root 'source/StigData/Processed'
        $null = New-Item -ItemType Directory -Path $processed -Force
        Set-Content -Path (Join-Path $processed "$FileName.xml") -Value $Stig
        Set-Content -Path (Join-Path $processed "$FileName.org.default.xml") -Value $OrgSetting
    }

    function Get-SkippedRuleId {
        param ($Summary, [string] $Reason)

        @(($Summary.Skipped | Where-Object Reason -EQ $Reason).RuleId)
    }
}

Describe 'New-AnsiblePlaybook -PassThru' {

    Context 'a Windows STIG' {

        BeforeAll {
            $script:windowsRoot = Join-Path $TestDrive 'windows_source'
            New-StigSource -Root $windowsRoot -FileName 'WindowsClient-8-9.9' -Stig @'
<?xml version="1.0" encoding="utf-8"?>
<DISASTIG version="9" stigid="MS_Windows_8_STIG" title="Windows 8" fullversion="9.9">
  <AccountPolicyRule dscresourcemodule="SecurityPolicyDsc">
    <Rule id="V-10" severity="medium" conversionstatus="pass" title="SRG" dscresource="AccountPolicy">
      <DuplicateOf />
      <IsNullOrEmpty>False</IsNullOrEmpty>
      <OrganizationValueRequired>True</OrganizationValueRequired>
      <OrganizationValueTestString>'{0}' -ge '15'</OrganizationValueTestString>
      <PolicyName>Account lockout duration</PolicyName>
      <PolicyValue />
    </Rule>
    <Rule id="V-11" severity="low" conversionstatus="pass" title="SRG" dscresource="AccountPolicy">
      <DuplicateOf />
      <IsNullOrEmpty>False</IsNullOrEmpty>
      <OrganizationValueRequired>True</OrganizationValueRequired>
      <OrganizationValueTestString>'{0}' -le '3'</OrganizationValueTestString>
      <PolicyName>Account lockout threshold</PolicyName>
      <PolicyValue />
    </Rule>
  </AccountPolicyRule>
  <RegistryRule dscresourcemodule="PSDscResources">
    <Rule id="V-12" severity="high" conversionstatus="pass" title="SRG" dscresource="RegistryPolicyFile">
      <DuplicateOf />
      <Ensure>Present</Ensure>
      <IsNullOrEmpty>False</IsNullOrEmpty>
      <Key>HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Services\LanmanServer\Parameters</Key>
      <OrganizationValueRequired>False</OrganizationValueRequired>
      <OrganizationValueTestString />
      <ValueData>0</ValueData>
      <ValueName>SMB1</ValueName>
      <ValueType>Dword</ValueType>
    </Rule>
    <Rule id="V-13.a" severity="medium" conversionstatus="pass" title="SRG" dscresource="RegistryPolicyFile">
      <DuplicateOf />
      <Ensure>Present</Ensure>
      <IsNullOrEmpty>False</IsNullOrEmpty>
      <Key>HKEY_LOCAL_MACHINE\SOFTWARE\Fixture</Key>
      <OrganizationValueRequired>False</OrganizationValueRequired>
      <OrganizationValueTestString />
      <ValueData>1</ValueData>
      <ValueName>First</ValueName>
      <ValueType>Dword</ValueType>
    </Rule>
    <Rule id="V-13.b" severity="medium" conversionstatus="pass" title="SRG" dscresource="RegistryPolicyFile">
      <DuplicateOf />
      <Ensure>Present</Ensure>
      <IsNullOrEmpty>False</IsNullOrEmpty>
      <Key>HKEY_LOCAL_MACHINE\SOFTWARE\Fixture</Key>
      <OrganizationValueRequired>False</OrganizationValueRequired>
      <OrganizationValueTestString />
      <ValueData>1</ValueData>
      <ValueName>Second</ValueName>
      <ValueType>Dword</ValueType>
    </Rule>
    <Rule id="V-14" severity="high" conversionstatus="pass" title="SRG" dscresource="RegistryPolicyFile">
      <DuplicateOf>V-12</DuplicateOf>
      <Ensure>Present</Ensure>
      <IsNullOrEmpty>False</IsNullOrEmpty>
      <Key>HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Services\LanmanServer\Parameters</Key>
      <OrganizationValueRequired>False</OrganizationValueRequired>
      <OrganizationValueTestString />
      <ValueData>0</ValueData>
      <ValueName>SMB1</ValueName>
      <ValueType>Dword</ValueType>
    </Rule>
    <Rule id="V-15" severity="medium" conversionstatus="fail" title="SRG" dscresource="None">
      <DuplicateOf />
      <OrganizationValueRequired>False</OrganizationValueRequired>
    </Rule>
  </RegistryRule>
  <nxFileLineRule dscresourcemodule="nx">
    <Rule id="V-16" severity="medium" conversionstatus="pass" title="SRG" dscresource="nxFileLine">
      <ContainsLine>a line</ContainsLine>
      <DoesNotContainPattern />
      <DuplicateOf />
      <FilePath>/etc/fixture.conf</FilePath>
      <OrganizationValueRequired>False</OrganizationValueRequired>
    </Rule>
  </nxFileLineRule>
  <MadeUpRule dscresourcemodule="None">
    <Rule id="V-17" severity="low" conversionstatus="pass" title="SRG" dscresource="MadeUp">
      <DuplicateOf />
    </Rule>
  </MadeUpRule>
  <ManualRule dscresourcemodule="None">
    <Rule id="V-18" severity="medium" conversionstatus="pass" title="SRG" dscresource="None">
      <DuplicateOf />
    </Rule>
  </ManualRule>
  <DocumentRule dscresourcemodule="None">
    <Rule id="V-19" severity="low" conversionstatus="pass" title="SRG" dscresource="None">
      <DuplicateOf />
    </Rule>
  </DocumentRule>
</DISASTIG>
'@ -OrgSetting @'
<?xml version="1.0" encoding="utf-8"?>
<OrganizationalSettings fullversion="9.9">
  <OrganizationalSetting id="V-10" PolicyValue="15" />
  <OrganizationalSetting id="V-11" PolicyValue="" />
</OrganizationalSettings>
'@

            $splat = @{
                StigName = 'WindowsClient-8'
                Path = $windowsRoot
                AllowIncompleteOrganizationValue = $true
                WarningAction = 'SilentlyContinue'
            }
            $script:plain = @(New-AnsiblePlaybook @splat -OutputPath (Join-Path $TestDrive 'windows_plain') 6>$null)
            $script:summary = @(New-AnsiblePlaybook @splat -OutputPath (Join-Path $TestDrive 'windows') -PassThru 6>$null)
        }

        It 'returns one summary' {
            $summary.Count | Should-Be 1
            $summary[0].StigName | Should-Be 'WindowsClient-8'
        }

        It 'returns no summary without -PassThru, only the role as before' {
            $plain.Count | Should-Be 1
            $plain[0].TaskPath | Should -Exist
            $plain[0].psobject.Properties.Name | Should-NotContainCollection 'Skipped'
        }

        It 'names the STIG version, the role and its variable prefix' {
            $summary[0].StigVersion | Should-Be '9.9'
            $summary[0].RoleName | Should-Be 'windowsclient_8'
            $summary[0].VariablePrefix | Should-Be 'stig_client_8'
        }

        It 'carries the role it wrote' {
            $summary[0].Role.TaskPath | Should -Exist
        }

        It 'lists every rule that produced a task, sub-rules included' {
            @($summary[0].Converted | Sort-Object) | Should-BeCollection @('V-10', 'V-11', 'V-12', 'V-13.a', 'V-13.b')
        }

        It 'lists <RuleId> as skipped because <Reason>' -ForEach $windowsSkip {
            Get-SkippedRuleId -Summary $summary[0] -Reason $Reason | Should-BeCollection @($RuleId)
        }

        It 'accounts for every rule in the STIG exactly once' {
            $summary[0].RuleCount | Should-Be 11
            $all = @($summary[0].Converted) + @($summary[0].Skipped.RuleId)
            @($all | Sort-Object -Unique).Count | Should-Be 11
            $all.Count | Should-Be 11
        }

        It 'lists the organization values left unanswered' {
            @($summary[0].Unanswered.RuleId) | Should-BeCollection @('V-11')
        }
    }

    Context 'a Linux STIG' {

        BeforeAll {
            $script:linuxRoot = Join-Path $TestDrive 'linux_source'
            # V-900's FilePath is a directory, which Build-AnsibleNxFileLineTask skips (ADR 0009).
            New-StigSource -Root $linuxRoot -FileName 'RHEL-9-9.9' -Stig @'
<?xml version="1.0" encoding="utf-8"?>
<DISASTIG version="9" stigid="RHEL_9_STIG" title="Red Hat Enterprise Linux 9" fullversion="9.9">
  <nxFileLineRule dscresourcemodule="nx">
    <Rule id="V-900" severity="medium" conversionstatus="pass" title="SRG" dscresource="nxFileLine">
      <ContainsLine />
      <DoesNotContainPattern />
      <DuplicateOf />
      <FilePath>/etc/skipped.d/</FilePath>
      <OrganizationValueRequired>True</OrganizationValueRequired>
    </Rule>
    <Rule id="V-901" severity="medium" conversionstatus="pass" title="SRG" dscresource="nxFileLine">
      <ContainsLine>kept line</ContainsLine>
      <DoesNotContainPattern />
      <DuplicateOf />
      <FilePath>/etc/kept.conf</FilePath>
      <OrganizationValueRequired>False</OrganizationValueRequired>
    </Rule>
  </nxFileLineRule>
  <RegistryRule dscresourcemodule="PSDscResources">
    <Rule id="V-902" severity="high" conversionstatus="pass" title="SRG" dscresource="RegistryPolicyFile">
      <DuplicateOf />
      <Ensure>Present</Ensure>
      <IsNullOrEmpty>False</IsNullOrEmpty>
      <Key>HKEY_LOCAL_MACHINE\SOFTWARE\Fixture</Key>
      <OrganizationValueRequired>False</OrganizationValueRequired>
      <OrganizationValueTestString />
      <ValueData>1</ValueData>
      <ValueName>Value</ValueName>
      <ValueType>Dword</ValueType>
    </Rule>
  </RegistryRule>
</DISASTIG>
'@ -OrgSetting @'
<?xml version="1.0" encoding="utf-8"?>
<OrganizationalSettings fullversion="9.9">
  <OrganizationalSetting id="V-900" ContainsLine="" DoesNotContainPattern="" />
</OrganizationalSettings>
'@

            $script:linux = New-AnsiblePlaybook -StigName 'RHEL-9' -Path $linuxRoot `
                -OutputPath (Join-Path $TestDrive 'linux') -RoleName 'linux_role' -PassThru `
                -WarningAction SilentlyContinue 6>$null
        }

        It 'names the role it was asked for, and the prefix the STIG gives' {
            $linux.StigName | Should-Be 'RHEL-9'
            $linux.StigVersion | Should-Be '9.9'
            $linux.RoleName | Should-Be 'linux_role'
            $linux.VariablePrefix | Should-Be 'stig_rhel_9'
        }

        It 'lists the rule that produced a task' {
            @($linux.Converted) | Should-BeCollection @('V-901')
        }

        It 'lists <RuleId> as skipped because <Reason>' -ForEach $linuxSkip {
            Get-SkippedRuleId -Summary $linux -Reason $Reason | Should-BeCollection @($RuleId)
        }

        It 'accounts for every rule in the STIG' {
            $linux.RuleCount | Should-Be 3
            (@($linux.Converted) + @($linux.Skipped.RuleId)).Count | Should-Be 3
        }

        It 'reports no unanswered value for a rule that produced no task' {
            @($linux.Unanswered) | Should-BeCollection @()
        }
    }
}

# The recorder's ValidateSet is the one list of skip reasons; each must be exercised above.
Describe 'Add-AnsibleSkippedRule' {

    It 'accepts exactly the skip reasons the summary tests exercise' -ForEach @{ Exercised = @(($windowsSkip + $linuxSkip).Reason | Sort-Object -Unique) } {
        $reasons = InModuleScope -ModuleName PowerStigConverter {
            (Get-Command Add-AnsibleSkippedRule).Parameters['Reason'].Attributes.ValidValues
        }

        @($reasons | Sort-Object) | Should-BeCollection $Exercised
    }
}
