# Do the GPO package's values agree with the STIG? (issue #254)

Research for [#254](https://github.com/camusicjunkie/PowerStigConverter/issues/254), under the map
[#251](https://github.com/camusicjunkie/PowerStigConverter/issues/251). Read on 2026-12-07 against
DISA's October 2026 release, the same downloads as
[`0252-disa-machine-readable-coverage.md`](0252-disa-machine-readable-coverage.md). No code under
`Source/` or `tests/` was changed. The figures come from
[`0254-value-agreement.py`](0254-value-agreement.py), which reuses `0252-coverage.py`'s readers.

## Answer

**Almost every value agrees, but the package carries placeholders and two defects on the Server 2025
DC GPO, one of them CAT I.** The GPO package can be the source of values only with a check against
the STIG on every import, and with its placeholders treated as unanswered.

| STIG (October 2026) | Rules with a value the GPO sets | Agree | Placeholder | Differ |
| --- | --- | --- | --- | --- |
| Windows Server 2025 V1R4 (MS and DC GPOs) | 174 | 169 | 2 | 3 |
| Windows 11 V2R11 | 192 | 185 | 7 | 0 |

By kind, Server 2025 then Windows 11: registry values 84 and 114 agree, user rights 38 and 23,
audit subcategories 38 and 41, account policies 9 and 7. A rule counts once per kind, under its
worst setting.

## Findings

### 1. Two Server 2025 DC GPO defects

Both are in `DoD WinSvr 2025 DC STIG Comp v1r4`. The MS GPO has the correct values, and DISA's own
SCAP benchmark rejects the first one.

| Rule | STIG | DC GPO |
| --- | --- | --- |
| V-278121 (CAT I), Always install with elevated privileges | `AlwaysInstallElevated` = 0 (Disabled) | **Enabled** (1) |
| V-278087, Hardened UNC Paths | `\\*\NETLOGON` and `\\*\SYSVOL` = `RequireMutualAuthentication=1, RequireIntegrity=1` | `Value: RequireMutualAuthentication=1, RequireIntegrity=1`: the label is part of the value |

Importing the DC GPO as shipped turns on a CAT I finding. With a `Value: ` prefix, the first flag's
name is no longer `RequireMutualAuthentication`, so Windows may not require mutual authentication on
those paths.

### 2. Placeholders

| Where | Value | Rules |
| --- | --- | --- |
| Every Windows GPO, `GptTmpl.inf` | `NewAdministratorName = "X_Admin"`, `NewGuestName = "Visitor"` | Server 2025 V-278197, V-278198; Windows 11 V-253435, V-253436 |
| Windows 11 GPO, the five deny-logon user rights | `ADD YOUR DOMAIN ADMINS`, `ADD YOUR ENTERPRISE ADMINS` | V-253491 to V-253495 |

The renames satisfy the check ("not the default name") but are the same in every package, which is a
guessable name. The Windows 11 deny rights name groups that do not exist. The Server 2025 GPOs use
the real group names (`Enterprise Admins`, `Domain Admins`), which resolve only on a domain member
(ADR 0025).

### 3. A value the STIG gives as an example

V-278106 (Server 2025 Security log size) says its value, 5,120,000 KB, is "an example" of one
week's records. The GPO sets 196,608 KB, and SCAP's OVAL state rejects that. Windows 11's GPO sets
the example value. This is an organization value, so neither GPO value is wrong by the STIG's text.

### 4. SCAP agrees with the GPO everywhere else

For every other registry value the GPO sets and SCAP checks, the OVAL state accepts the GPO's
value. Server 2025's SCAP is V1R2 against STIG V1R4, so that agreement covers the older text.

### 5. Errors in the other sources

- The Windows 11 check text for V-253338 gives `0x49960800 (5120000)`. The hex is 1,234,569,216,
  not 5,120,000. The script reads the decimal.
- `Known Issues.txt` still says Windows 11 V-253303 (minimum password length) is set to 14 against
  a STIG requirement of 15. The V2R11 STIG asks for 14, so the note is out of date.

## Implications for #251

- **The GPO package can be the source of Windows values, with a check:** on each quarterly import,
  compare every GPO value with the STIG (check text, and OVAL where SCAP is current) and stop on a
  difference. That check found both defects above.
- **Placeholders are unanswered settings:** `X_Admin`, `Visitor` and `ADD YOUR ...` have to be
  detected and treated as values the site must answer (ADR 0001), not as DoD's answers.
- **The source differs by role:** Server 2025 ships separate MS and DC GPOs with different values.
  A rule's scope (DC, MS or both) has to come from its check text, as the script does.
- **Report the two DC defects to DISA:** they are in the current package.

## Sources

The downloads in `0252-disa-machine-readable-coverage.md`, Sources 2 to 4:
`U_MS_Windows_Server_2025_V1R4_STIG.zip`, `U_MS_Windows_11_V2R11_STIG.zip`,
`U_STIG_GPO_Package_October_2026.zip` (with its `Known Issues.txt` and each GPO's `gpreport.xml`),
and the Server 2025 V1R2 and Windows 11 V2R11 SCAP 1.3 benchmarks.
