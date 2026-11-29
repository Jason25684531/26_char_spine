"""各工作目錄的部件狀態一覽（計數方法與 v12_compare 相同：metadata.json 的 status）。python scripts/part_status.py <工作目錄>..."""
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
for d in sys.argv[1:]:
    m = json.loads((Path(d) / "metadata.json").read_text(encoding="utf-8"))
    st = {}
    for p in m["parts"]:
        st.setdefault(p["status"], []).append(p["name"])
    logs = (m.get("seethrough") or {}).get("parts", {})
    print(Path(d).name, "| manual", len(st.get("needs_manual", [])), st.get("needs_manual", []), "| st", st.get("st_repaired", []),
          "| auto", st.get("auto_repaired", []))
    for n, log in logs.items():
        print("   ", n, "→", str(log.get("result"))[:150])
