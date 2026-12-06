# Writing and changing task generators

- A generator reads the rule and nothing else — never the converting machine's filesystem,
  environment or registry, since that is not the machine the rule describes (`docs/adr/0005`).
- A generator does not modify the rule it is handed, so one rule object can go through it twice.
- Adding a rule type means adding a test file that calls `Add-GeneratorContractTests`;
  `tests/GeneratorCoverage.Tests.ps1` fails the suite without one, and `tests/GeneratorContract.ps1`
  says what the file must cover.
- Organization values reach the role as variables in `defaults/`, never literals.
  `Resolve-AnsibleOrganizationValue` answers every question about them and is the only reader of a
  rule type's fields in `OrganizationData.psd1`; adding a rule type is one edit in that file
  (`docs/adr/0001`–`0004`, vocabulary in `CONTEXT.md`).
- Wrong PowerStig data for a rule is corrected in `Source/Files/RuleCorrection.psd1`, not by a
  heuristic in a generator (`docs/adr/0020`).
- Only a rule that produced a task matters downstream; dispatch is the one place that skips a rule
  (`docs/adr/0016`), and it records each skip through `Add-AnsibleSkippedRule`, whose
  `ValidateSet` is the one list of skip reasons (`CONTEXT.md`, **Skip reason**).
