# How much of a current STIG does DISA's machine-readable content cover? (issue #252)

Research for [#252](https://github.com/camusicjunkie/PowerStigConverter/issues/252), under the map
[#251](https://github.com/camusicjunkie/PowerStigConverter/issues/251) (replace PowerStig as the
source of rules). Read on 2026-12-07 against DISA's October 2026 release. No code under `Source/` or
`tests/` was changed. The figures come from [`0252-coverage.py`](0252-coverage.py), which runs over
the downloads listed under Sources.

## Answer

**DISA's own content covers 79–91% of each STIG's rules, against PowerStig's 22–84% at its stale
revisions, and it ships the same quarter as the STIG.** The rest is not mostly procedural: of the 90
Windows rules no DISA source covers, PowerShell can check 63 outright and 20 more against a list the
organization supplies. Only 7 need a person (finding 4).

| STIG (October 2026) | Rules | GPO package | SCAP (OVAL) | DISA Ansible | DISA, any source | PowerStig 4.30.0 |
| --- | --- | --- | --- | --- | --- | --- |
| Windows Server 2025 V1R4 (MS and DC) | 291 | 175 (60%) | 226 (78%) | — | 230 (79%) | 212 (73%), from V1R1 |
| Windows 11 V2R11 | 257 | 197 (77%) | 219 (85%) | — | 228 (89%) | 216 (84%), from V2R7 |
| RHEL 9 V2R10 | 445 | — | 393 (88%) | 281 (63%) | 404 (91%) | 100 (22%), from V2R8 |

A rule counts for a source when the source names it (SCAP and Ansible, by rule ID) or sets what its
check text asks for (the GPO package, matched by registry path and value, user right, audit
subcategory or account-policy key). PowerStig's count is the rules it gives a structured type, not
Manual or Document, whose IDs are still in the current STIG.

| Rules covered only by | Server 2025 | Windows 11 | RHEL 9 |
| --- | --- | --- | --- |
| PowerStig, not DISA | 8 | 4 | 4 |
| DISA, not PowerStig | 26 | 16 | 308 |

## Findings

### 1. The sources and their currency

DISA publishes, beside each manual STIG zip (which holds only the XCCDF and PDFs):

| Source | File | Current with the STIG? |
| --- | --- | --- |
| GPO package (Windows and Windows applications) | `U_STIG_GPO_Package_October_2026.zip` (7 MB, 2026-10-16) | Yes: Server 2025 v1r4, Windows 11 v2r11, Server 2022 v2r11, Defender v2r10, Firefox v6r9, Edge v2r5, Chrome v2r11, Adobe v2r1, Firewall v2r2, M365 Apps |
| SCAP 1.3 benchmark (XCCDF and OVAL) | `U_<STIG>_V<n>R<n>_STIG_SCAP_1-3_Benchmark.zip` | Windows 11 V2R11 and RHEL 9 V2R10 yes. Server 2025's newest is **V1R2** against STIG V1R4 |
| Ansible content (RHEL) | `U_RHEL_9_V2R10_STIG_Ansible.zip` (2026-10-06) | Yes |

The GPO package still carries sunset content (IE11, Windows 10, Server 2012 R2, 2016 and 2019), so a
product's presence there says nothing about currency. The library's revision history does that
(`docs/research/0211-windows-10-stig-currency.md`).

### 2. The GPO package sets values, keyed by setting rather than by rule

Each product folder holds GPO backups with `registry.pol` (machine and user), `GptTmpl.inf`
(`[Privilege Rights]`, `[System Access]`, `[Registry Values]`) and `audit.csv`. None of them names a
rule ID, so a rule is tied to a setting through its check and fix text:

- **Registry:** `Registry Hive`, `Registry Path` and `Value Name` in the check text.
- **User right:** the Group Policy display name in the fix text (`"Access this computer from the network"`), mapped to its `Se*` key.
- **Audit:** `>> "Audit Credential Validation" with "Success"` in the fix text, matched to `audit.csv`'s subcategory.
- **Account policy:** the display name or the `secedit` key in the check text.

Of the rules whose text asks for such a setting, the GPO holds all but 13 (Server 2025) and 4
(Windows 11). The match checks that the GPO sets the key, not that its value agrees with the STIG.

### 3. SCAP's OVAL covers what Group Policy cannot set

The rules SCAP checks that the GPO does not set, by OVAL test type:

| OVAL test | Server 2025 | Windows 11 | What it checks |
| --- | --- | --- | --- |
| `registry` | 21 | 20 | registry values the GPO leaves out |
| `wmi57` | 15 | 12 | features, BitLocker, firmware and similar state |
| `fileeffectiverights53` | 8 | 3 | file and directory permissions |
| `textfilecontent54` | 7 | — | file contents |
| `auditeventpolicysubcategories` | 5 | 2 | audit policy |
| `service`, `passwordpolicy` | 3 | — | services, password policy |

OVAL states the desired value as a test, not as an action. Turning a `registry_state` into a task is
direct. A `wmi57` or `fileeffectiverights53` state needs a writer per test type, the way the
converter has a generator per PowerStig rule type.

### 4. What no DISA source covers

Server 2025: 61 rules. Windows 11: 29. RHEL 9: 41. PowerStig makes most of them Manual or Document
rules, but their check text mostly reads host state that a script can read too. Sorted by hand from
the check text (RHEL 9's 41 not yet sorted):

| | Server 2025 | Windows 11 |
| --- | --- | --- |
| **Checkable:** host state decides pass or fail, at most with an organization value of the usual kind (an NTP server, an exclusion list) | 39 | 24 |
| **Checkable against an organization list:** a script gathers the evidence; who or what is authorized decides | 15 | 5 |
| **Documentary:** no host state answers it | 7 | 0 |

- **Checkable**, Server 2025: V-277982 (newest update older than 30 days), V-277986, V-277992, V-277995, V-277998 to V-278005, V-278008, V-278012, V-278017, V-278027 to V-278032, V-278139 to V-278144, V-278146 to V-278153, V-278159, V-278160, V-278162, V-278176.
- **Checkable**, Windows 11: V-253256, V-253257, V-253262, V-253264, V-253266, V-253267, V-253272 to V-253274, V-253276, V-253280, V-253281, V-253290, V-253291, V-253293, V-253296, V-253351, V-253431, V-253476, V-257592, V-268317, V-268318, V-288475, V-288812.
- **Against an organization list**, Server 2025: V-277983 (hardware), V-277987, V-277988, V-277990, V-277996, V-278007, V-278009, V-278011, V-278013, V-278014, V-278042, V-278132, V-278161, V-278177, V-289259. Windows 11: V-253269, V-253270, V-253271, V-253282, V-253294 (group members, inbound rule scopes).
- **Documentary**, Server 2025: V-277985 (separate admin accounts), V-277989, V-277991, V-278006, V-278010, V-278041, V-278145.

Many of the checkable rules can be enforced as well (permissions, accounts, audit SACLs); the rest
(firmware mode, Secure Boot, the servicing level) can only be audited. An audit task that reports a
finding still beats a Manual rule a person has to open, and it fits both targets: an Ansible task
that only asserts, and a DSCv3 resource that implements `test` without `set`. PowerStig's 12
structured rules here (the permission and device rules, marked as checkable above) are a small part
of what a new project would write by hand.

### 5. RHEL: DISA's Ansible content is a near-finished role

`rhel9STIG-ansible.zip` holds a role whose 376 tasks mark each rule with `# R-<number>`
(281 distinct rules). Every rule has a `rhel9STIG_stigrule_<number>_Manage` toggle, and every value
is a variable in `defaults/main.yml`. That is the converter's own design (ADR 0003, per-rule
toggles), current with the STIG, for nearly three times the converter's Linux coverage.

## Implications for #251

- **Windows:** a source that is current every quarter exists. It is the GPO package for setting
  values, with SCAP's OVAL states for the registry, WMI, file-rights and service checks Group
  Policy can't express, and the XCCDF for identity, severity and text.
- **RHEL:** DISA's Ansible content already is the Ansible output. The open question is whether a new
  project wraps it or regenerates it from SCAP, and what it emits for DSCv3, which targets Linux
  too.
- **Beyond DISA's content:** most rules it leaves out are still checkable by script. A new project
  needs an audit-only rule kind beside the enforcing ones, and organization lists (authorized
  administrators, required features) beside organization values.
- **Organization values:** the GPO package bakes in DoD's answers (banner text, account names, the
  groups for a user right), where PowerStig marks values left to the organization. How a new
  project keeps ADR 0001–0004's guarantee that no organization value is silently assumed is an
  open decision.
- **Not measured here:** whether GPO values agree with the XCCDF; the Windows applications (IIS and
  SQL Server, whose STIGs DISA now names by date, have no GPO); and DSCv3's resource coverage.

## Sources

All from `https://dl.dod.cyber.mil/wp-content/uploads/stigs/zip/`, read 2026-12-07:

1. `U_SRG-STIG_Library_October_2026.zip` (Last-Modified 2026-10-26): member list via range
   requests, and `_SRG-STIG_Library_Revision_History.pdf` (30 September 2026).
2. `U_MS_Windows_Server_2025_V1R4_STIG.zip`, `U_MS_Windows_11_V2R11_STIG.zip`,
   `U_RHEL_9_V2R10_STIG.zip`: the manual XCCDF of each.
3. `U_STIG_GPO_Package_October_2026.zip`.
4. `U_MS_Windows_Server_2025_V1R2_STIG_SCAP_1-3_Benchmark.zip`,
   `U_MS_Windows_11_V2R11_STIG_SCAP_1-3_Benchmark.zip`, `U_RHEL_9_V2R10_STIG_SCAP_1-3_Benchmark.zip`.
5. `U_RHEL_9_V2R10_STIG_Ansible.zip`: `rhel9STIG-ansible.zip`, `roles/rhel9STIG/tasks/main.yml`.
6. PowerStig `4.30.0-PSGallery` (`dev` @ `efa8aec`), `source/StigData/Processed`:
   `WindowsServer-2025-DC-1.1.xml`, `WindowsServer-2025-MS-1.1.xml`, `WindowsClient-11-2.7.xml`,
   `RHEL-9-2.8.xml`.
