"""Compare the values DISA's GPO package sets with the values the STIG asks for (#254).

Run under WSL (no 260-character path limit): python3 -I 0254-value-agreement.py <data dir>
The data dir is 0252-coverage.py's: the unpacked October 2026 downloads.
"""
import glob
import importlib.util
import os
import re
import struct
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

_spec = importlib.util.spec_from_file_location(
    "coverage", os.path.join(os.path.dirname(os.path.abspath(__file__)), "0252-coverage.py"))
cov = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cov)

PLACEHOLDERS = {("secedit", "newadministratorname"), ("secedit", "newguestname")}


# --- the GPO package's values, per GPO -----------------------------------------------------------

def _wstr(data, i):
    j = i
    while data[j:j + 2] != b"\x00\x00":
        j += 2
    return data[i:j].decode("utf-16-le"), j + 2


def pol_values(path, hive):
    """registry.pol as {("reg", hive, key, name): value}; PReg entries are [key;name;type;size;data]."""
    data, out, i = open(path, "rb").read(), {}, 8
    if data[:4] != b"PReg":
        return out
    while i < len(data):
        key, i = _wstr(data, i + 2)
        name, i = _wstr(data, i + 2)
        rtype, size = struct.unpack_from("<I", data, i + 2)[0], struct.unpack_from("<I", data, i + 8)[0]
        raw, i = data[i + 14:i + 14 + size], i + 14 + size + 2
        if name.lower().startswith("**delvals") or not name:
            continue
        if name.lower().startswith("**del."):
            value = None
        elif rtype == 4 and size >= 4:
            value = struct.unpack("<I", raw[:4])[0]
        elif rtype == 7:
            value = [s for s in raw.decode("utf-16-le").split("\x00") if s]
        elif rtype in (1, 2):
            value = raw.decode("utf-16-le").rstrip("\x00")
        else:
            value = raw.hex()
        out[("reg", hive, key.strip("\\").lower(), re.sub(r"^\*\*del\.", "", name, flags=re.I).lower())] = value
    return out


def inf_values(path):
    raw = open(path, "rb").read()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "replace")
    out, section = {}, None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line.strip("[]").lower()
            continue
        if "=" not in line:
            continue
        key, value = (part.strip() for part in line.split("=", 1))
        if section == "privilege rights":
            out[("right", key.lower())] = [v.strip() for v in value.split(",") if v.strip()]
        elif section in ("system access", "event audit"):
            out[("secedit", key.lower())] = value.strip('"')
        elif section == "registry values":
            full = key.split("\\")
            hive = "machine" if full[0].upper() == "MACHINE" else "user"
            rtype, _, data = value.partition(",")
            out[("reg", hive, "\\".join(full[1:-1]).lower(), full[-1].lower())] = \
                int(data.strip('"')) if data.strip('"').isdigit() else data.strip('"')
    return out


def audit_values(path):
    out = {}
    with open(path, encoding="utf-8-sig", errors="replace") as handle:
        for row in cov.csv.DictReader(handle):
            sub = (row.get("Subcategory") or "").strip()
            if sub:
                out[("audit", sub.lower())] = (row.get("Inclusion Setting") or "").lower()
    return out


def gpos(folder):
    """[(GPO name, scope, values)]; scope is dc, ms or all, from the GPO's name."""
    found = []
    for gpo in sorted(glob.glob(os.path.join(folder, "GPOs", "{*}"))):
        name = ET.parse(os.path.join(gpo, "gpreport.xml")).getroot().findtext("{*}Name")
        values = {}
        for path in glob.glob(os.path.join(gpo, "**", "*"), recursive=True):
            lower = path.lower()
            if lower.endswith("registry.pol"):
                values.update(pol_values(path, "user" if os.sep + "user" + os.sep in lower else "machine"))
            elif lower.endswith("gpttmpl.inf"):
                values.update(inf_values(path))
            elif lower.endswith("audit.csv"):
                values.update(audit_values(path))
        scope = "dc" if " DC " in name else "ms" if " MS " in name else "all"
        found.append((name, scope, values))
    return found


def rule_scope(rule):
    text = rule["check"][:300].lower()
    if re.match(r"\s*this applies to domain controllers", text):
        return "dc"
    if re.match(r"\s*this applies to member servers", text) or \
            re.match(r"\s*for domain controllers[^.]*, this is not applicable", text):
        return "ms"
    return "all"


# --- what the check text asks for ----------------------------------------------------------------

REG_HEAD = re.compile(r"Registry Hive:\s*(HKEY_\w+)\s*Registry Path:\s*(\S[^\n]*?)\s*\n", re.I)
# A value runs on over lines that start with another number: "0x00000001 (1) - Peers on same NAT only".
REG_VALUE = re.compile(r"Value Name:\s*([^\n]+?)\s*\n\s*(?:Value )?Type:\s*\w+\s*\n\s*Value:\s*"
                       r"([^\n]+(?:\n[ \t]*(?:0x[0-9a-f]+|\d+)\b[^\n]*)*)", re.I)


def reg_asks(check):
    """{key: [value text]}: each value name with the hive and path stated above it."""
    out = defaultdict(list)
    heads = list(REG_HEAD.finditer(check))
    for value in REG_VALUE.finditer(check):
        head = [h for h in heads if h.start() < value.start()]
        if not head:
            continue
        hive, path = head[-1].groups()
        key = ("reg", "machine" if "LOCAL_MACHINE" in hive.upper() else "user",
               path.strip().strip("\\").lower(), value.group(1).strip().strip('"').lower())
        out[key].append(value.group(2).strip())
    return out


def _numbers(line):
    """The numbers one line offers; "0x... (N)" is read as N, since the hex is sometimes wrong."""
    found = re.findall(r"0x[0-9a-f]+\s*\((\d+)\)", line, re.I)
    if found and re.match(r"\s*0x", line, re.I):
        return [int(n) for n in found]
    m = re.match(r"\s*0x([0-9a-f]+)", line, re.I)
    if m:
        return [int(m.group(1), 16)]
    if re.match(r"\s*\d", line):
        return [int(n) for n in re.findall(r"\b\d+\b", re.sub(r"\([^)]*\)", "", line))]
    return []


def _plain(value):
    value = " ".join(value) if isinstance(value, list) else str(value)
    return re.sub(r"[^a-z0-9]", "", value.lower())


def reg_expected(text):
    """A predicate over the GPO value."""
    numbers = [n for line in text.splitlines() for n in _numbers(line)]
    qual = text.splitlines()[0].lower()
    if not numbers:
        return lambda v: _plain(v) == _plain(text.strip().strip('"'))
    n = numbers[0]
    nonzero = "excluding" in qual or "but not 0" in qual
    if "or greater" in qual:
        return lambda v: int(v) >= n
    if "or less" in qual:
        return lambda v: int(v) <= n and (int(v) != 0 or not nonzero)
    return lambda v: int(v) in numbers


# 'If "LockoutBadCount" equals "0" ... in the file' or 'If the value for the "Minimum password length," is less than "15"'.
SECEDIT_IF = re.compile(r'If (?:the value for )?(?:the )?"([^"]+?),?"\s+(.+?)(?:\s+in the file|, this is a finding|\.\s)', re.I)
COMPARE = re.compile(r'(less than|greater than|equals?|is not|not equal to|does not equal|is)\s+"([^"]+)"', re.I)


def secedit_expected(check):
    """{key: predicate}: the value is fine when none of the check's finding conditions holds."""
    out = {}
    for named, clause in SECEDIT_IF.findall(check):
        key = cov.SYSTEM_ACCESS.get(named.lower().strip(), named if " " not in named else "")
        conditions = COMPARE.findall(clause)
        if not key or not conditions or key.lower().startswith("se"):
            continue

        def fine(value, conditions=conditions):
            for op, want in conditions:
                op = op.lower()
                v, w = (int(value), int(want)) if str(value).lstrip("-").isdigit() and want.lstrip("-").isdigit() \
                    else (str(value).lower(), want.lower())
                hit = {"less than": lambda: v < w, "greater than": lambda: v > w}.get(
                    op, (lambda: v != w) if "not" in op else (lambda: v == w))()
                if hit:
                    return False
            return True
        out[key.lower()] = (fine, clause.strip())
    return out


SIDS = {
    "s-1-5-32-544": "administrators", "s-1-5-32-545": "users", "s-1-5-32-546": "guests",
    "s-1-5-32-551": "backup operators", "s-1-5-32-555": "remote desktop users", "s-1-5-11": "authenticated users",
    "s-1-5-6": "service", "s-1-5-19": "local service", "s-1-5-20": "network service", "s-1-5-113": "local account",
    "s-1-5-114": "local account and member of administrators", "s-1-1-0": "everyone",
    "s-1-5-9": "enterprise domain controllers", "s-1-5-32-568": "iis_iusrs", "s-1-5-17": "iusr",
    "s-1-5-83-0": "virtual machines", "s-1-5-90-0": "window manager", "s-1-5-80-0": "all services",
    "s-1-5-99-216390572-1995538116-3857911515-2404958512-2623887229": "restricted services\\printspoolerservice",
}


def identity(name):
    name = name.strip().strip('"').lstrip("*").lower().rstrip(".").strip().strip('"')
    name = SIDS.get(name, re.sub(r"\s*\([^)]*\)", "", name))
    name = re.sub(r"^(nt authority|builtin|nt virtual machine|window manager)\\", "", name)
    return re.sub(r"\s+(group|account)$", "", name.replace('"', "")).strip()


def right_expected(check):
    """(mode, identities): only these, at least these, or none."""
    # A list wins over "none": a member server's check can add "none" for standalone systems.
    mode = "only" if re.search(r"other than the following", check, re.I) else \
        "include" if re.search(r"not (?:defined|assigned)", check, re.I) else None
    if not mode:
        none = re.search(r"If any (?:accounts or groups|groups or accounts)(?: \([^)]*\))?,? are (?:granted|defined)",
                         check, re.I)
        return ("none", set()) if none else (None, set())
    # The list follows "this is a finding:", one name a line, with or without a leading dash.
    names = set()
    for line in check.split("this is a finding:", 1)[-1].splitlines():
        line = line.strip()
        if not line or line.endswith(":"):
            continue
        if re.match(r"(If|For|Note|Run|Secedit|Navigate|Verify|The |This |Use |Refer|See )", line) or len(line) > 70:
            break
        names.add(identity(line.lstrip("- ")))
    return mode, {n for n in names if n}


# --- SCAP's OVAL registry states -----------------------------------------------------------------

def oval_registry(path):
    """{V-id: [(hive, key, name, state operator, [(operation, datatype, value)])]} for its registry tests.

    Tests a criterion negates are left out: they describe what must not be there.
    """
    root = ET.parse(path).getroot()
    local = lambda e: e.tag.split("}")[-1]
    objects, states, tests, defs, extends = {}, {}, {}, defaultdict(set), defaultdict(set)
    negated = {e.get("test_ref") for e in root.iter() if local(e) == "criterion" and e.get("negate") == "true"}
    for e in root.iter():
        tag, eid = local(e), e.get("id")
        if tag == "registry_object" and eid:
            parts = {local(c): (c.text or "") for c in e}
            hive = "machine" if "LOCAL_MACHINE" in parts.get("hive", "") else "user"
            objects[eid] = (hive, parts.get("key", "").strip("\\").lower(), parts.get("name", "").lower())
        elif tag == "registry_state" and eid:
            states[eid] = [(c.get("operation", "equals"), c.get("datatype", "string"), c.text)
                           for c in e if local(c) == "value"]
        elif tag == "registry_test" and eid and eid not in negated:
            obj = [c.get("object_ref") for c in e if local(c) == "object"]
            tests[eid] = (obj[0] if obj else None, e.get("state_operator", "AND"),
                          [c.get("state_ref") for c in e if local(c) == "state"])
        elif tag == "definition" and eid:
            number = eid.rsplit(":", 1)[-1]
            defs[number].update(c.get("test_ref") for c in e.iter() if c.get("test_ref"))
            extends[number].update(c.get("definition_ref").rsplit(":", 1)[-1]
                                   for c in e.iter() if c.get("definition_ref"))
    out = {}
    for group in root.iter():
        if local(group) != "Group" or not re.search(r"V-\d+", group.get("id", "")):
            continue
        vid = re.search(r"(V-\d+)", group.get("id")).group(1)
        pending = [r.get("name").rsplit(":", 1)[-1] for r in group.iter()
                   if local(r) == "check-content-ref" and r.get("name")]
        seen, checks = set(), []
        while pending:
            number = pending.pop()
            if number in seen:
                continue
            seen.add(number)
            for test in defs.get(number, ()):
                if test in tests and tests[test][0] in objects:
                    obj, operator, refs = tests[test]
                    checks.append(objects[obj] + (operator, [s for r in refs for s in states.get(r, [])]))
            pending.extend(extends.get(number, ()))
        out[vid] = checks
    return out


def oval_holds(operator, states, value):
    """Whether a value meets one test's states (AND or OR); None where a state has no literal value."""
    results = []
    for operation, datatype, want in states:
        if want is None or "(?!" in want:  # a lookahead state belongs to a test this reading can't follow
            return None
        try:
            v, w = (int(value), int(want)) if datatype == "int" else (str(value).lower(), want.lower())
        except (TypeError, ValueError):
            results.append(False)
            continue
        results.append(bool({"equals": v == w, "not equal": v != w, "greater than": v > w, "less than": v < w,
                             "greater than or equal": v >= w, "less than or equal": v <= w,
                             "pattern match": bool(re.search(want, str(value), re.I))}.get(operation)))
    return any(results) if operator.upper() == "OR" else all(results)


# --- report --------------------------------------------------------------------------------------

def compare(name, xccdf, gpo_folder, scap):
    rules = cov.manual_rules(xccdf)
    packages = gpos(gpo_folder)
    oval = oval_registry(scap)
    per_rule, differences, oval_notes = defaultdict(set), [], []

    def verdict(kind, rid, key, fine, said, values):
        """Record one setting's result; a rule counts once per kind, under its worst setting."""
        if fine == "placeholder" or key in PLACEHOLDERS:
            per_rule[(rid, kind)].add("placeholder")
            differences.append((rid, kind, "placeholder", said, values))
        elif fine is None:
            per_rule[(rid, kind)].add("not compared")
        elif fine:
            per_rule[(rid, kind)].add("agree")
        else:
            per_rule[(rid, kind)].add("differ")
            differences.append((rid, kind, "differs", said, values))

    for rid, rule in sorted(rules.items()):
        scope = rule_scope(rule)
        applies = [(n, v) for n, s, v in packages if scope == "all" or s in ("all", scope)]
        text = rule["check"] + "\n" + rule["fix"]

        example = re.search(r"is an example", rule["check"], re.I)
        for key, saids in reg_asks(rule["check"]).items():
            set_by = [(n, v[key]) for n, v in applies if key in v]
            if not set_by:
                continue
            said = " | ".join(saids)
            def meets(value):
                # A long text (the banner) runs on past the "Value:" line, so it is looked for in the whole check.
                if isinstance(value, (str, list)) and len(_plain(value)) > 200:
                    return _plain(value) in _plain(rule["check"])
                for one in saids:
                    try:
                        if value is not None and reg_expected(one)(value):
                            return True
                    except (TypeError, ValueError):
                        pass
                return False
            fine = all(meets(value) for _, value in set_by)
            verdict("registry (STIG value is an example)" if example else "registry", rid, key, fine, said, set_by)
            tests = [t for t in oval.get(rid, []) if t[:3] == key[1:]]
            for gpo_name, value in set_by:
                held = [oval_holds(t[3], t[4], value) for t in tests]
                if tests and None not in held and not any(held):
                    oval_notes.append((rid, gpo_name, key[3], value, [t[3:] for t in tests]))

        asked = secedit_expected(rule["check"])
        for key in cov.wanted(rule):
            if key in PLACEHOLDERS and key[1] not in asked:
                set_by = [(n, v[key]) for n, v in applies if key in v]
                if set_by:
                    verdict("account policy", rid, key, "placeholder", "renamed", set_by)
        for skey, (fine, said) in asked.items():
            key = ("secedit", skey)
            set_by = [(n, v[key]) for n, v in applies if key in v]
            if set_by:
                verdict("account policy", rid, key, all(fine(value) for _, value in set_by), said, set_by)

        for right in {k[1] for k in cov.wanted(rule) if k[0] == "right"}:
            key = ("right", right)
            set_by = [(n, v[key]) for n, v in applies if key in v]
            mode, want = right_expected(rule["check"])
            if not set_by:
                continue
            if mode is None:
                verdict("user right", rid, key, None, "", set_by)
                continue
            fine = True
            for _, value in set_by:
                have = {identity(i) for i in value}
                fine &= (not have) if mode == "none" else have <= want if mode == "only" else want <= have
            if any(i.upper().startswith("ADD YOUR") for _, value in set_by for i in value):
                fine = "placeholder"
            verdict("user right", rid, key, fine, f"{mode}: {sorted(want)}", set_by)

        for sub, flag in cov.AUDIT.findall(text):
            key = ("audit", sub.strip().lower())
            set_by = [(n, v[key]) for n, v in applies if key in v]
            if set_by:
                verdict("audit", rid, key, all(flag.lower() in value for _, value in set_by), flag, set_by)

    order = ("placeholder", "differ", "not compared", "agree")
    tally = Counter((kind, next(r for r in order if r in results)) for (_, kind), results in per_rule.items())
    print(f"\n## {name}: {len({rid for rid, _ in per_rule})} rules with a value the GPO sets")
    for kind in sorted({k for k, _ in tally}):
        print(f"{kind}: {dict((r, tally[(kind, r)]) for r in reversed(order))}")
    print("not compared:", sorted(rid for (rid, _), results in per_rule.items() if results == {"not compared"}))
    print("differences:")
    for rid, kind, what, said, set_by in differences:
        shown = "; ".join(f"{n.replace('DoD ', '')}: {str(v)[:90]}" for n, v in set_by)
        print(f"  {rid} {kind} {what}: STIG says {said[:90]!r}; GPO {shown}")
    print("GPO values SCAP's OVAL state rejects:")
    for rid, gpo_name, vname, value, tests in oval_notes:
        print(f"  {rid} {gpo_name.replace('DoD ', '')}: {vname} = {str(value)[:60]!r}; OVAL {str(tests)[:200]}")


if __name__ == "__main__":
    cov.DATA = sys.argv[1]
    compare("Windows Server 2025 V1R4", cov.first("U_MS_Windows_Server_2025_V1R4_STIG/**/*Manual-xccdf.xml"),
            cov.first("U_STIG_GPO_Package_October_2026/DoD WinSvr 2025*"),
            cov.first("U_MS_Windows_Server_2025_V1R2_STIG_SCAP*/*.xml"))
    compare("Windows 11 V2R11", cov.first("U_MS_Windows_11_V2R11_STIG/**/*Manual-xccdf.xml"),
            cov.first("U_STIG_GPO_Package_October_2026/DoD Windows 11*"),
            cov.first("U_MS_Windows_11_V2R11_STIG_SCAP*/*.xml"))
