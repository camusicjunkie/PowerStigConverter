"""How DISA's Linux Ansible roles are built (#260).

Run under WSL: python3 -I 0260-disa-ansible-roles.py <data dir>
For every DISA Ansible role in the data dir (0256-fetch-disa.py's output), counts its rules, tasks,
the modules they call, how many shell out, and how its values and toggles are laid out.
"""
import glob
import os
import re
import sys
from collections import Counter

import importlib.util

import yaml  # PyYAML, which ansible-core installs


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(os.path.dirname(os.path.abspath(__file__)), file))
    module_ = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module_)
    return module_


cov = _load("coverage", "0252-coverage.py")
oval = _load("oval", "0259-oval-desired-state.py")

TASK_KEYS = {"name", "when", "register", "changed_when", "failed_when", "check_mode", "notify", "tags", "become",
             "ignore_errors", "loop", "with_items", "vars", "no_log", "args", "environment", "until", "retries",
             "delay", "block", "rescue", "always", "listen", "loop_control", "delegate_to", "run_once"}
SHELL = {"shell", "command", "ansible.builtin.shell", "ansible.builtin.command", "raw", "script"}


def module(task):
    return next((k for k in task if k not in TASK_KEYS), None)


def report(main):
    role = os.path.dirname(os.path.dirname(main))
    text = open(main, encoding="utf-8").read()
    tasks = [t for t in yaml.safe_load(text) or [] if isinstance(t, dict)]
    modules = Counter(module(t) for t in tasks)
    rules = set(re.findall(r"^# R-(\d+)", text, re.M))
    defaults = yaml.safe_load(open(os.path.join(role, "defaults", "main.yml"), encoding="utf-8")) or {}
    toggles = [k for k in defaults if k.endswith("_Manage")]
    values = [k for k in defaults if not k.endswith("_Manage")]
    shell = sum(n for m, n in modules.items() if m in SHELL)
    guarded = sum(1 for t in tasks if module(t) in SHELL and ("changed_when" in t or "creates" in str(t.get("args", ""))))
    fqcn = sum(n for m, n in modules.items() if m and "." in m)
    unmanaged = sum(1 for t in tasks if "_Manage" not in str(t.get("when", "")))

    print(f"\n## {os.path.basename(role)}: {len(rules)} rules, {len(tasks)} tasks")
    print(f"  toggles {len(toggles)}, values {len(values)}; tasks not behind a toggle: {unmanaged}")
    print(f"  shell or command: {shell} ({shell * 100 // max(len(tasks), 1)}%), of those with changed_when: {guarded}")
    print(f"  fully qualified module names: {fqcn} of {len(tasks)}")
    print("  modules:", dict(modules.most_common(14)))
    site = [p for p in glob.glob(os.path.join(os.path.dirname(os.path.dirname(role)), "*.yml"))]
    for path in site:
        play = yaml.safe_load(open(path, encoding="utf-8"))
        if isinstance(play, list) and play and "hosts" in play[0]:
            print(f"  {os.path.basename(path)}: hosts={play[0]['hosts']!r}")
    callbacks = glob.glob(os.path.join(role, "callback_plugins", "*.py"))
    if callbacks:
        print("  callback plugins:", [os.path.basename(c) for c in callbacks])


def literal_line(pattern):
    """The config line a textfilecontent54 pattern asks for, or None where it is more than whitespace and anchors.

    '^[\\s]*space_left_action[\\s]*=[\\s]*email[\\s]*$' -> 'space_left_action = email'
    """
    line = re.sub(r"\(\?i\)|^\^|\$$", "", pattern.strip())
    line = re.sub(r"\[\\s\][*+]|\\s[*+]|\[ \\t\][*+]|\[\[:space:\]\][*+]", " ", line)
    line = re.sub(r"\\([.=/\-:#])", r"\1", line)
    if re.search(r"[\[\](){}|*+?^$\\]", line):
        return None
    return re.sub(r"\s+", " ", line).strip() or None


KEY_CAPTURE = re.compile(r"^(?:\(\?i\))?\^?(?:\\s\*|\[\\s\]\*)?(?:\(\?i\))?([A-Za-z_][\w.-]*)(?:\(\?-i\))?"
                         r"(?:\\s\*=\\s\*|\[ \\t\]\+|\\s\+|\\s\*:\\s\*)\(")


def file_writer(path, pattern):
    """The writer a file-content test needs, from its file and pattern; None where only a regex will do."""
    if literal_line(pattern):
        return "config line"
    if re.search(r"audit\.rules|audit/rules\.d", path):
        return "audit rule"
    if re.search(r"/etc/default/grub|/boot/loader|grub2?\.cfg", path):
        return "kernel or boot argument"
    if path.endswith("fstab"):
        return "mount option"
    if KEY_CAPTURE.match(pattern):
        return "key and value"
    if re.match(r"\^\\\[[\w.-]+\\?\]", pattern):
        return "section of an INI file"
    return None


def regenerate(stig):
    """What SCAP's OVAL gives for the STIG, and the rules it checks that DISA's role leaves out."""
    rules = cov.manual_rules(stig["xccdf"])
    data = oval.Oval(stig["scap"])
    tests = {rid: t for rid, t in data.rule_tests().items() if rid in rules}
    by_rule, by_type = Counter(), Counter()
    if any(oval.local(t) == "registry_test" for found in tests.values() for t, _ in found):
        return  # a Windows STIG: #259 covers those
    lines = Counter()
    for rid, found in tests.items():
        verdicts = []
        for test, negated in found:
            kind, verdict, _ = oval.classify(data, test, negated)
            if kind == "textfilecontent54":
                obj = data.parts(test, "object")
                get = lambda *names: next((c.text or "" for c in obj if oval.local(c) in names), "") if obj is not None else ""
                writer = file_writer(get("filepath", "path", "filename"), get("pattern"))
                lines[writer or "only a regular expression"] += 1
                if writer:
                    verdict = "line"
            by_type[(kind, "settable" if verdict in oval.SETTABLE or verdict == "line" else verdict)] += 1
            verdicts.append(verdict)
        settable = oval.SETTABLE | {"line"}
        by_rule["OVAL state is the desired state" if verdicts and all(v in settable for v in verdicts)
                else "pattern or query" if verdicts else "no test"] += 1
    print(f"\n## {stig['name']}: SCAP ({stig['scap_version']}) checks {len(tests)} of {len(rules)} rules")
    print("  rules:", dict(by_rule))
    print("  file-content tests by the writer they need:", dict(lines.most_common()))
    kinds = Counter()
    for (kind, _), n in by_type.items():
        kinds[kind] += n
    for kind, n in kinds.most_common(10):
        split = {v: by_type[(kind, v)] for v in ("settable", "pattern", "exists", "query", "variable") if by_type[(kind, v)]}
        print(f"  {kind}: {split}")
    if stig["ansible"]:
        left = sorted(set(tests) - cov.ansible_ids(stig["ansible"]))
        organization = [r for r in left if re.search(r"organization|site|\[[^\]]*(server|address|host)[^\]]*\]",
                                                     rules[r]["check"] + rules[r]["fix"], re.I)]
        print(f"  SCAP checks, DISA's role leaves out: {len(left)}; naming an organization value or a "
              f"[placeholder]: {len(organization)}")
        for rid in left:
            print(f"    {rid} {rules[rid]['title'][:110]}")


if __name__ == "__main__":
    for main in sorted(glob.glob(os.path.join(sys.argv[1], "*_STIG_Ansible", "**", "roles", "*", "tasks", "main.yml"),
                                 recursive=True)):
        report(main)
    cov.DATA = sys.argv[1]
    for stig in cov.discover(cov.DATA):
        if stig["scap"] and not stig["gpo"]:
            regenerate(stig)
