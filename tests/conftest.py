from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CASE14 = ROOT / "data" / "case14"
THREE_BUS = ROOT / "data" / "three_bus"


def write_case(folder: Path, bus: str, branch: str, gen: str = "", load: str = "", base_mva: float = 100) -> Path:
    """Write a tiny case folder from CSV text (header line included)."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "system.csv").write_text(f"key,value\nname,test\nbase_mva,{base_mva}\n")
    (folder / "bus.csv").write_text(bus.strip() + "\n")
    (folder / "branch.csv").write_text(branch.strip() + "\n")
    if gen:
        (folder / "gen.csv").write_text(gen.strip() + "\n")
    if load:
        (folder / "load.csv").write_text(load.strip() + "\n")
    return folder


@pytest.fixture
def case_writer(tmp_path):
    def _write(**kwargs):
        return write_case(tmp_path / "case", **kwargs)

    return _write
