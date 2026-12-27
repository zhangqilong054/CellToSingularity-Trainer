"""Read-only live verification of dynamic event currency config (standalone core)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "standalone"))
from bridge_client import MonoBridge  # noqa: E402
from trainer_core import TrainerCore  # noqa: E402

pid = int(sys.argv[1]) if len(sys.argv) > 1 else 42796
bridge = MonoBridge(pid, ROOT / "standalone" / "mono_bridge.dll")
core = TrainerCore(bridge)
core.connect()
print("READY", core.ready, "PID", core.pid)
cfg = core.symbols.get("event_cfg")
print("CFG", cfg)
info = core.refresh_event_config(force=True)
print("INFO", {k: v for k, v in info.items()})
print("ACTIVE", [it.id for it in core.active_items()])
print("SCENE", core.scene_kind())
print("ROW_VALUES", core.row_values())
print("MONITOR", core.monitor_text())
probe = core.probe_data() or {}
for row in probe.get("slots", []):
    print("SLOT", row["slot"], row["name"], row["value"], "|", row["note"])
core.disconnect()
print("VERIFY_READONLY_DONE")
