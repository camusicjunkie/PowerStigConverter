# Wrap DISA's Linux Ansible content or regenerate it from SCAP? (issue #260)

Research for [#260](https://github.com/camusicjunkie/PowerStigConverter/issues/260), under the map
[#251](https://github.com/camusicjunkie/PowerStigConverter/issues/251). Run on 2026-12-08 against DISA's
October 2026 release, fetched with `0256-fetch-disa.py` (#256), with ansible-lint 26.11.1 and
ansible-core 2.22.1. No code under `Source/` or `tests/` was changed. The figures come from
[`0260-disa-ansible-roles.py`](0260-disa-ansible-roles.py), which reuses #259's OVAL reader.

## Answer

**Regenerate from SCAP, and use DISA's roles as a cross-check, not as the output.** Wrapping DISA's
roles would bring in three problems:

- They cover 46–70% of their STIGs. That is what DISA chose to automate, and it leaves out the
  disruptive changes.
- They can't pass the production lint profile the collection holds itself to.
- They follow a model of their own, separate from Windows.

SCAP gives a state a known writer can set for 316 of RHEL 9's 393 SCAP-checked rules. Those writers
cover config lines, audit rules, mount options, kernel arguments, sysctl, packages, units and file
modes. The other 77 become audit rules.

## Findings

### 1. DISA's roles are built like the converter's, but to a lower bar

| Role | Rules | Tasks | Shell or command | Fully qualified module names | Production lint findings |
| --- | --- | --- | --- | --- | --- |
| RHEL 9 V2R10 | 281 | 376 | 43 (11%) | 0 | 1,072 |
| Oracle Linux 9 V1R7 | 255 | 341 | 44 (12%) | 0 | 942 |
| Oracle Linux 8 V2R10 | 175 | 217 | 20 (9%) | 0 | 648 |
| Amazon Linux 2023 V1R5 | 130 | 170 | 30 (17%) | 0 | 486 |
| SLES 15 V2R9 | 110 | 159 | 11 (6%) | 0 | 457 |
| Ubuntu 24.04 V1R7 | 105 | 153 | 13 (8%) | 0 | 434 |
| Ubuntu 22.04 V2R10 | 90 | 128 | 10 (7%) | 0 | 379 |

- **Good:**
  - one `<role>_stigrule_<n>_Manage` toggle per rule, and every value a variable in
    `defaults/main.yml`, the converter's ADR 0003 design;
  - current with its STIG;
  - mostly `lineinfile`, `sysctl` and package and service modules;
  - a callback plugin (`stig_xml.py`) that writes results as XCCDF.
- **Short of the collection's bar:**
  - **The roles don't run on plain ansible-core.** They call `ini_file` and `sysctl` by short name.
    Those live in community.general and ansible.posix, and nothing declares them, so every role fails
    ansible-lint's syntax check (`syntax-check[unknown-module]`). The counts above are therefore a
    floor: ansible-lint skips most rules on a file that fails it.
  - **The variable names fail `var-naming`** (687 of RHEL 9's findings: `rhel9STIG_stigrule_…` is
    mixed case).
  - **No module name is fully qualified.**
  - **`site.yml` targets `localhost`**, built to run on the machine itself.
- **Organization values:** apart from the banner, which the STIG fixes, the defaults carry no
  DoD-specific site answers.

### 2. What DISA's roles leave out is the disruptive work, not organization values

SCAP checks 123 RHEL 9 rules that DISA's role doesn't touch. Only 4 of them name an organization
value. The rest are:

- separate file systems and mount options for `/tmp`, `/var`, `/var/log`, `/home`, `/dev/shm` and
  `/boot` (about 35), which mean `fstab` changes and reboots;
- owner, group and mode of system commands, libraries and audit tools (about 20), which are bulk
  file changes;
- kernel boot arguments (`vsyscall=none`, `page_poison=1`, `init_on_free=1`, `mitigations=auto`,
  `audit=1`, `audit_backlog_limit`);
- FIPS mode, crypto policy, PAM (`pwquality`, `faillock`, hashing rounds), and sudo and `su`;
- account checks (duplicate UIDs, interactive shells for system accounts, home directories);
- SSH ciphers and MACs, mail relaying, and audit log ownership.

These are the rules a site most needs help with, and wrapping DISA's role would never cover them.

### 3. SCAP's OVAL says what to set for most Linux rules

| STIG | SCAP checks | OVAL state is the desired state | Pattern or query: audit |
| --- | --- | --- | --- |
| RHEL 9 V2R10 | 393 of 445 | 316 | 77 |
| RHEL 10 V1R3 (SCAP V1R1) | 396 of 435 | 313 | 83 |
| Oracle Linux 9 V1R7 (SCAP V1R5) | 398 of 450 | 325 | 73 |
| Oracle Linux 8 V2R10 | 295 of 378 | 242 | 53 |
| Amazon Linux 2023 V1R5 (SCAP V1R3) | 169 of 187 | 134 | 35 |
| Ubuntu 24.04 V1R7 (SCAP V1R6) | 168 of 195 | 135 | 33 |
| Ubuntu 22.04 V2R10 (SCAP V2R8) | 161 of 191 | 128 | 33 |
| SLES 15 V2R9 | 127 of 220 | 113 | 14 |

Most Linux checks read a file (`textfilecontent54`) through a regular expression. The tests sort by
the writer they need. For RHEL 9:

| Writer | Tests | How the value is found |
| --- | --- | --- |
| Audit rule | 138 | OVAL's pattern accepts variants; the check text gives the exact `-a always,exit ...` line |
| Key and value | 64 | the pattern names the key (`space_left_action`) and the state holds the value |
| Config line | 47 | the pattern is a literal line once anchors and whitespace are removed |
| Mount option | 23 | `/etc/fstab`, by mount point |
| Kernel or boot argument | 14 | `GRUB_CMDLINE_LINUX` and the boot loader entries |
| INI section | 2 | a `[section]` block |
| Only a regular expression | 114 | audit, unless a writer is written for it |

Beside the file tests, the `sysctl` (33), `file` mode (73), `rpminfo` package, `partition` and
`systemdunitproperty` tests map straight to modules. The converter has generators for config lines
(`nxFileLine`) and services (`nxService`). Packages, sysctl, file modes and the rest would be new.

### 4. RHEL 9's 41 rules no DISA source covers

Sorted by hand from the check text, as #252 did for Windows:

- **Checkable, 37:**
  - pending security updates, GPG key fingerprints, `rpm -Va` hashes and permissions;
  - NX, removable-media mount options, disk encryption, sticky bits, unowned files, device labels;
  - firewalld's default zone, the time server (an organization value), dconf, USBGuard rules, umask and
    `PATH` in init files, home directories and their groups, SSH key passphrases;
  - the DoD CA in SSSD, certmap, AIDE installed, scheduled and configured;
  - the root mail alias, the FIPS crypto policy and the GNOME banner.

  Several of these can be enforced too, such as AIDE, `pam_faillock`, crypto policy and the banner.
- **Checkable against an organization list, 4:** V-257940 (the site's PPSM ports and services list),
  V-257950 (approved IPsec tunnels), V-258047 (temporary accounts), V-258058 (authorized accounts).
- **Documentary: none.**

## Implications for #251

- **Regenerate Linux from SCAP**, with the same model and writers as Windows. That model is a rule's
  setting kind, key, value and match semantics, as #258 described.
- **DISA's roles become a test oracle, as the GPO package is for Windows (#254).** Where both set a
  rule, their values should agree, and a quarterly import should stop on a difference.
- **Audit rules come from the check text, not from OVAL's pattern.** They are the largest Linux kind,
  and the check text states the exact line.
- **The disruptive kinds need a policy, not just a writer.** Mount options, kernel arguments and FIPS
  mode need a reboot or a rebuild. They suit Deferred (a recorded reason, audited until done) or the
  image build (Packer), not a routine run.
- **DSCv3 isn't a Linux output** (#258), so these writers are Ansible only.

## Sources

`U_RHEL_9_V2R10_STIG_Ansible.zip` and the Ansible content for Oracle Linux 8 and 9, Amazon Linux 2023,
Ubuntu 22.04 and 24.04 and SLES 15. Also each STIG's manual zip and SCAP 1.3 benchmark, as listed in
#256's note. All from `https://dl.dod.cyber.mil/wp-content/uploads/stigs/zip/`, fetched 2026-12-08.
