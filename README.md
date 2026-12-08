# PowerStigConverter

Convert Microsoft's [PowerStig](https://github.com/microsoft/PowerStig/) STIG data into Ansible roles.

> **Being replaced by [StigWright](https://github.com/camusicjunkie/StigWright)**, which builds on DISA's
> own quarterly content instead of PowerStig's. This module gets only the fixes the live
> [`camusicjunkie.stig`](https://github.com/camusicjunkie/ansible-collection-stig) collection needs.
> The research behind the move lives in StigWright's `docs/research/`.

## Description

PowerStig is a PowerShell module maintained by Microsoft that automates the application of a
[DISA STIG](https://public.cyber.mil/stigs/) using PowerShell DSC. It ships something valuable
beyond the DSC itself: a set of processed XML files in which every STIG rule has already been
parsed into structured, machine-readable data.

That parsed data is unusable from Ansible, because PowerStig delivers it through DSC composite
resources. This module bridges the gap. It reads PowerStig's processed STIG XML directly and emits
Ansible tasks, variables, and role scaffolding — so the same rule data can drive an Ansible run
instead of a DSC one.

## Requirements

- Windows PowerShell 5.1, or [PowerShell 7](https://learn.microsoft.com/powershell/scripting/install/installing-powershell)
  — CI runs the suite on both, and a role generated on one is byte-for-byte the role generated
  on the other
- [`git`](https://git-scm.com/) on `PATH` — used to fetch the PowerStig data files
- [`powershell-yaml`](https://www.powershellgallery.com/packages/powershell-yaml) — provides the
  `ConvertTo-Yaml` command used to serialise tasks
- [`Plaster`](https://www.powershellgallery.com/packages/Plaster) — scaffolds the role directories

The version floor and both modules are declared in the module manifest, so `Import-Module` will
not load PowerStigConverter without them.

```powershell
Install-Module -Name powershell-yaml, Plaster -Scope CurrentUser
```

### On the hosts a generated role runs against

The **IIS** and **SQL Server** tasks call `ansible.windows.win_dsc`, so the DSC resource modules
they name have to be installed on the target. `win_dsc` loads resource modules under the target's
execution policy, which must allow them (`RemoteSigned`, Server's default). A **SQL Server** role
additionally needs
[`SqlServerDsc`](https://www.powershellgallery.com/packages/SqlServerDsc) **17.0.0 or later**:
`SqlScriptQuery`'s `Id` property is a Key from 17.x onward and does not exist on 15.x or 16.x, and
`win_dsc` treats a Key as a required option — so an older module fails the task with *missing
required arguments: Id*. PowerStig's own minimum is 15.1.1, which a host on 17.x also satisfies.

**Connect as a domain account, not a local administrator.** A Windows role sets
`LocalAccountTokenFilterPolicy` to 0 (V-253357 on Windows 11, V-254429 on Server 2022 MS), after
which a local administrator gets a filtered token over the network. WinRM then refuses it, and
every later task fails with *the specified credentials were rejected by the server*. The built-in
Administrator is no exception, because the same STIGs turn on its Admin Approval Mode
(`FilterAdministratorToken`). A domain account in the target's local Administrators group keeps a
full token. It must not be a Domain or Enterprise Admin, because on a domain member the STIG also
denies those groups network logon (V-253491, V-278184), alongside `Local account`.

On a host that isn't domain-joined the STIG marks the rule not applicable, and the role skips it
there. The same goes for every rule whose check text
says it is NA off a domain: its task runs only when `ansible_facts['windows_domain_member']` is true
(`docs/adr/0026`).

## Installation

```powershell
Install-Module -Name PowerStigConverter -Scope CurrentUser
```

Or build it from source — see [Building](#building).

## Usage

### 1. Fetch the PowerStig data

`Copy-PowerStigFile` sparse-clones the processed STIG data out of the PowerStig repository into
`$env:LOCALAPPDATA\PowerStig`. Run it once, and again whenever you want newer STIG releases.

```powershell
Copy-PowerStigFile
```

Pass `-Path` to download somewhere else. Relative paths are resolved against your current
location, and the directory does not need to exist yet.

```powershell
Copy-PowerStigFile -Path D:\stigs
```

### 2. Generate a role

```powershell
New-AnsiblePlaybook -StigName WindowsServer-2022-MS
```

`-StigName` tab-completes from the STIG files you downloaded in step 1. When several versions of a
STIG are present, the highest version is used.

If you gave `Copy-PowerStigFile` a `-Path`, pass the same one here so the STIG data can be found.
Tab completion always reads the default location.

```powershell
New-AnsiblePlaybook -StigName WindowsServer-2022-MS -Path D:\stigs
```

A complete Ansible role is created in the current directory, named after the STIG. Use
`-OutputPath` to build it somewhere else and `-RoleName` to name it yourself; the directory is
created if it does not exist. A STIG whose name ends in `-All` drops it, so `WindowsDefender-All` gives `windowsdefender`.

```powershell
New-AnsiblePlaybook -StigName WindowsServer-2022-MS -OutputPath .\roles -RoleName stig_2022_ms
```

`-PassThru` returns a summary of the conversion in place of the role's paths: the STIG name and
version, the role name and variable prefix, the rules converted, the rules skipped grouped by
reason, the organization values left unanswered, and the role itself under `Role`.

## What it generates

```
<RoleName>/
  tasks/
    main.yml                   asserts the OS, imports each severity file by tag
    cat1.yml                   generated
    cat2.yml                   generated
    cat3.yml                   generated
  defaults/main/
    main.yml                   hand-editable defaults
    main_default_cat1.yml      generated
    main_default_cat2.yml      generated
    main_default_cat3.yml      generated
    main_default_org.yml       generated
    main_default_severity.yml  generated
  vars/main.yml
  handlers/main.yml            imports generated.yml
  handlers/generated.yml       generated
```

Re-running is safe. The generated files are replaced every run; the four scaffolding files are
written once and never overwritten, so edits to them survive.

Tasks are split by rule severity, matching the DISA category system:

| File | Severity | DISA category |
| --- | --- | --- |
| `cat1.yml` | high | CAT I |
| `cat2.yml` | medium | CAT II |
| `cat3.yml` | low | CAT III |

All three are always written. A severity at which no task was generated - Windows Defender has no low
rules - gets a file holding an empty task list and the reason it is empty, because `tasks/main.yml`
imports all three statically. Its `main_default_catN.yml` is likewise written as an empty mapping,
so a re-run cannot leave toggles behind from a revision that did generate tasks at that severity.

Alongside these, the module emits the variables the tasks depend on: organisation-specific values
that a STIG leaves for the implementing site to decide, and conditional values that vary by host.

Every organisation value reaches the role as a variable in `main_default_org.yml`, one per field
the task consumes, which the task interpolates rather than inlining. Answering a question the STIG
leaves open is therefore a one-line edit to that file, not a regeneration.

DISA leaves some of those values blank on purpose, and PowerStig ships them that way. Converting
a STIG whose org settings file still has an unanswered value **fails**, naming every one of them,
rather than producing a role that sets an empty value or silently drops the rule:

```powershell
New-AnsiblePlaybook -StigName WindowsServer-2022-MS
# The organization settings for 'WindowsServer-2022-MS' do not answer every value the role needs
# (2 unanswered).
#
#   V-63321  AccountPolicy   PolicyValue: left blank for the organization to decide
#   V-63323  UserRight       Identity: left blank for the organization to decide
```

A rule the org settings file has no entry for at all is reported separately, because that usually
means the file does not match the STIG version in hand rather than that anything needs filling in.

PowerStig's answered defaults assume a domain-joined host, so check them against yours rather than
accepting them. A rule the STIG fixes itself is already handled: its domain-only identities apply
only on a domain member (`docs/adr/0025`). An organization value is not, because the role uses
your answer as given. Server 2025 MS's V-278184, for one, defaults to `Enterprise Admins`,
`Domain Admins`, `Local account and member of Administrators group` and `Guests`. On a workgroup
host that fails with *Failed to translate the account 'Enterprise Admins'* and denies no one,
Guests included, so answer it there without the domain groups.

### Values the STIG cannot answer

Some values no org settings file feeds at all, because they name things on the target rather than
policy: an IIS Site STIG describes a hardened website, but only the implementing site knows which
websites and application pools it has. Those are declared in `main_default_org.yml` as empty lists
for you to fill in, one per role rather than one per rule, and every rule of the STIG that needs
one reads the same list:

| Variable | What it names |
| --- | --- |
| `<prefix>_websites` | the IIS sites the role hardens — MIME type, web configuration and SSL rules all loop over it |
| `<prefix>_webapppools` | the IIS application pools the role hardens |

An empty list is a no-op in Ansible rather than an error, so a role left with
`stig_iissite_10_0_websites: []` would report success having configured nothing. Each severity file
therefore opens with an `ansible.builtin.assert` per list, naming the variable and the file to set
it in; the guard is repeated in each file because `tasks/main.yml` imports them by tag, so
`--tags cat2` alone still asserts. An IIS **Server** role declares neither list, because its rules
configure the machine-wide configuration root rather than any site.

`-AllowIncompleteOrganizationValue` generates anyway, for iterating on a part-filled org settings
file. The unanswered values are declared blank in `main_default_org.yml` and each one gains an
`ansible.builtin.assert` in the role, so an unfilled value fails the play instead of quietly
configuring nothing. Those asserts are only generated for values that were unanswered at
generation time, and disappear when the role is regenerated against a filled-in file.
`Source/Roles/` holds the scaffolding as a [Plaster](https://github.com/PowerShell/Plaster)
template, which `New-AnsiblePlaybook` runs to lay out the role directories before writing anything
into them. `main_task.yml` becomes `tasks/main.yml`: it asserts the target OS, sets a Server Core
fact, and imports each severity file behind its own `cat1`/`cat2`/`cat3` tag.

Every variable in the role is named from a prefix derived from the STIG — `WindowsServer-2022-MS`
gives `stig_server_2022`, `WindowsClient-11` gives `stig_client_11`. An application STIG keeps its
whole sanitised name — `IISServer-10.0` gives `stig_iisserver_10_0`. A STIG covering every release
of its product contributes no release at all, so the `All` in its name is dropped:
`WindowsDefender-All` gives `stig_defender` and `FireFox-All` gives `stig_firefox`.
The scaffolding takes that prefix as the `VariablePrefix` plaster parameter, so the generated files
and the hand-written scaffolding always agree on the names.

The OS assertion in `tasks/main.yml` is derived the same way, matched against
`ansible_facts['distribution']`:

| STIG | asserts |
| --- | --- |
| `WindowsServer-2022-MS` | `Microsoft Windows Server 2022` |
| `WindowsServer-2012R2-DC` | `Microsoft Windows Server 2012 R2` |
| `WindowsClient-11` | `Microsoft Windows 11` |
| application STIGs (IIS, SQL Server, .NET) | `Microsoft Windows` |

Application STIGs are not tied to one Windows release, so they assert only that the host is
Windows.

## Supported rule types

Each PowerStig rule type is converted by its own task generator:

|                          |                 |                        |
| ------------------------ | --------------- | ---------------------- |
| AccountPolicy            | AuditPolicy     | AuditSetting           |
| IisLogging               | MimeType        | Permission             |
| Registry                 | RootCertificate | SecurityOption         |
| Service                  | SqlDatabase     | SqlLogin               |
| SqlProtocol              | SqlScriptQuery  | SqlServerConfiguration |
| SslSettings              | UserRight       | WebAppPool             |
| WebConfigurationProperty | WindowsFeature  |                        |

A rule type with no matching generator is skipped with a warning rather than failing the run, so
adding support for a new type means adding one `Build-Ansible<Type>Task` adapter, which supplies
the ansible module and the fields mapped into it. `ConvertTo-AnsibleTask` does the rest.

## Building

The module source lives in `Source/`, one function per file under `Public/` and `Private/`.
[ModuleBuilder](https://github.com/PoshCode/ModuleBuilder) combines them into a single `.psm1` in
`build/PowerStigConverter/<version>/` and fills in the exported functions. Tests are in `tests/`,
one file per function under test, and run against the built module, so what is tested is what
ships.

```powershell
git clone https://github.com/camusicjunkie/PowerStigConverter.git
cd PowerStigConverter

# First time: install the build dependencies into build/modules
./build.ps1 -ResolveDependency -Task Noop

# Build at 0.0.0 and run some or all of the tests, without coverage
./build.ps1 -Task QuickTest -TestPath ./tests/Get-PowerStigFile.Tests.ps1
./build.ps1 -Task QuickTest

# Lint, build at the GitVersion version, and run every test with coverage
./build.ps1

Import-Module ./build/PowerStigConverter/*/PowerStigConverter.psd1
```

| Task | What it does |
| --- | --- |
| `.` (default) | `Clean`, `Analyze`, `Build`, `Test` |
| `Analyze` | PSScriptAnalyzer over `Source/Public`, `Source/Private` and `prefix.ps1`; on PowerShell 7, also checks Windows PowerShell 5.1 can parse every script |
| `Build` | Builds at the version [GitVersion](https://gitversion.net) derives (needs `gitversion` on `PATH`) |
| `DevBuild` | Builds at `0.0.0`, no GitVersion needed |
| `Test` | Runs every test against the built module, with code coverage and NUnit results in `build/` |
| `QuickTest` | `DevBuild`, then the tests in `-TestPath` (or all of them), without coverage |
| `Defects` | `DevBuild`, then only the `KnownDefect` tests |
| `Publish` | Publishes the built module to the PowerShell Gallery, using `-NuGetApiKey` or `$env:NuGetApiKey` |

Tests read from hand-written STIG fixtures in `tests/fixtures/` rather than from downloaded
PowerStig data — so they are deterministic and run on a machine that has never run
`Copy-PowerStigFile`.

A test for a defect that has not been fixed yet should be tagged `KnownDefect`, which excludes
it from every task but `Defects`. There are none at present, so a clean run currently means what
it says. As a defect is fixed its test moves into the file for the function it belongs to and
loses the tag.

### Releasing

CI (`.github/workflows/ci.yml`) runs `Build` and `Test` on Windows PowerShell 5.1 and PowerShell 7,
and `Analyze` on 7, for every push and pull request.

To release, tag `main` with the version and push the tag:

```powershell
git tag v0.3.0
git push origin v0.3.0
```

`.github/workflows/release.yml` then builds, tests, checks that the tag matches the version
GitVersion derives, publishes to the PowerShell Gallery, and creates a GitHub release with
generated notes. Publishing needs a Gallery API key stored as the `NUGET_API_KEY` repository
secret.

## Authors and acknowledgment

John Steele

Built on the parsed STIG data published by the [PowerStig](https://github.com/microsoft/PowerStig/)
project at Microsoft.

## License

[MIT](LICENSE)
