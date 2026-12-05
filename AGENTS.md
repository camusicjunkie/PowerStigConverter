# PowerStigConverter

Converts Microsoft PowerStig's processed STIG XML data into Ansible roles.

## Build and test

The module is laid out as source under `Source/` and assembled with
[ModuleBuilder](https://github.com/PoshCode/ModuleBuilder); `Source/build.psd1` is the build
configuration and the output lands in `build/PowerStigConverter/<version>/` (gitignored).
`build.ps1` drives [InvokeBuild](https://github.com/nightroman/Invoke-Build) tasks defined in
`PowerStigConverter.build.ps1`; [PSDepend](https://github.com/RamblingCookieMonster/PSDepend)
installs what `PowerStigConverter.depend.psd1` lists into `build/modules`.

```powershell
./build.ps1 -ResolveDependency -Task Noop                          # first time: dependencies
./build.ps1 -Task QuickTest                                        # build at 0.0.0, run the suite
./build.ps1 -Task QuickTest -TestPath ./tests/Get-PowerStigFile.Tests.ps1
./build.ps1 -Task Defects                                          # only the known-defect tests
./build.ps1                                                        # Clean, Analyze, Build, Test
```

`Build` and the default task version the module with [GitVersion](https://gitversion.net), which
must be on `PATH`; `DevBuild` and `QuickTest` build at `0.0.0` without it. `Analyze` runs
PSScriptAnalyzer over `Source/Public`, `Source/Private` and `prefix.ps1`, and on PowerShell 7 with
Windows PowerShell beside it also checks that 5.1 can parse every script.

CI runs Build and Test under both PowerShell 7 and Windows PowerShell 5.1, and Analyze under 7
(5.1's approved-verb list predates `Build`, so it flags every generator). A branch with
an open PR is not done until `gh pr checks` is green. Pushing a `vX.Y.Z` tag on `main` runs
`.github/workflows/release.yml`, which publishes that version to the PowerShell Gallery (secret
`NUGET_API_KEY`) and creates the GitHub release.

The manifest in `Source/` keeps `ModuleVersion` at `0.0.0` and the export lists empty: the build
sets the version and fills the exports from `Source/Public`. Do not edit them by hand.

Tests import the **built** module, not `Source/*.ps1`, which is what lets `InModuleScope` reach
the private functions and reproduces the script-scope data `Source/prefix.ps1` sets up. Code
coverage has to be measured over the build output for the same reason — pointed at `Source/` it
reports 0%. `tests/Initialize-TestModule.ps1` builds the module itself when there is no build
or the build is older than `Source/`, so a single test file can still be run with bare `Invoke-Pester`.

Tests tagged `KnownDefect` are excluded by default and are expected to fail; none exist at
present. Tag a test that way when it describes a defect you are not fixing in that pass, and
untag it when the defect is fixed.

Touching a task generator, `OrganizationData.psd1`, `RuleCorrection.psd1` or dispatch: read
`docs/agents/generators.md` first.

## Live test host

The VirtualBox lab lives in the VmLab module (`D:\PowerShell\Modules\VmLab`), not here. Its
`examples/PowerStigConverter/Invoke-StigLabRun.ps1` restores a VmLab VM to its baseline, generates
roles from this clone and applies them from WSL's Ansible; the lab's answers to blank organization
values (`LabOrganizationValues.psd1`) sit beside it. VM state and run output live under
`%LOCALAPPDATA%\VmLab\<Name>\`. Older runs remain in the gitignored `lab/.local/`, which
`docs/timings/Measure-TaskTiming.ps1` still reads by default.

## Agent skills

### Issue tracker

Issues live in GitHub Issues for `camusicjunkie/PowerStigConverter`, via the `gh` CLI.
See `docs/agents/issue-tracker.md`, which includes what a `Closes #n` commit owes its issue's labels.

### Triage labels

The five canonical triage roles, each label string equal to its name.
See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `CONTEXT.md` and `docs/adr/` at the repo root.
See `docs/agents/domain.md`.
