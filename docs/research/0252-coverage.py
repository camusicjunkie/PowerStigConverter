"""Measure how much of a current STIG DISA's machine-readable content and PowerStig cover (#252).

Run under WSL (no 260-character path limit): python3 -I 0252-coverage.py <data dir> <PowerStig Processed dir>
The data dir holds unpacked DISA downloads; 0256-fetch-disa.py fetches the newest quarter's.
Every manual STIG found there is measured; nothing here names a STIG (see discover()).
"""
import csv
import glob
import io
import os
import re
import struct
import sys
import xml.etree.ElementTree as ET
from collections import Counter

NS = {"x": "http://checklists.nist.gov/xccdf/1.1"}
DATA = POWERSTIG = None  # set by main(); 0254-value-agreement.py imports the readers below


# --- the STIG itself ---------------------------------------------------------------------------

def manual_rules(path):
    root = ET.parse(path).getroot()
    out = {}
    for group in root.findall("x:Group", NS):
        rule = group.find("x:Rule", NS)
        check = rule.find("x:check/x:check-content", NS)
        out[group.get("id")] = {
            "title": rule.findtext("x:title", default="", namespaces=NS),
            "check": (check.text or "") if check is not None else "",
            "fix": rule.findtext("x:fixtext", default="", namespaces=NS) or "",
        }
    return out


REG = re.compile(r"Registry Hive:\s*(HKEY_\w+)\s*Registry Path:\s*(\S[^\n]*?)\s*\n\s*Value Name:\s*([^\n]+)", re.I)
SECEDIT_RIGHT = re.compile(r'"(Se[A-Za-z]+(?:Right|Privilege))"')
AUDIT = re.compile(r'>>\s*"?(Audit [^>"\n]+?)"?\s+with\s+"(Success|Failure)"', re.I)
SECEDIT_KEY = re.compile(r'If\s+"([A-Za-z]+)"\s+(?:is|equals|does)', re.I)
NAMED = re.compile(r'>>\s*"([^"\n]+)"')
# A key can hold spaces ("...\Windows Defender"), so the rest of its line is taken and wanted() tries both.
FREE_KEY = re.compile(r"\b(HKLM|HKCU|HKEY_LOCAL_MACHINE|HKEY_CURRENT_USER)\\([^\n\"']+)", re.I)
FREE_VALUE = re.compile(r'value(?: name)?\s+"?([A-Za-z][\w.-]*)"?\s+(?:is|does|exists)|the\s+"?([A-Za-z][\w.-]*)"?\s+value name',
                        re.I)
NOT_NAMES = {"data", "name", "type", "is", "value", "", None}

# Group Policy's display names for the settings GptTmpl.inf stores by key.
USER_RIGHTS = {
    "access credential manager as a trusted caller": "SeTrustedCredManAccessPrivilege",
    "access this computer from the network": "SeNetworkLogonRight",
    "act as part of the operating system": "SeTcbPrivilege",
    "add workstations to domain": "SeMachineAccountPrivilege",
    "adjust memory quotas for a process": "SeIncreaseQuotaPrivilege",
    "allow log on locally": "SeInteractiveLogonRight",
    "allow log on through remote desktop services": "SeRemoteInteractiveLogonRight",
    "back up files and directories": "SeBackupPrivilege",
    "bypass traverse checking": "SeChangeNotifyPrivilege",
    "change the system time": "SeSystemtimePrivilege",
    "change the time zone": "SeTimeZonePrivilege",
    "create a pagefile": "SeCreatePagefilePrivilege",
    "create a token object": "SeCreateTokenPrivilege",
    "create global objects": "SeCreateGlobalPrivilege",
    "create permanent shared objects": "SeCreatePermanentPrivilege",
    "create symbolic links": "SeCreateSymbolicLinkPrivilege",
    "debug programs": "SeDebugPrivilege",
    "deny access to this computer from the network": "SeDenyNetworkLogonRight",
    "deny log on as a batch job": "SeDenyBatchLogonRight",
    "deny log on as a service": "SeDenyServiceLogonRight",
    "deny log on locally": "SeDenyInteractiveLogonRight",
    "deny log on through remote desktop services": "SeDenyRemoteInteractiveLogonRight",
    "enable computer and user accounts to be trusted for delegation": "SeEnableDelegationPrivilege",
    "force shutdown from a remote system": "SeRemoteShutdownPrivilege",
    "generate security audits": "SeAuditPrivilege",
    "impersonate a client after authentication": "SeImpersonatePrivilege",
    "increase a process working set": "SeIncreaseWorkingSetPrivilege",
    "increase scheduling priority": "SeIncreaseBasePriorityPrivilege",
    "load and unload device drivers": "SeLoadDriverPrivilege",
    "lock pages in memory": "SeLockMemoryPrivilege",
    "log on as a batch job": "SeBatchLogonRight",
    "log on as a service": "SeServiceLogonRight",
    "manage auditing and security log": "SeSecurityPrivilege",
    "modify an object label": "SeRelabelPrivilege",
    "modify firmware environment values": "SeSystemEnvironmentPrivilege",
    "perform volume maintenance tasks": "SeManageVolumePrivilege",
    "profile single process": "SeProfileSingleProcessPrivilege",
    "profile system performance": "SeSystemProfilePrivilege",
    "replace a process level token": "SeAssignPrimaryTokenPrivilege",
    "restore files and directories": "SeRestorePrivilege",
    "shut down the system": "SeShutdownPrivilege",
    "synchronize directory service data": "SeSyncAgentPrivilege",
    "take ownership of files or other objects": "SeTakeOwnershipPrivilege",
}
SYSTEM_ACCESS = {
    "minimum password age": "MinimumPasswordAge",
    "maximum password age": "MaximumPasswordAge",
    "minimum password length": "MinimumPasswordLength",
    "password must meet complexity requirements": "PasswordComplexity",
    "enforce password history": "PasswordHistorySize",
    "store passwords using reversible encryption": "ClearTextPassword",
    "account lockout duration": "LockoutDuration",
    "account lockout threshold": "LockoutBadCount",
    "reset account lockout counter after": "ResetLockoutCount",
    "network access: allow anonymous sid/name translation": "LSAAnonymousNameLookup",
    "accounts: administrator account status": "EnableAdminAccount",
    "accounts: guest account status": "EnableGuestAccount",
    "accounts: rename administrator account": "NewAdministratorName",
    "accounts: rename guest account": "NewGuestName",
}


def wanted(rule, windows=True):
    """What a rule asks for, as keys a GPO setting can be matched against."""
    if not windows:
        return set()
    text = rule["check"] + "\n" + rule["fix"]
    keys = set()
    for hive, path, name in REG.findall(text):
        hive = "machine" if "LOCAL_MACHINE" in hive.upper() else "user"
        keys.add(("reg", hive, path.strip().strip("\\").lower(), name.strip().strip('"').lower()))
    if not keys:  # application STIGs write it in prose: "HKLM\...\Chrome\" then "the X value name"
        names = {a or b for a, b in FREE_VALUE.findall(rule["check"])} - NOT_NAMES
        # Read each key both to its line's end and to the first space: only one that the GPO sets counts.
        for hive, line in FREE_KEY.findall(rule["check"]):
            hive = "machine" if hive.upper() in ("HKLM", "HKEY_LOCAL_MACHINE") else "user"
            for path in {line.strip(), line.split()[0] if line.split() else line}:
                for name in names:
                    keys.add(("reg", hive, path.strip("\\").lower(), name.lower()))
    for right in SECEDIT_RIGHT.findall(text):
        keys.add(("right", right.lower()))
    for sub, flag in AUDIT.findall(text):
        keys.add(("audit", sub.strip().lower(), flag.lower()))
    for key in SECEDIT_KEY.findall(rule["check"]):
        if not key.lower().startswith("se"):
            keys.add(("secedit", key.lower()))
    for name in NAMED.findall(rule["fix"]):
        name = name.strip().lower()
        if name in USER_RIGHTS:
            keys.add(("right", USER_RIGHTS[name].lower()))
        elif name in SYSTEM_ACCESS:
            keys.add(("secedit", SYSTEM_ACCESS[name].lower()))
    return keys


def kind(keys):
    kinds = {k[0] for k in keys}
    return "+".join(sorted(kinds)) if kinds else "prose only"


# --- DISA's GPO package ------------------------------------------------------------------------

def read_pol(path, hive):
    data = open(path, "rb").read()
    if data[:4] != b"PReg":
        return set()
    text = data[8:].decode("utf-16-le", "replace")
    out = set()
    # [key;value;type;size;data] - the data may hold anything, so only key and value are read.
    for match in re.finditer(r"\[([^;\x00]*)\x00;([^;\x00]*)\x00;", text):
        key, value = match.group(1), match.group(2)
        value = re.sub(r"^\*\*del(vals)?\.", "", value, flags=re.I)
        out.add(("reg", hive, key.strip("\\").lower(), value.lower()))
    return out


def read_inf(path):
    raw = open(path, "rb").read()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "replace")
    out, section = set(), None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line.strip("[]").lower()
            continue
        if "=" not in line:
            continue
        key = line.split("=", 1)[0].strip()
        if section == "privilege rights":
            out.add(("right", key.lower()))
        elif section in ("system access", "event audit"):
            out.add(("secedit", key.lower()))
        elif section == "registry values":
            full = key.split("\\")
            hive = "machine" if full[0].upper() == "MACHINE" else "user"
            out.add(("reg", hive, "\\".join(full[1:-1]).lower(), full[-1].lower()))
    return out


def read_audit(path):
    out = set()
    with open(path, encoding="utf-8-sig", errors="replace") as handle:
        for row in csv.DictReader(handle):
            sub, setting = (row.get("Subcategory") or "").strip(), (row.get("Inclusion Setting") or "").lower()
            if not sub:
                continue
            for flag in ("success", "failure"):
                if flag in setting:
                    out.add(("audit", sub.lower(), flag))
    return out


def gpo_settings(folder):
    out = set()
    for path in glob.glob(os.path.join(folder, "**", "*"), recursive=True):
        lower = path.lower()
        if lower.endswith("registry.pol"):
            out |= read_pol(path, "user" if os.sep + "user" + os.sep in lower else "machine")
        elif lower.endswith("gpttmpl.inf"):
            out |= read_inf(path)
        elif lower.endswith("audit.csv"):
            out |= read_audit(path)
    return out


# --- SCAP, DISA's Ansible, PowerStig -------------------------------------------------------------

def scap_ids(path):
    text = open(path, encoding="utf-8", errors="replace").read()
    return set(re.findall(r'Group id="xccdf_mil\.disa\.stig_group_(V-\d+)"', text))


def ansible_ids(path):
    text = open(path, encoding="utf-8", errors="replace").read()
    return {"V-" + n for n in re.findall(r"^# R-(\d+)", text, re.M)}


def powerstig_ids(files):
    """Rules PowerStig gives a structured rule type for (not Manual or Document), by base id."""
    ids, types = set(), Counter()
    for path in files:
        root = ET.parse(path).getroot()
        for section in root:
            if not section.tag.endswith("Rule") or re.search("Manual|Document", section.tag):
                continue
            for rule in section:
                base = rule.get("id", "").split(".")[0]
                if base:
                    ids.add(base)
                    types[section.tag] += 1
    return ids, types


# --- report ------------------------------------------------------------------------------------

def pct(n, total):
    return f"{n} ({100 * n / total:.0f}%)" if total else "0"


def report(name, xccdf, gpo_folder=None, scap=None, ansible=None, powerstig_files=(), windows=True):
    rules = manual_rules(xccdf)
    total = len(rules)
    print(f"\n## {name}: {total} rules")

    asks = {rid: wanted(r, windows) for rid, r in rules.items()}
    print("rule kinds (from check text):", dict(Counter(kind(k) for k in asks.values()).most_common()))

    covered = {}
    if gpo_folder:
        settings = gpo_settings(gpo_folder)
        covered["GPO"] = {rid for rid, keys in asks.items() if keys and keys & settings}
        structured = {rid for rid, keys in asks.items() if keys}
        missed = structured - covered["GPO"]
        print(f"GPO settings read: {len(settings)}; rules with a structured ask: {len(structured)}; "
              f"of those, not in the GPO: {len(missed)}")
    if scap:
        covered["SCAP"] = scap_ids(scap) & set(rules)
    if ansible:
        covered["DISA Ansible"] = ansible_ids(ansible) & set(rules)
    disa = set().union(*covered.values()) if covered else set()
    for source, ids in covered.items():
        print(f"{source}: {pct(len(ids), total)}")
    print(f"DISA union: {pct(len(disa), total)}")

    if powerstig_files:
        ps, types = powerstig_ids(powerstig_files)
        current = ps & set(rules)
        print(f"PowerStig structured (its own revision {', '.join(os.path.basename(f) for f in powerstig_files)}): "
              f"{len(ps)} rules, {pct(len(current), total)} of the current STIG's ids")
        print(f"current rules PowerStig covers that no DISA source does: {len(current - disa)}")
        print(f"current rules a DISA source covers that PowerStig does not: {len(disa - current)}")
        print("PowerStig rule types:", dict(types.most_common()))

    left = set(rules) - disa
    print(f"covered by no DISA source: {len(left)}; their kinds:",
          dict(Counter(kind(asks[r]) for r in left).most_common()))
    for rid in sorted(left)[:8]:
        print("   ", rid, rules[rid]["title"][:110])


# --- finding the sources: by what each file says or holds, never by its name ----------------------

def _head(path, size=262144):
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read(size if size else -1)


def _version(text):
    # A SCAP data stream prefixes its elements (<xccdf-1.2:version>); a manual XCCDF does not.
    bench = re.search(r"<(?:[\w.-]+:)?Benchmark\b", text)
    text = text[bench.start():] if bench else text
    version = re.search(r"<(?:[\w.-]+:)?version\b[^>]*>\s*(\d+)(?:\.(\d+))?", text)
    if version and version.group(2):  # a data stream's "002.011"
        return f"V{int(version.group(1))}R{int(version.group(2))}"
    release = re.search(r"Release:\s*(\d+)", text)
    return f"V{version.group(1)}R{release.group(1)}" if version and release else "?"


def _best(candidates, score, cutoff=0.5):
    """The candidate scoring highest, if it reaches the cutoff; the earlier one on a tie."""
    scored = sorted(((score(c), c) for c in candidates), key=lambda pair: -pair[0])  # sort is stable
    return scored[0][1] if scored and scored[0][0] >= cutoff else None


def discover(data, powerstig=None):
    """Every manual STIG under data, each paired with the GPO folder, SCAP benchmark, DISA Ansible role
    and PowerStig files that belong to it."""
    manuals, scaps = {}, {}
    for path in sorted(glob.glob(os.path.join(data, "**", "*.xml"), recursive=True), key=len):
        if os.sep + "GPOs" + os.sep in path:
            continue
        head = _head(path)
        stream = re.search(r"xccdf_mil\.disa\.stig_benchmark_([\w.-]+)", head)
        if "data-stream-collection" in head[:2000] and stream:
            scaps.setdefault(stream.group(1), (path, _version(_head(path, size=None))))
        elif re.search(r"<Benchmark\b", head[:2000]):
            bench = re.search(r'<Benchmark\b[^>]*\bid="([^"]+)"', head)
            if bench:  # DISA's Ansible role carries a copy of the XCCDF; the shortest path wins
                manuals.setdefault(bench.group(1), (path, _version(head),
                                                    re.search(r"<title>([^<]+)", head).group(1)))
    # Shortest path first, so a top-level GPO folder beats its local-policy copy on a tie.
    gpo_folders = sorted({os.path.dirname(g) for g in glob.glob(os.path.join(data, "**", "GPOs"), recursive=True)},
                         key=len)
    gpo_sets = {f: gpo_settings(f) for f in gpo_folders}
    ansible_sets = {p: ansible_ids(p) for p in glob.glob(os.path.join(data, "**", "tasks", "main.yml"),
                                                         recursive=True)}
    powerstig_sets = {p: powerstig_ids([p])[0] for p in (newest_powerstig(powerstig) if powerstig else [])}

    stigs = []
    for bench, (xccdf, version, title) in sorted(manuals.items()):
        rules = manual_rules(xccdf)
        asks = {rid: wanted(r) for rid, r in rules.items()}
        structured = set().union(*asks.values()) if asks else set()

        def gpo_score(folder):
            # Sibling products (Server 2022, 2025) share most settings; the STIG's own version breaks the tie.
            share = len(structured & gpo_sets[folder]) / max(len(structured), 1)
            named = re.search(rf"\b{version}\b", os.path.basename(folder), re.I)
            return share + (1 if named else 0) if share else 0
        gpo = _best(gpo_folders, gpo_score) if structured else None
        # A role may cover under half its STIG, so score by how much of the role belongs to this STIG.
        ansible = _best(list(ansible_sets), lambda p: len(ansible_sets[p] & set(rules)) / max(len(ansible_sets[p]), 1))
        overlap = lambda p: len(powerstig_sets[p] & set(rules)) / max(len(powerstig_sets[p]), 1)
        stigs.append({
            "name": f"{title} {version}", "xccdf": xccdf, "gpo": gpo, "windows": gpo is not None,
            "scap": scaps.get(bench, (None, None))[0], "scap_version": scaps.get(bench, (None, None))[1],
            "ansible": ansible, "powerstig": [p for p in powerstig_sets if overlap(p) >= 0.5],
        })
    return stigs


def newest_powerstig(folder):
    """The newest revision of each PowerStig STIG: WindowsClient-11-2.7.xml over WindowsClient-11-2.6.xml."""
    newest = {}
    for path in glob.glob(os.path.join(folder, "*.xml")):
        match = re.match(r"(.+)-(\d+(?:\.\d+)+)\.xml$", os.path.basename(path))
        if match and not path.endswith(".org.default.xml"):
            revision = tuple(int(n) for n in match.group(2).split("."))
            if match.group(1) not in newest or revision > newest[match.group(1)][0]:
                newest[match.group(1)] = (revision, path)
    return sorted(path for _, path in newest.values())


# --- what SCAP checks beyond the GPO, by OVAL test type --------------------------------------------

def scap_test_types(path):
    """Each benchmark rule's OVAL test types, by V-id."""
    root = ET.parse(path).getroot()
    tests = {}
    for element in root.iter():
        tag = element.tag.split("}")[-1]
        if tag.endswith("_test") and element.get("id"):
            tests[element.get("id")] = tag.replace("_test", "")
    defs, extends = {}, {}
    for element in root.iter():
        if element.tag.split("}")[-1] == "definition" and element.get("id"):
            defs.setdefault(element.get("id").rsplit(":", 1)[-1], set()).update(c.get("test_ref") for c in element.iter() if c.get("test_ref"))
            extends.setdefault(element.get("id").rsplit(":", 1)[-1], set()).update(c.get("definition_ref").rsplit(":", 1)[-1] for c in element.iter() if c.get("definition_ref"))
    out = {}
    for group in root.iter():
        if group.tag.split("}")[-1] != "Group":
            continue
        vid = re.search(r"(V-\d+)", group.get("id", ""))
        if not vid:
            continue
        refs = {r.get("name") for r in group.iter() if r.tag.split("}")[-1] == "check-content-ref" and r.get("name")}
        types, seen = set(), set()
        pending = [ref.rsplit(":", 1)[-1] for ref in refs]
        while pending:
            number = pending.pop()
            if number in seen:
                continue
            seen.add(number)
            for test in defs.get(number, ()):
                types.add(tests.get(test, "?"))
            pending.extend(extends.get(number, ()))
        out[vid.group(1)] = types
    return out


def beyond_gpo(name, xccdf, gpo_folder, scap, powerstig_files):
    rules = manual_rules(xccdf)
    asks = {rid: wanted(r) for rid, r in rules.items()}
    settings = gpo_settings(gpo_folder)
    gpo = {rid for rid, keys in asks.items() if keys and keys & settings}
    types = scap_test_types(scap)
    extra = (set(types) & set(rules)) - gpo
    tally = Counter()
    for rid in extra:
        for t in types[rid]:
            tally[t] += 1
    print(f"\n## {name}: {len(extra)} rules SCAP checks that the GPO does not set; OVAL test types:")
    print(dict(tally.most_common()))
    ps, _ = powerstig_ids(powerstig_files)
    nobody = set(rules) - gpo - set(types)
    print(f"rules no DISA source covers: {len(nobody)}; of those PowerStig structures: {len(nobody & ps)}")
    for rid in sorted(nobody & ps):
        print("   ", rid, rules[rid]["title"][:100])


def describe(stig):
    """Which source paired with the STIG, for the reader to check the pairing."""
    print(f"\n# {stig['name']}")
    for source in ("xccdf", "gpo", "scap", "ansible"):
        if stig[source]:
            extra = f" ({stig['scap_version']})" if source == "scap" else ""
            print(f"  {source}: {os.path.relpath(stig[source], DATA)}{extra}")
    if stig["powerstig"]:
        print("  powerstig:", ", ".join(os.path.basename(p) for p in stig["powerstig"]))


def main():
    global DATA, POWERSTIG
    DATA, POWERSTIG = sys.argv[1], sys.argv[2]
    stigs = discover(DATA, POWERSTIG)
    for stig in stigs:
        describe(stig)
        report(stig["name"], stig["xccdf"], gpo_folder=stig["gpo"], scap=stig["scap"], ansible=stig["ansible"],
               powerstig_files=stig["powerstig"], windows=stig["windows"])
    for stig in stigs:
        if stig["gpo"] and stig["scap"]:
            beyond_gpo(stig["name"], stig["xccdf"], stig["gpo"], stig["scap"], stig["powerstig"])


if __name__ == "__main__":
    main()
