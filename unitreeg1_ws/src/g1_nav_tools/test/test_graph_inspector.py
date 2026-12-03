import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "graph_inspector.py"
SPEC = importlib.util.spec_from_file_location("graph_inspector", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_empty_selection_reports_every_discovered_name():
    entries = MODULE.selected_entries({"/z": ["Z"], "/a": ["A"]}, [])
    assert entries == [
        {"name": "/a", "types": ["A"], "present": True},
        {"name": "/z", "types": ["Z"], "present": True},
    ]


def test_requested_selection_preserves_missing_names_and_sorts_types():
    entries = MODULE.selected_entries(
        {"/present": ["TypeB", "TypeA"]}, ["/missing", "/present"]
    )
    assert entries == [
        {"name": "/missing", "types": [], "present": False},
        {"name": "/present", "types": ["TypeA", "TypeB"], "present": True},
    ]
