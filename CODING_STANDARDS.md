# Coding standards

Read at review. `./build.ps1` and CI already enforce the analyzer, the 5.1 parse and the suite
under PowerShell 7 and 5.1; these are the judgement calls they cannot make.

- **Generators and dispatch.** A change to a task generator, `OrganizationData.psd1`,
  `RuleCorrection.psd1` or dispatch keeps every rule in `docs/agents/generators.md`.
- **Vocabulary.** Names, comments and output use the terms in `CONTEXT.md`. A change that introduces
  a domain term (a new skip reason, a new kind of rule) adds it to `CONTEXT.md` in the same change.
  See `docs/agents/domain.md`.
- **ADR-defined shapes keep their meaning.** A structure an ADR defines holds only what the ADR says
  it holds: a converted item's `Carried` is what its rule leaves for `defaults/` (`docs/adr/0016`),
  so reporting data sits beside it, not inside it.
- **One list per closed set.** A closed set of values (skip reasons, rule types) lives in one
  place, such as a `ValidateSet` or a data file's keys, and callers and tests read it from there.
- **Comments are a line or two.** The reasoning behind a choice goes in an ADR or a `See #n`.
- **Calls match the surrounding code.** Call private functions with named parameters, and write
  sibling branches of one `if`/`switch` in the same shape.
