"""Fetch the newest quarter of DISA's STIG content without fixed file names (#256).

python3 -I 0256-fetch-disa.py <out dir> [--all | --match REGEX] [--library Month_Year]

DISA publishes no listing a script can read (the downloads page loads it from a Salesforce API, and
the host refuses directory listings), so every name is derived from what DISA does publish:
  - the newest U_SRG-STIG_Library_<Month>_<Year>.zip, found by trying months back from today;
  - each manual STIG's name and version, from that zip's member list (read by range requests);
  - the GPO package, named for the library's month and year;
  - each STIG's SCAP benchmark and Ansible content, tried from its version down within its major
    version, since a benchmark can lag its STIG.
By default it fetches the STIGs that have SCAP or Ansible content, plus the GPO package; --all takes
every manual STIG, --match those whose file name matches. Each zip is unpacked into its own folder,
nested zips too, and manifest.json records what was found. 0252-coverage.py reads the result.
"""
import argparse
import calendar
import concurrent.futures
import datetime
import io
import json
import os
import re
import struct
import sys
import time
import urllib.error
import urllib.request
import zipfile
import zlib

BASE = "https://dl.dod.cyber.mil/wp-content/uploads/stigs/zip/"
HEADERS = {"User-Agent": "Mozilla/5.0"}


# --- HTTP ----------------------------------------------------------------------------------------

def _open(request, timeout, tries=5):
    """urlopen, retrying connection failures; an HTTP error (a 404) is an answer, not a failure."""
    for attempt in range(tries):
        try:
            return urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, OSError):
            if attempt == tries - 1:
                raise
            time.sleep(2 ** attempt)


def head(name):
    """(size, Last-Modified) when the file exists, else None."""
    request = urllib.request.Request(BASE + name, method="HEAD", headers=HEADERS)
    try:
        with _open(request, 60) as response:
            return int(response.headers.get("Content-Length", 0)), response.headers.get("Last-Modified")
    except urllib.error.HTTPError:
        return None


def get(name, start=None, end=None):
    headers = dict(HEADERS)
    if start is not None:
        headers["Range"] = f"bytes={start}-" + ("" if end is None else str(end))
    with _open(urllib.request.Request(BASE + name, headers=headers), 300) as response:
        return response.read()


# --- the library: members by range requests ------------------------------------------------------

def members(name, size):
    """{member: (method, compressed size, local header offset)} from the zip's central directory."""
    tail = get(name, max(0, size - 65536 - 22))
    eocd = tail.rfind(b"PK\x05\x06")
    cd_size, cd_offset = struct.unpack("<II", tail[eocd + 12:eocd + 20])
    if cd_offset == 0xFFFFFFFF:  # zip64
        locator = tail.rfind(b"PK\x06\x07")
        record = struct.unpack("<Q", tail[locator + 8:locator + 16])[0]
        cd_size, cd_offset = struct.unpack("<QQ", get(name, record, record + 55)[40:56])
    cd, out, i = get(name, cd_offset, cd_offset + cd_size - 1), {}, 0
    while cd[i:i + 4] == b"PK\x01\x02":
        method, = struct.unpack("<H", cd[i + 10:i + 12])
        csize, = struct.unpack("<I", cd[i + 20:i + 24])
        n, m, k = struct.unpack("<HHH", cd[i + 28:i + 34])
        offset, = struct.unpack("<I", cd[i + 42:i + 46])
        out[cd[i + 46:i + 46 + n].decode("utf-8", "replace")] = (method, csize, offset)
        i += 46 + n + m + k
    return out


def member_bytes(name, entry):
    method, csize, offset = entry
    n, m = struct.unpack("<HH", get(name, offset, offset + 29)[26:30])
    data = get(name, offset + 30 + n + m, offset + 30 + n + m + csize - 1)
    return zlib.decompress(data, -15) if method == 8 else data


def newest_library(today, given=None):
    """(file name, month name, year) of the newest library zip, trying months back from today."""
    if given:
        month, year = given.split("_")
        return f"U_SRG-STIG_Library_{month}_{year}.zip", month, int(year)
    for back in range(13):
        year, index = divmod(today.year * 12 + today.month - 1 - back, 12)
        month = calendar.month_name[index + 1]
        name = f"U_SRG-STIG_Library_{month}_{year}.zip"
        if head(name):
            return name, month, year
    raise SystemExit("no SRG-STIG library found in the last year")


# --- SCAP and Ansible: tried from the STIG's version down ----------------------------------------

STIG_ZIP = re.compile(r"^(U_.+)_V(\d+)R(\d+)_STIG\.zip$")


def companions(stig_zip):
    """{"scap": file, "ansible": file} that exist for one manual STIG zip."""
    match = STIG_ZIP.match(stig_zip)
    if not match:  # date-named STIGs (Y26M10) have no versioned benchmarks to try
        return {}
    product, version, release = match.group(1), int(match.group(2)), int(match.group(3))
    found = {}
    for kind, suffix in (("scap", "STIG_SCAP_1-3_Benchmark.zip"), ("ansible", "STIG_Ansible.zip")):
        for r in range(release, 0, -1):
            name = f"{product}_V{version}R{r}_{suffix}"
            if head(name):
                found[kind] = name
                break
    return found


# --- STIGs the GPO package has a folder for ------------------------------------------------------

NOT_PRODUCT = {"dod", "ms", "stig", "and", "dc", "u", "can", "lts"}


def _words(text):
    return {w for w in re.split(r"[^a-z0-9]+", text.lower()) if len(w) > 2 and w not in NOT_PRODUCT}


def gpo_folders(data):
    """The GPO package's product folders: "DoD Mozilla Firefox v6r9"."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return sorted({n.split("/")[0] for n in archive.namelist() if "/GPOs/" in n})


def has_gpo(stig_zip, folders):
    """Whether a folder carries the STIG's version and shares a product word with its name.

    This only chooses what to download; 0252-coverage.py pairs a STIG with its folder by content.
    """
    match = STIG_ZIP.match(stig_zip)
    if not match:
        return False
    version = f"v{match.group(2)}r{match.group(3)}"
    return any(re.search(rf"\b{version}\b", f, re.I) and _words(match.group(1)) & _words(f) for f in folders)


# --- unpacking -----------------------------------------------------------------------------------

def unpack(data, folder):
    """Unpack a zip into folder, and each zip inside it into a folder named for it."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for info in archive.infolist():
            target = os.path.realpath(os.path.join(folder, info.filename))
            if not target.startswith(os.path.realpath(folder) + os.sep):
                continue  # a path that would land outside the folder
            if info.is_dir():
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            content = archive.read(info)
            if info.filename.lower().endswith(".zip"):
                unpack(content, target[:-4])
            else:
                with open(target, "wb") as handle:
                    handle.write(content)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out")
    choose = parser.add_mutually_exclusive_group()
    choose.add_argument("--all", action="store_true", help="every manual STIG in the library")
    choose.add_argument("--match", help="manual STIG zips whose name matches this regex")
    parser.add_argument("--library", help="Month_Year of a library other than the newest")
    args = parser.parse_args()

    library, month, year = newest_library(datetime.date.today(), args.library)
    size, modified = head(library)
    out = os.path.join(args.out, f"{month}_{year}")
    os.makedirs(out, exist_ok=True)
    print(f"{library}: {size:,} bytes, Last-Modified {modified}")

    entries = members(library, size)
    stigs = sorted(m for m in entries if m.endswith("_STIG.zip"))
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        found = dict(zip(stigs, pool.map(companions, stigs)))

    gpo = f"U_STIG_GPO_Package_{month}_{year}.zip"
    gpo_data = get(gpo) if head(gpo) else None
    folders = gpo_folders(gpo_data) if gpo_data else []
    if args.all:
        chosen = stigs
    elif args.match:
        chosen = [s for s in stigs if re.search(args.match, s, re.I)]
    else:
        chosen = [s for s in stigs if found[s] or has_gpo(s, folders)]

    manifest = {"library": library, "last_modified": modified, "stigs": {}}
    for stig in chosen:
        unpack(member_bytes(library, entries[stig]), os.path.join(out, stig[:-4]))
        for name in found[stig].values():
            unpack(get(name), os.path.join(out, name[:-4]))
        manifest["stigs"][stig] = found[stig]
        print(f"  {stig}: {', '.join(found[stig].values()) or 'manual only'}")

    if gpo_data:
        unpack(gpo_data, os.path.join(out, gpo[:-4]))
        manifest["gpo_package"] = gpo
        print(f"  {gpo}")
    else:
        print(f"  no {gpo}", file=sys.stderr)

    manifest["companions"] = {s: c for s, c in found.items() if c}
    with open(os.path.join(out, "manifest.json"), "w") as handle:
        json.dump(manifest, handle, indent=2)
    print(f"{len(chosen)} STIGs into {out}")


if __name__ == "__main__":
    main()
