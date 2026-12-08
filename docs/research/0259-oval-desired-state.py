"""Can SCAP's OVAL states serve as desired state? (#259)

Run under WSL: python3 -I 0259-oval-desired-state.py <data dir>
For each Windows STIG with a GPO folder and a SCAP benchmark (as 0252-coverage.py pairs them), takes
the rules SCAP checks that the GPO package doesn't set, walks each rule's own OVAL criteria (not the
definitions it extends, which say where the rule applies) and sorts every test by what its state says.
"""
import importlib.util
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

_spec = importlib.util.spec_from_file_location(
    "coverage", os.path.join(os.path.dirname(os.path.abspath(__file__)), "0252-coverage.py"))
cov = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cov)

local = lambda e: e.tag.split("}")[-1]
RANGE = {"greater than", "less than", "greater than or equal", "less than or equal"}


class Oval:
    def __init__(self, path):
        self.root = ET.parse(path).getroot()
        self.byid = {e.get("id"): e for e in self.root.iter() if e.get("id")}
        self.defs = {}
        for e in self.root.iter():
            if local(e) == "definition" and e.get("id"):
                self.defs[e.get("id")] = e
                self.defs.setdefault(e.get("id").rsplit(":", 1)[-1], e)  # the XCCDF may use another prefix

    def definition(self, ref):
        return self.defs.get(ref) if ref in self.defs else self.defs.get(ref.rsplit(":", 1)[-1])

    def rule_tests(self):
        """{V-id: [test element]} from each rule's own criteria; extended definitions only when it has none."""
        out = {}
        for group in self.root.iter():
            vid = re.search(r"(V-\d+)", group.get("id", "")) if local(group) == "Group" else None
            if not vid:
                continue
            tests, extended, seen = [], [], set()
            for ref in group.iter():
                if local(ref) == "check-content-ref" and ref.get("name"):
                    definition = self.definition(ref.get("name"))
                    if definition is not None:
                        seen.add(definition.get("id"))
                        self._walk(definition.find("{*}criteria"), tests, extended, seen)
            out[vid.group(1)] = tests or extended
        return out

    def _walk(self, criteria, tests, extended, seen, depth=0):
        if criteria is None:
            return
        for c in criteria:
            if local(c) == "criterion" and c.get("test_ref") in self.byid:
                (tests if depth == 0 else extended).append((self.byid[c.get("test_ref")], c.get("negate") == "true"))
            elif local(c) == "criteria":
                self._walk(c, tests, extended, seen, depth)
            elif local(c) == "extend_definition":
                definition = self.definition(c.get("definition_ref", ""))
                if definition is not None and definition.get("id") not in seen:
                    seen.add(definition.get("id"))
                    self._walk(definition.find("{*}criteria"), extended, extended, seen, depth + 1)

    def parts(self, test, kind):
        ref = next((c.get(f"{kind}_ref") for c in test if local(c) == kind), None)
        return self.byid.get(ref)

    def states(self, test):
        return [self.byid[c.get("state_ref")] for c in test if local(c) == "state" and c.get("state_ref") in self.byid]


def leaves(element):
    """The state's value elements, with fields of a record flattened."""
    for c in element:
        if local(c) == "field" or not list(c):
            yield c
        else:
            yield from leaves(c)


def classify(oval, test, negated):
    """(test type, verdict, detail): verdict is exact, range, absent, pattern, query or variable."""
    kind = local(test)[:-5]
    obj, states = oval.parts(test, "object"), oval.states(test)
    detail = ""
    if obj is not None:
        values = {local(c): (c.text or "").strip() for c in obj if local(c) not in ("filter", "behaviors")}
        detail = values.get("wql") or values.get("filepath") or values.get("path", "") + values.get("filename", "") \
            or "\\".join(v for k, v in values.items() if k in ("key", "name"))
        if any(local(c) == "set" for c in obj):
            detail = "a filtered set of objects"
    if kind == "wmi57":
        return kind, "query", detail
    if not states:
        if test.get("check_existence") == "none_exist" or negated:
            return kind, "absent", detail
        return kind, "exists", detail
    ops = [(v.get("operation", "equals"), v.get("var_ref")) for s in states for v in leaves(s)
           if local(v) not in ("type",)]
    if any(var for _, var in ops):
        return kind, "variable", detail
    if any(op == "pattern match" for op, _ in ops):
        return kind, "pattern", detail
    if negated or test.get("check") in ("none satisfy", "none_satisfy"):
        return kind, "absent", detail
    if test.get("state_operator", "AND").upper() == "OR" or len(states) > 1 and test.get("check") == "at least one":
        return kind, "one of", detail
    if any(op in RANGE for op, _ in ops):
        return kind, "range", detail
    return kind, "exact", detail


SETTABLE = {"exact", "range", "one of", "absent"}

# Where a state OVAL can only read still has a writer: WMI and patterns are how SCAP reads it, not
# what sets it. Matched against the test's object (WQL, path or key).
WRITERS = [
    (r"from\s+win32_service\b", "service"),
    (r"from\s+win32_(optionalfeature|serverfeature)\b", "Windows feature"),
    (r"from\s+rsop_securitysetting", "Kerberos or account policy"),
    (r"sshd_config", "sshd_config line"),
    (r"systemcertificates|filtered set", "certificate store"),
    (r"\\eventlog\\[^\\]+\\file", "event log file location"),
]


def writer(kind, verdict, detail):
    """The kind of writer a test's state needs, or None where it can only be audited."""
    if kind == "fileeffectiverights53":  # trustee and rights: ACL entries to grant or remove
        return "file permissions"
    if verdict in SETTABLE:
        return "direct"
    for pattern, name in WRITERS:
        if re.search(pattern, detail, re.I):
            return name
    return None


def report(stig):
    rules = cov.manual_rules(stig["xccdf"])
    asks = {rid: cov.wanted(r) for rid, r in rules.items()}
    gpo = cov.gpo_settings(stig["gpo"])
    in_gpo = {rid for rid, keys in asks.items() if keys and keys & gpo}
    oval = Oval(stig["scap"])
    tests = oval.rule_tests()
    extra = sorted((set(tests) & set(rules)) - in_gpo)

    by_type, by_rule, by_writer, state_only = defaultdict(Counter), Counter(), Counter(), []
    for rid in extra:
        writers = []
        for test, negated in tests[rid]:
            kind, verdict, detail = classify(oval, test, negated)
            by_type[kind][verdict] += 1
            writers.append(writer(kind, verdict, detail))
            if writers[-1] is None:
                state_only.append((rid, kind, verdict, detail, rules[rid]["title"]))
        # A rule is as settable as its least settable test.
        if not writers:
            by_rule["no test"] += 1
        elif None in writers:
            by_rule["audit only"] += 1
        elif set(writers) == {"direct"}:
            by_rule["OVAL state is the desired state"] += 1
        else:
            by_rule["needs a writer for its kind"] += 1
            by_writer.update({w for w in writers if w != "direct"})

    print(f"\n## {stig['name']}: {len(extra)} rules SCAP checks that the GPO doesn't set (SCAP {stig['scap_version']})")
    print("rules:", dict(by_rule))
    print("writers needed:", dict(by_writer.most_common()))
    for kind, verdicts in sorted(by_type.items(), key=lambda kv: -sum(kv[1].values())):
        print(f"  {kind}: {dict(verdicts.most_common())}")
    print("state only, audit:")
    for rid, kind, verdict, detail, title in sorted(set(state_only)):
        print(f"  {rid} {kind} {verdict}: {detail[:90]!r} | {title[:70]}")


if __name__ == "__main__":
    cov.DATA = sys.argv[1]
    for stig in cov.discover(cov.DATA):
        if stig["gpo"] and stig["scap"]:
            cov.describe(stig)
            report(stig)
