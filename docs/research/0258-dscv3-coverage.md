# What can DSCv3 configure for the settings a STIG asks for? (issue #258)

Research for [#258](https://github.com/camusicjunkie/PowerStigConverter/issues/258), under the map
[#251](https://github.com/camusicjunkie/PowerStigConverter/issues/251). Read on 2026-12-08 against
[PowerShell/DSC](https://github.com/PowerShell/DSC) v3.3.0 (latest, 2026-09-17) and v3.4.0-preview.4
(2026-12-01). No code under `Source/` or `tests/` was changed.
[`0258-dscv3-resources.ps1`](0258-dscv3-resources.ps1) lists a release's resources from their manifests.

## Answer

**On Windows, DSCv3 covers almost every setting kind a STIG asks for, but only once 3.4 ships.**
User rights, audit policy and file permissions arrive in 3.4, now in preview. Account policy and the
`[System Access]` security options have no native resource yet. Windows PowerShell's classic
SecurityPolicyDsc fills that gap through an adapter. Audit-only rules need nothing new, because DSC
can test any resource.

**On Linux, DSCv3 can't do a STIG.** It has `apt`, file content and `sshd_config`, and nothing for
dnf or yum, systemd, sysctl, PAM, SELinux or audit rules. Ansible stays the only Linux output.

## Findings

### 1. Resource per setting kind

Rules are counted from the check text of Server 2025 V1R4 and Windows 11 V2R11 (#252), with SCAP's
OVAL test types for what the GPO package doesn't set.

| Setting kind | Rules (2025 / 11) | DSCv3 native | Through an adapter | Ansible |
| --- | --- | --- | --- | --- |
| Registry value | 94 / 116, +21 / 20 from OVAL | `Microsoft.Windows/Registry`, `RegistryList` (3.3) | — | `ansible.windows.win_regedit` |
| Policy from an ADMX template (Chrome, Edge, Firefox) | the application STIGs | `Microsoft.Adapter/GroupPolicyTemplate` (3.3) | — | `win_regedit`, with the key from the ADMX |
| User right | 38 / 28 | `Microsoft.Windows/UserRightsAssignment` (3.4 preview) | SecurityPolicyDsc `UserRightsAssignment` | `ansible.windows.win_user_right` |
| Audit subcategory | 38 / 42, +5 / 2 | `Microsoft.Windows/AuditPolicy`, `AuditPolicyList` (3.4 preview) | AuditPolicyDsc | `community.windows.win_audit_policy_system` |
| Account policy, `[System Access]` (lockout, password, renames, guest) | 18 / 15 | none, planned | SecurityPolicyDsc `AccountPolicy`, `SecurityOption` | `community.windows.win_security_policy` |
| Service | 2 / 0 from OVAL | `Microsoft.Windows/Service` (3.3) | — | `ansible.windows.win_service` |
| Windows feature, optional feature | in prose and `wmi57` | `WindowsFeatureList`, `OptionalFeatureList` (3.3) | — | `ansible.windows.win_feature`, `win_optional_feature` |
| File and folder permissions | 8 / 3 from OVAL, plus PowerStig's permission rules | `Microsoft.Windows.Filesystem/AccessControlList` (3.4 preview) | AccessControlDsc | `ansible.windows.win_acl` |
| Registry key permissions (V-278001, V-253431) | 1 / 1 | none | AccessControlDsc | `ansible.windows.win_acl` |
| File content | 7 / 0 from OVAL | `Microsoft.Filesystem.File/Content` (3.3) | — | `community.windows.win_lineinfile` |
| Firewall rules | Firewall STIG | `Microsoft.Windows/FirewallRuleList` (3.3) | — | `community.windows.win_firewall_rule` |
| WMI state (BitLocker, Secure Boot, firmware) | 15 / 12 from OVAL | `Microsoft.Windows/WMI` adapter (3.3) | — | `ansible.windows.win_powershell` |

The WMI rows are mostly state that can't be set by writing a property, such as firmware mode,
Secure Boot or BitLocker status. Whether OVAL's states can drive them is #259's question.

### 2. The new native resources do things the classic ones did through `secedit`

`UserRightsAssignment` was [merged](https://github.com/PowerShell/DSC/pull/1759) on 2026-11-10.

- **No `secedit`:** it calls the LSA account-rights APIs instead of exporting and re-importing
  `secedit` templates.
- **Holders are compared by SID:** `Administrators`, `BUILTIN\Administrators` and `S-1-5-32-544` are
  the same holder.
- **`setAction` covers the STIG's three list forms:**
  - `replace`, for "only these" and, with an empty list, for "none";
  - `add`, for "at least these", the deny rights;
  - `remove`.
  These are the same forms `0254-value-agreement.py` parses, and `win_user_right`'s `action: set|add|remove`
  matches them.
- **Planned:** the PR adds a `windows_security_policy` crate that "will also host the later
  `AccountPolicy`, `SecurityOption` and `SecurityTemplate` types". They aren't written yet.

### 3. Audit-only rules cost nothing extra

- **Every resource can be tested.** Where a resource has no `test` operation, DSC runs `get` and
  compares the result with the desired state
  ([capabilities](https://github.com/PowerShell/DSC/blob/main/docs/concepts/resources/capabilities.md)).
  So `dsc config test` audits any configuration document without changing the machine.
- **A rule that only checks** fits `Microsoft.DSC/Assertion` (a group that fails when its members
  are out of desired state), or `Microsoft.DSC.Transitional/PowerShellScript` with a `get` and `test`
  script.
- **The Ansible equivalent** is a `win_powershell` task with `changed_when: false` and an `assert`,
  or check mode.

The 63 checkable rules from #252 (finding 4) fit both forms.

### 4. Group Policy template adapter: the ADMX bridge

`Microsoft.Adapter/GroupPolicyTemplate` (3.3) reads `%SystemRoot%\PolicyDefinitions\*.admx`. It
exposes each policy as a resource named `GPO.<category>/<policy>`, with the policy's settings as
properties, and writes the registry values behind it.

This is the mapping #256 found missing. Firefox and Edge name settings by policy (`SSLVersionMin`),
and the GPO package ships those products' ADMX files under `ADMX Templates`. With those files in
`PolicyDefinitions`, a rule names its policy, and DSC resolves the key. Ansible has no equivalent,
so an Ansible output still needs the policy-to-key map, read from the same ADMX files.

### 5. One model, two outputs

What a rule has to carry for both a configuration document and an Ansible task:

| The rule carries | DSCv3 | Ansible |
| --- | --- | --- |
| Setting kind and key (registry path and value name, right, subcategory, policy, service) | the resource type and its key properties | the module and its key parameters |
| Desired value and how it's matched: exact, at least, at most, one of, a list to include, only these, none | the desired state. `setAction` covers the list forms. A range needs an assertion beside the set, because `test` compares exactly. | module parameters, plus an `assert` for ranges |
| Organization value, with its source (DoD, Site or Deferred) | a configuration `parameters` entry, `[parameters('...')]` | a role variable in `defaults/` |
| Deferred, or audit-only | left out of the set document, kept in the test document | the task runs in check mode or as an assert |
| Scope (DC, member server, client) and severity | separate documents, or `Microsoft.DSC/Group` per scope | `when` conditions and severity toggles, as today |

The awkward row is **ranges**. A STIG often accepts a range ("900 or less, excluding 0"):
- A set writes one value.
- DSC's test, and Ansible's idempotence check, compare against that one value, so a stricter value
  that is still compliant shows as drift.

The model has to keep the range, so the audit output checks the range while the enforcing output
writes a value inside it.

## Implications for #251

- **DSCv3 is a Windows output only.** The model is shared, but on Linux it produces only Ansible.
- **Target DSC 3.4.** Building on 3.3 means adapting SecurityPolicyDsc and AuditPolicyDsc for the
  two largest kinds after the registry, user rights and audit policy. That needs Windows PowerShell
  on every target. 3.4 makes both native. Account policy stays on an adapter until DSC adds it.
- **The Group Policy template adapter closes #256's ADMX gap** for DSC. Ansible needs the
  same ADMX files parsed to find keys.
- **The model needs match semantics, not only values:** exact, range, one of, include, only, none.
  #254's parser already reads these from the check text.

## Sources

- [PowerShell/DSC](https://github.com/PowerShell/DSC) at tags `v3.3.0` and `v3.4.0-preview.4`: the
  resource and adapter manifests (`0258-dscv3-resources.ps1`), and the reference docs for
  UserRightsAssignment, AuditPolicy and Service.
- [PR #1759](https://github.com/PowerShell/DSC/pull/1759), merged 2026-11-10, and
  [issue #1755](https://github.com/PowerShell/DSC/issues/1755).
- [docs/concepts/resources/capabilities.md](https://github.com/PowerShell/DSC/blob/main/docs/concepts/resources/capabilities.md): synthetic test.
- [Announcing DSC v3.3.0](https://devblogs.microsoft.com/powershell/announcing-dsc-v3-3-0/).
