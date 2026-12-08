#!/usr/bin/env python3
"""Summarise surefire XML reports at the end of the Travis log.

Prints per-module test counts, a TOTAL line, and one line per skipped test
with the reason (the @Disabled/@Ignore value, or the comment above it).
Kept Python 3.4 compatible (Travis trusty image): no f-strings, no ** glob.
"""
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

EXCLUDED_MODULES = [
    (
        "spring-cloud-function-samples/function-sample-kotlin-web",
        "depends on spring-cloud-function-kotlin:3.2.2-SNAPSHOT and "
        "spring-cloud-function-web/context:3.2.1-SNAPSHOT, which no public "
        "repository serves any more (dependency resolution fails)",
    ),
]

def find_reports():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in (".git", "node_modules")]
        if not dirpath.endswith(os.path.join("target", "surefire-reports")):
            continue
        for name in sorted(filenames):
            if name.startswith("TEST-") and name.endswith(".xml"):
                yield os.path.join(dirpath, name)


def module_of(path):
    rel = os.path.relpath(path, ROOT)
    return rel.split(os.sep + "target" + os.sep)[0]


def find_source(module, classname):
    rel = classname.split("$")[0].replace(".", os.sep)
    for sub in ("src/test/java", "src/test/kotlin"):
        for ext in (".java", ".kt"):
            cand = os.path.join(ROOT, module, sub, rel + ext)
            if os.path.exists(cand):
                return cand
    return None


ANNOT = re.compile(r'@(Disabled|Ignore)\b(?:\s*\(\s*(?:value\s*=\s*)?"((?:[^"\\]|\\.)*)")?')


def reason_from_source(module, classname, method):
    src = find_source(module, classname)
    if src is None:
        return None
    try:
        with open(src, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except (IOError, OSError):
        return None
    meth_re = re.compile(r"\b(void|fun)\s+" + re.escape(method) + r"\s*\(")
    idx = None
    for i, line in enumerate(lines):
        if meth_re.search(line):
            idx = i
            break
    candidates = []
    if idx is not None:
        candidates = list(range(idx - 1, max(idx - 8, -1), -1))
    else:
        # class-level annotation
        for i, line in enumerate(lines):
            if re.search(r"\bclass\s+" + re.escape(classname.split(".")[-1].split("$")[-1]), line):
                candidates = list(range(i - 1, max(i - 10, -1), -1))
                break
    for j in candidates:
        m = ANNOT.search(lines[j])
        if m:
            text = (m.group(2) or "").strip()
            if text:
                return "@%s(\"%s\") at %s:%d" % (m.group(1), text, os.path.relpath(src, ROOT), j + 1)
            # look for a comment just above or on the same line
            for k in (j, j - 1, j - 2):
                if 0 <= k < len(lines):
                    c = re.search(r"//\s*(.+)$", lines[k])
                    if c:
                        return "@%s at %s:%d, comment: %s" % (
                            m.group(1), os.path.relpath(src, ROOT), j + 1, c.group(1).strip())
            return "upstream @%s at %s:%d" % (m.group(1), os.path.relpath(src, ROOT), j + 1)
    return None


def main():
    modules = {}
    skipped = []
    failed = []
    for path in find_reports():
        mod = module_of(path)
        try:
            root = ET.parse(path).getroot()
        except ET.ParseError:
            continue
        stats = modules.setdefault(mod, [0, 0, 0, 0])
        for tc in root.iter("testcase"):
            stats[0] += 1
            cls = tc.get("classname", "")
            name = tc.get("name", "")
            sk = tc.find("skipped")
            if sk is not None:
                stats[3] += 1
                msg = (sk.get("message") or "").strip()
                src_reason = reason_from_source(mod, cls, name.split("(")[0].split("[")[0])
                reason = src_reason or msg or "skipped by the runner (no message)"
                skipped.append("%s#%s -- reason: %s" % (cls, name, reason))
            elif tc.find("failure") is not None:
                stats[1] += 1
                failed.append("%s#%s" % (cls, name))
            elif tc.find("error") is not None:
                stats[2] += 1
                failed.append("%s#%s" % (cls, name))
    print("")
    print("================ SEAL TEST REPORT (surefire XML) ================")
    total = [0, 0, 0, 0]
    for mod in sorted(modules):
        s = modules[mod]
        passed = s[0] - s[1] - s[2] - s[3]
        print("MODULE %s: tests=%d passed=%d failures=%d errors=%d skipped=%d"
              % (mod, s[0], passed, s[1], s[2], s[3]))
        for i in range(4):
            total[i] += s[i]
    for mod, why in EXCLUDED_MODULES:
        print("EXCLUDED MODULE %s -- reason: %s" % (mod, why))
    for f in failed:
        print("FAILED %s" % f)
    for s in skipped:
        print("SKIPPED %s" % s)
    tpassed = total[0] - total[1] - total[2] - total[3]
    print("TOTAL: modules=%d tests=%d passed=%d failures=%d errors=%d skipped=%d"
          % (len(modules), total[0], tpassed, total[1], total[2], total[3]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
