# Fetch each quarter's DISA content without fixed file names (issue #256)

Research for [#256](https://github.com/camusicjunkie/PowerStigConverter/issues/256), under the map
[#251](https://github.com/camusicjunkie/PowerStigConverter/issues/251). Run on 2026-12-08 against DISA's
October 2026 release. No code under `Source/` or `tests/` was changed.

## Answer

**Yes.** [`0256-fetch-disa.py`](0256-fetch-disa.py) fetches the newest quarter with no STIG or file
name written into it, and [`0252-coverage.py`](0252-coverage.py) and
[`0254-value-agreement.py`](0254-value-agreement.py) then measure what it fetched with no edits:

```sh
python3 -I 0256-fetch-disa.py <out>                      # newest quarter into <out>/<Month>_<Year>
python3 -I 0252-coverage.py <out>/<Month>_<Year> <PowerStig Processed dir>
python3 -I 0254-value-agreement.py <out>/<Month>_<Year>
```

On October 2026 it fetched 22 STIGs in 53 MB, not the 376 MB library. The figures for Server
2025, Windows 11 and RHEL 9 match #252 and #254 exactly.

## Findings

### 1. DISA publishes no listing a script can read

- cyber.mil's downloads page is a Salesforce site that loads its file list with JavaScript.
- `dl.dod.cyber.mil` refuses a directory listing (403).
- The WordPress media API redirects to a DoD login.

So each name is derived from what DISA does publish:

| Source | How its name is found |
| --- | --- |
| SRG-STIG library | `U_SRG-STIG_Library_<Month>_<Year>.zip`, trying months back from today |
| Manual STIGs | the library's member list, read with range requests; each STIG is taken out of the library the same way |
| GPO package | `U_STIG_GPO_Package_<Month>_<Year>.zip`, for the library's month and year |
| SCAP benchmarks, Ansible content | `<STIG>_V<n>R<r>_STIG_SCAP_1-3_Benchmark.zip` and `..._STIG_Ansible.zip`, trying `r` from the STIG's release down |

By default it fetches a STIG that has SCAP or Ansible content, or whose version and a product word
match a GPO package folder (`DoD Mozilla Firefox v6r9`). That test only decides what to download.
`0252-coverage.py` pairs every source with its STIG by content: benchmark IDs, settings, rule IDs.
`--all` fetches every manual STIG, and `--match` fetches the ones matching a pattern.

### 2. What DISA publishes beside each STIG, October 2026

| STIG | Rules | GPO package | SCAP | DISA Ansible | DISA, any source | PowerStig 4.30.0 |
| --- | --- | --- | --- | --- | --- | --- |
| Windows Server 2025 V1R4 | 291 | 60% | 78% (V1R2) | — | 79% | 73% |
| Windows Server 2022 V2R11 | 277 | 68% | 78% | — | 79% | 79% |
| Windows 11 V2R11 | 257 | 77% | 85% | — | 89% | 84% |
| Defender Antivirus V2R10 | 67 | 55% | 100% | — | 100% | 100% |
| Defender Firewall V2R2 | 21 | 95% | — | — | 95% | 95% |
| Office 365 ProPlus V3R5 | 139 | 53% (folder v3r4) | 99% | — | 99% | 91% |
| Edge V2R5 | 61 | not paired | 89% | — | 89% | 92% |
| Chrome V2R11 | 46 | 78% | 78% | — | 93% | 98% |
| Firefox V6R9 | 33 | not paired | — | — | 0% | 76% |
| Adobe Acrobat Pro DC V2R1 | 23 | 96% | 96% | — | 96% | 96% |
| Adobe Acrobat Reader DC V2R1 | 26 | 96% | — | — | 96% | 96% |
| RHEL 9 V2R10 | 445 | — | 88% | 63% | 91% | 22% |
| RHEL 10 V1R3 | 435 | — | 91% (V1R1) | — | 91% | — |
| Oracle Linux 9 V1R7 | 450 | — | 88% (V1R5) | 57% | 91% | 20% |
| Oracle Linux 8 V2R10 | 378 | — | 78% | 46% | 83% | 32% |
| Amazon Linux 2023 V1R5 | 187 | — | 90% (V1R3) | 70% | 91% | — |
| Ubuntu 24.04 V1R7 | 195 | — | 86% (V1R6) | 54% | 89% | — |
| Ubuntu 22.04 V2R10 | 191 | — | 84% (V2R8) | 47% | 87% | — |
| SLES 15 V2R9 | 220 | — | 58% | 50% | 67% | — |
| TOSS 4 V2R7 | 226 | — | 82% | — | 82% | — |
| Kubernetes V2R6 | 92 | — | 66% (V2R5) | — | 66% | — |
| Solaris 11 SPARC V3R7 | 215 | — | 31% (V3R6) | — | 31% | — |

A SCAP version in brackets is a benchmark behind its STIG: 8 of the 19 benchmarks lag. DISA
publishes Ansible content for 7 Linux STIGs, each current with its STIG.

PowerStig keeps up better on the Windows applications. Its Chrome, Edge, Office, Adobe and Firewall
data are at DISA's current revision. Defender (2.8 against V2R10) and Firefox (6.7 against V6R9)
lag. The lag shown in #251 is mostly in the operating systems and Linux.

### 3. Server 2022's GPO values agree

`0254-value-agreement.py` now runs on every STIG with a GPO folder. Server 2022 V2R11: 181 of 188
values agree, and the other 7 are the same placeholders as Windows 11 (`X_Admin`, `Visitor`,
`ADD YOUR ...`). The two DC GPO defects in #254 are Server 2025's alone.

For the Windows application STIGs it compares nothing yet: their check text gives values in prose,
not `Registry Hive:` blocks. Pairing them with their GPO folder works (finding 4).

### 4. What the readers learned for the new quarter's STIGs

Running on 22 STIGs instead of 3 exposed three cases, now handled:

- **Application STIGs write registry keys in prose:**
  - `HKLM\Software\Policies\Google\Chrome\` followed by "the X value name";
  - `HKCU\...\access\security` followed by "the value X is";
  - keys with spaces, such as `...\Windows Defender`.
  The readers try these only for rules without a `Registry Hive:` block, so the Windows OS figures
  did not change.
- **Server 2022's wording:**
  - "this is a finding." ends in a period, not a colon;
  - SID lists read `S-1-5-32-544 (Administrators)`;
  - "this is NA" stands for "not applicable".
- **A role may cover under half its STIG** (Oracle Linux 8: 46%). DISA's Ansible role is now paired by
  how much of the role belongs to the STIG, as PowerStig files already were.

### 5. Gaps

- **Firefox and Edge state settings as browser policy names** (`SSLVersionMin` under
  `about:policies`), not registry paths, so their GPO folders don't pair. The GPO package's own
  `ADMX Templates` map policy names to registry keys; reading them would close this.
- **Names outside the patterns are invisible.** With no listing, a SCAP benchmark under another
  name, an older major version or a `SCAP_1-2` file would be missed. The October run found one for
  every Windows OS and Linux STIG with a GPO folder or Ansible content, so none is known to be missed.
- **Office's GPO folder is v3r4 against STIG V3R5.** The GPO package can lag a STIG too. It pairs
  by content regardless.

## Implications for #251

- **The measurements can rerun every quarter** with one command each, so a new project's import can
  fail on a difference the quarter it appears (#254).
- **Linux has a wider DISA source than #252 showed.** Ansible content exists for RHEL 9, Oracle Linux
  8 and 9, Amazon Linux 2023, Ubuntu 22.04 and 24.04 and SLES 15. SCAP covers more of each STIG, so
  "wrap or regenerate" (still open) applies to seven products, not one.
- **The Windows applications are a separate case.** PowerStig is current on them, and their check
  text uses policy names, so their source needs the ADMX mapping before it can replace PowerStig.

## Sources

All from `https://dl.dod.cyber.mil/wp-content/uploads/stigs/zip/`, read 2026-12-08:
`U_SRG-STIG_Library_October_2026.zip` (Last-Modified 2026-10-26), `U_STIG_GPO_Package_October_2026.zip`,
and the SCAP and Ansible files listed in the table, as the fetch's `manifest.json` records them.
PowerStig `4.30.0-PSGallery`, `source/StigData/Processed`.
