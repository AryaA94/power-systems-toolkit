"""Download the IEEE 14-bus case and convert it to this project's CSV format.

Source: MATPOWER ``data/case14.m`` at release tag 8.1, which MATPOWER converted
from the IEEE Common Data Format file in the University of Washington Power
Systems Test Case Archive. The download is checked against a SHA-256 hash, so
the CSVs can only be regenerated from exactly the file they came from.

Usage:
    python scripts/fetch_case14.py            # download, verify, write CSVs
    python scripts/fetch_case14.py --check    # also fail if the CSVs in git differ

Only source data is written here. Assumed values (base kV, branch ratings,
subtransient reactances) live in the hand-written data/case14/assumed_*.csv.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/MATPOWER/matpower/8.1/data/case14.m"
SHA256 = "2ffc4e1b734ae6c5e92dbe68b4e36010ed695a4bbcc4d065c74c4fbc39fcf3c1"

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "case14.m"
OUT = ROOT / "data" / "case14"

TYPES = {1: "pq", 2: "pv", 3: "slack"}


def download() -> bytes:
    if RAW.exists():
        data = RAW.read_bytes()
    else:
        with urllib.request.urlopen(URL, timeout=60) as resp:
            data = resp.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256:
        sys.exit(f"checksum mismatch for {URL}\n  expected {SHA256}\n  got      {digest}")
    RAW.parent.mkdir(parents=True, exist_ok=True)
    RAW.write_bytes(data)
    return data


def matrix(text: str, name: str) -> list[list[float]]:
    block = re.search(rf"mpc\.{name}\s*=\s*\[(.*?)\];", text, re.S)
    if block is None:
        raise ValueError(f"mpc.{name} not found")
    rows = []
    for line in block.group(1).splitlines():
        line = line.split("%")[0].strip().rstrip(";")
        if line:
            rows.append([float(v) for v in line.split()])
    return rows


def g(x: float) -> str:
    """Shortest exact text for a number read from the source file."""
    return f"{x:.10g}"


def convert(text: str) -> dict[str, str]:
    base_mva = float(re.search(r"mpc\.baseMVA\s*=\s*([\d.]+)", text).group(1))
    names_block = re.search(r"mpc\.bus_name\s*=\s*\{(.*?)\};", text, re.S).group(1)
    names = [" ".join(n.split()) for n in re.findall(r"'([^']*)'", names_block)]

    files = {"system.csv": f"key,value\nname,IEEE 14-bus (MATPOWER case14 at tag 8.1)\nbase_mva,{g(base_mva)}\n"}

    bus_lines = ["bus_id,name,type,base_kv,vm_pu,va_deg,gs_mw,bs_mvar,vmin_pu,vmax_pu"]
    load_lines = ["bus_id,p_mw,q_mvar"]
    for row, name in zip(matrix(text, "bus"), names, strict=True):
        bid, btype, pd, qd, gs, bs, _area, vm, va, kv, _zone, vmax, vmin = row
        bus_lines.append(
            ",".join([str(int(bid)), name, TYPES[int(btype)], g(kv), g(vm), g(va), g(gs), g(bs), g(vmin), g(vmax)])
        )
        if pd or qd:
            load_lines.append(f"{int(bid)},{g(pd)},{g(qd)}")

    gen_lines = ["bus_id,p_mw,q_mvar,vset_pu,qmin_mvar,qmax_mvar,mbase_mva,in_service"]
    for row in matrix(text, "gen"):
        bid, pg, qg, qmax, qmin, vg, mbase, status = row[:8]
        gen_lines.append(",".join([str(int(bid)), g(pg), g(qg), g(vg), g(qmin), g(qmax), g(mbase), str(int(status))]))

    br_lines = ["from_bus,to_bus,r_pu,x_pu,b_pu,tap,shift_deg,in_service,rate_mva"]
    for row in matrix(text, "branch"):
        f, t, r, x, b, rate_a, _rb, _rc, ratio, angle, status = row[:11]
        tap = ratio if ratio != 0 else 1.0
        br_lines.append(
            ",".join([str(int(f)), str(int(t)), g(r), g(x), g(b), g(tap), g(angle), str(int(status)), g(rate_a)])
        )

    files["bus.csv"] = "\n".join(bus_lines) + "\n"
    files["load.csv"] = "\n".join(load_lines) + "\n"
    files["gen.csv"] = "\n".join(gen_lines) + "\n"
    files["branch.csv"] = "\n".join(br_lines) + "\n"
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if committed CSVs differ from a fresh conversion")
    args = parser.parse_args()

    files = convert(download().decode("utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    changed = []
    for name, content in files.items():
        path = OUT / name
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            changed.append(name)
            path.write_text(content, encoding="utf-8")
    print(f"sha256 OK ({SHA256[:12]}...). Wrote {len(files)} files to {OUT.relative_to(ROOT)}.")
    if args.check and changed:
        sys.exit(f"CSV files differed from the source and were rewritten: {changed}")


if __name__ == "__main__":
    main()
