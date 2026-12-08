# Can SCAP's OVAL states serve as desired state? (issue #259)

Research for [#259](https://github.com/camusicjunkie/PowerStigConverter/issues/259), under the map
[#251](https://github.com/camusicjunkie/PowerStigConverter/issues/251). Run on 2026-12-08 against DISA's
October 2026 release, fetched with `0256-fetch-disa.py` (#256). No code under `Source/` or `tests/`
was changed. The figures come from [`0259-oval-desired-state.py`](0259-oval-desired-state.py).

## Answer

**Yes, for all but a handful of rules.** But for over half of them OVAL says *what* the state must
be, not *how* to write it. For the rules SCAP checks that the GPO package doesn't set:

| STIG | Rules | OVAL state is the desired state | Needs a writer for its kind | State only: audit |
| --- | --- | --- | --- | --- |
| Windows Server 2025 V1R4 (SCAP V1R2) | 55 | 24 | 29 | 2 |
| Windows Server 2022 V2R11 | 32 | 9 | 21 | 2 |
| Windows 11 V2R11 | 31 | 11 | 15 | 5 |

- **OVAL state is the desired state:** registry values, audit subcategories, password policy and
  services, where the state's value, range or set of allowed values maps straight onto a resource's
  properties.
- **Needs a writer for its kind:** OVAL reads the state through WMI, a pattern or a filtered set,
  but the state is something a known resource sets. Each writer covers a whole kind, not one rule.
- **State only:** TPM, BitLocker protection, NTFS volumes and smart-card readers. Nothing can write
  these, so they stay audit rules.

## Findings

### 1. How each test was read

- **Which tests:** a rule's own OVAL criteria. The definitions it extends say where the rule applies
  (domain role, edition, installed product) and are left out. One applicability test sits inside a
  rule's own criteria: V-253394 checks the domain role. It is counted under "state only" on
  Windows 11 but isn't a setting.
- **Sorted by state:** each test by what its state gives:

| State | Meaning | Example |
| --- | --- | --- |
| exact | one value | `credential_validation = AUDIT_SUCCESS` |
| range | a bound or two | `max_passwd_age <= 15552000 and > 0` |
| one of | allowed values (state operator OR) | audit `AUDIT_SUCCESS` or `AUDIT_SUCCESS_FAILURE` |
| absent | must not exist (`none_exist`, negated) | a service, a file right |
| exists | must exist, value unstated | a certificate in a store |
| pattern | a regular expression | an `sshd_config` line, an event log path |
| query | a WMI query's result | `SELECT startmode FROM Win32_Service WHERE name='fax'` |

A rule is as settable as its least settable test.

### 2. The writers the remaining rules need

| Writer | Server 2025 | Server 2022 | Windows 11 | What OVAL reads |
| --- | --- | --- | --- | --- |
| File permissions | 8 | 5 | 3 | `fileeffectiverights53`: a trustee's rights on a path, to grant or remove |
| Kerberos or account policy | 5 | 5 | — | `RSOP_SecuritySetting*` through WMI (`MaxTicketAge`, `MaxClockSkew`) |
| `sshd_config` line | 5 | — | — | `textfilecontent54` patterns on `C:\ProgramData\ssh\sshd_config` |
| Service | 4 | 4 | 2 | `Win32_Service` start mode through WMI |
| Windows feature | 4 | 4 | 6 | `win32_optionalfeature`, `Win32_ServerFeature` |
| Event log file location | 3 | 3 | 3 | the log's `File` value, which the permission check depends on |
| Certificate store | 3 | 3 | 4 | DoD root and cross certificates, by thumbprint |

Every one has a resource in #258's table: `win_acl` and AccessControlList, `win_security_policy`
and SecurityPolicyDsc, DSC's `sshd_config`, `Service`, `WindowsFeatureList` and
`OptionalFeatureList`. The certificate store is the exception. OVAL names the certificates, but the
certificate files come from DoD (InstallRoot), as #251's organization-values review found.

### 3. Where OVAL's form helps the model

- **"One of" and ranges come explicit:** an audit subcategory's allowed `AUDIT_SUCCESS` or
  `AUDIT_SUCCESS_FAILURE`, and a maximum password age's `<= 15552000 and > 0` seconds. These are the
  match semantics #258 says the model must carry. OVAL states them as data; the check text states
  them as prose.
- **Exact values match the GPO:** where the GPO sets the same key, `0254-value-agreement.py` found
  OVAL accepting the GPO value in every case but three (#254): the two Server 2025 DC defects, and
  V-278106's log size, which the STIG gives only as an example.

### 4. Applicability is in OVAL too

The definitions a rule extends say when it applies:
- the domain role (`Win32_ComputerSystem.DomainRole`);
- the edition (`EditionId`);
- whether a product is installed.

A new project could take a rule's scope (DC, member server, standalone, LTSC) from these rather than
from its check text. `0254-value-agreement.py` reads scope from the check text's opening sentence,
which needed new wording for each STIG.

## Implications for #251

- **On Windows, OVAL can be the source for what the GPO package can't set.** About half of those
  rules map directly. The rest need a writer per kind, about seven writers, all with existing
  resources on both outputs (#258).
- **Only a few rules stay audit-only:** TPM, BitLocker, NTFS and smart cards, 2 to 5 per STIG. They
  fit the audit-only rule kind from #252.
- **Certificates need content from outside DISA's STIG content.** OVAL says which certificates must
  be present, and DoD's InstallRoot provides them. That is a Site or DoD source in the
  organization-values model.
- **Scope can come from OVAL's applicability definitions** instead of parsed prose.

## Sources

`U_MS_Windows_Server_2025_V1R2_STIG_SCAP_1-3_Benchmark.zip`,
`U_MS_Windows_Server_2022_V2R11_STIG_SCAP_1-3_Benchmark.zip` and
`U_MS_Windows_11_V2R11_STIG_SCAP_1-3_Benchmark.zip`, with the matching manual STIGs and
`U_STIG_GPO_Package_October_2026.zip`, all from `https://dl.dod.cyber.mil/wp-content/uploads/stigs/zip/`,
fetched 2026-12-08.
