# PowerStigConverter

Converts Microsoft PowerStig's processed STIG XML into Ansible roles. The domain is the
translation between two vocabularies: DISA's STIG rules as PowerStig models them, and the
tasks, variables and toggles an Ansible role is made of.

## Language

### STIG data

**STIG name**:
PowerStig's name for a STIG without its revision, the name its processed file starts with:
`WindowsServer-2022-MS`. A product (`WindowsServer`), an optional release (`2022`) and an
optional variant (`MS`, `DC`, `Instance`, `All`). What `-StigName` takes, matched exactly.
_Avoid_: STIG id (that is the XML's `stigid`), STIG file

**Revision**:
The version a processed STIG file ends with (`2.8` in `WindowsServer-2022-MS-2.8.xml`).
Conversion uses the newest present; corrections are keyed by the file name it completes.
_Avoid_: version (DISA's V/R numbering), release

**STIG profile**:
What the converter derives from a STIG's name, revision and `stigid`: its target (OS family and
major version, domain controller, member server or client, IIS server or site) and its naming
(variable prefix, role name, OS assertion).
_Avoid_: target, host, identity (the host is the machine a role runs on)

**STIG rule**:
One hardening requirement from a DISA STIG, as PowerStig has processed it into XML. Carries an
id (`V-254343`), a severity, a rule type, and the properties that type needs.
_Avoid_: check, control, finding, setting

**Rule type**:
The family a STIG rule belongs to — `Registry`, `SecurityOption`, `UserRight`, `Service`,
`AccountPolicy`, `IisLogging`, `RootCertificate` and the rest. Determines which task generator
handles it and which organization value fields it needs.
_Avoid_: resource, category, DSC type

**Ensure**:
Whether the thing a STIG rule names must exist or must not — `Present` or `Absent`. It is the
rule's direction, not its data: an `Absent` rule has nothing to write, only something to remove.
Most rule types carry it; a rule may omit it, which reads as `Present`.
_Avoid_: state, exists, presence flag

**Sub-rule**:
A STIG rule whose id carries a letter suffix (`V-254343.b`) because one requirement needs
several tasks. Sub-rules are collapsed into a single block task guarded by the base id.
_Avoid_: child rule, variant

**Duplicate rule**:
A STIG rule carrying a `DuplicateOf` pointing at another rule that already covers it. Produces
no task.
_Avoid_: alias, redundant rule

**Unparsed rule**:
A STIG rule PowerStig could not read the fix text of, marked `dscresource="None"` while sitting
in a rule type PowerStig automates elsewhere. It carries no parsed fields, only `RawString`, so
no generator can build a task from it. Distinct from the `Manual` and `Document` rule types,
where DISA says a human must act; here PowerStig simply failed to parse. A rule can stop being
unparsed when upstream improves — OracleLinux-8 went from 54 to none between revisions 2.3 and
2.4. PowerStig can also file an automatable rule as a `ManualRule`, as its 2025 `.log` does with
six registry rules; a `HardCodedRule` correction gives it its real type (ADR 0020).
_Avoid_: unsupported rule, manual rule, None rule

**Domain-only identity**:
An identity a STIG requires a user right to name only on a domain-joined host. DISA lists these
under `Domain Systems Only:`, beside the `All Systems:` ones, or after "…user right on
domain-joined systems", and PowerStig flattens them into one `Identity`; the task adds a
domain-only identity only when the target is a domain member. Some rights say no one may hold them
off a domain, and there the task removes every holder. It is
the rule that makes an identity domain-only, not its name: `Local account` is on some rights.
_Avoid_: domain account, domain group

### Organization values

**Organization value**:
A value in a STIG rule that DISA deliberately leaves to the adopting organization — a minimum
password length, which identities hold a right, which certificate store to check. Rules
carrying one are flagged `OrganizationValueRequired`.
_Avoid_: org setting, site value, custom value. (Module identifiers use the American spelling
`Organization` throughout; British-spelled prose should still name the term this way.)

**Org settings file**:
The `*.org.default.xml` PowerStig ships beside each processed STIG, holding one
`OrganizationalSetting` per rule that needs an organization value. PowerStig ships the ones it
cannot answer blank.
_Avoid_: defaults file (that name belongs to the generated role's `defaults/`), org data

**Unanswered setting**:
An `OrganizationalSetting` that is present in the org settings file but whose value is empty —
a policy question nobody has answered yet. It is not a data error; it is the adopting
organization's decision, still outstanding.
_Avoid_: blank value, missing value, empty setting

**Missing setting**:
A rule that requires an organization value for which the org settings file carries no
`OrganizationalSetting` at all. Distinct from an unanswered setting: it usually means the org
settings file does not match the STIG version in hand.
_Avoid_: blank value, null setting

**Incomplete organization value**:
The collective for the two above — an organization value the org settings file does not answer,
whether because the setting is unanswered or because it is missing. It is the thing
`New-AnsiblePlaybook` refuses on, and it already names the public
`-AllowIncompleteOrganizationValue` switch and the `IncompleteOrganizationValue` error id. Name
the individual fault where the remedy matters, and this where it does not.
_Avoid_: gap

### Generated role

**Task generator**:
The adapter that turns STIG rules of one rule type into Ansible tasks — `Build-Ansible*Task`.
It supplies only what differs by type: the ansible module and the fields mapped into it.
`ConvertTo-AnsibleTask` owns everything every type does the same way. One adapter per supported
rule type; rule types without one produce nothing. A rule type whose adapter exists but does not
target the conversion's `OsFamily` also produces nothing — dispatch skips and warns rather than
building a task for the wrong host, per `RuleTypeOsFamily.psd1` and ADR-0010. Distinct from
"no adapter": one is a rule type this module has never supported, the other is a rule type this
module supports on a host it isn't this one.
_Avoid_: converter, handler, builder

**Severity file**:
One of the role's three generated task files — `tasks/cat1.yml`, `cat2.yml` and `cat3.yml`,
holding the high, medium and low severity rules respectively. The scaffolded `tasks/main.yml`
imports all three statically, so all three are always written: a severity at which no task was
generated gets a file holding an empty task list and the reason it is empty, the way
`handlers/generated.yml` is written for a STIG whose rules notify no handler.
_Avoid_: category file, cat file, CAT III file

**Block detail**:
What titles the block a requirement's several tasks share — the last segment of a generated
block's name, after the base id and the severity. A rule type offers the candidates its sub-rules
might agree on, strongest first, and the block is named from the strongest one they all do agree
on; where they agree on none, the name is the union of what each sub-rule offered. See ADR-0015.
The code calls it `GroupDetail`.
_Avoid_: group name, task name, block title

**Conditional toggle**:
The `prefix_<id>_when` variable in the role's `defaults/` that lets an operator switch a single
generated rule off. One per generated task group, derived from the tasks themselves so that
`defaults/` and `tasks/` cannot disagree.
_Avoid_: flag, switch, feature toggle

**Severity toggle**:
The `prefix_cat1`, `prefix_cat2` and `prefix_cat3` variables in the role's `defaults/` that let an
operator turn off a whole severity file at once. All three are always declared, whatever
severities the STIG carries.
_Avoid_: severity switch, category flag

**Organization variable**:
The `prefix_<id>_<name>` variable in the role's `defaults/` holding an organization value, which
the generated task references rather than inlining. The single place an operator edits to answer
a policy question without regenerating the role. Not every variable in `defaults/` is one: the IIS
log path is shaped the same way but has no organization value behind it, so it is a role variable
the site fills in rather than one of these. See ADR-0004.
_Avoid_: default, parameter, override

**Role variable**:
A variable in the role's `defaults/` that no organization value feeds — the adopting site fills
it in, because it describes the site's own machines rather than DISA's requirement. Per-rule
(`prefix_<id>_<name>`, the IIS log path) or role-scoped (`prefix_<name>`, the list of IIS sites
every rule that references one configures). Declared only when a generated task references it,
and asserted non-empty in the severity file's preamble, since an empty one configures nothing.
See ADR-0018.
_Avoid_: site variable, input

**Handler**:
An ansible handler in the generated role's `handlers/`, notified by the tasks a rule type
generates. The channel exists for a rule type whose DSC resource writes a whole set at once, so
per-rule tasks would undo each other: each rule contributes its part and one shared handler
performs the single write. Generated handlers are written to `handlers/generated.yml`, which the
scaffolded `handlers/main.yml` imports; the scaffolded file is the operator's, the generated one
is replaced every run.
_Avoid_: hook, callback. (A task generator is not a handler — see the term above.)

**Variable prefix**:
The role-wide identifier stem derived from the STIG name (`stig_server_2022`), which every
generated variable name is built on. It names the product and, where sibling releases would
otherwise collide, the release — nothing else, so a STIG covering every release of its product
contributes no release to it.
_Avoid_: namespace, role prefix

### Conversion summary

**Skip reason**:
Why a STIG rule produced no task, as `New-AnsiblePlaybook -PassThru` reports it. Every rule in
the STIG either produced a task or has exactly one:
- `Manual`, `Document`: the rule type is one where DISA says a human must act; the loader sets
  these aside before dispatch.
- `NoAdapter`: no task generator exists for the rule type.
- `WrongOsFamily`: a task generator exists, but targets another OS family (ADR-0010).
- `Duplicate`: a duplicate rule, covered by the rule it points at.
- `Unparsed`: an unparsed rule.
- `AdapterSkipped`: the task generator was handed the rule and declined it, as
  `Build-AnsibleNxFileLineTask` does a directory (ADR-0009).
The list is `Add-AnsibleSkippedRule`'s `-Reason` set.
_Avoid_: unsupported (it blurs `NoAdapter` and `WrongOsFamily`), failure, error

### Long-running rules

**Long-running rule**:
A STIG rule of a rule type whose lab-measured rules take 60 seconds or more in their slowest
observed run, so an operator can leave it out of the regular run and schedule it separately.
Classification is by rule type, not by individual rule: every rule of the type is long-running
once any measured one reaches the cut-off, and a rule type with no measured rule over it is not.
_Avoid_: slow rule, heavy rule, expensive rule
