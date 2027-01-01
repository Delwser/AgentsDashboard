"""How busy this PC is, for the Conversa page. Only numbers: no program, file or person's name."""
from __future__ import annotations

import os
import subprocess
from typing import Dict, List, Optional

import psutil

GB = 1024 ** 3


def _nvidia() -> str:
    """NVIDIA's own program, which comes with the driver. Without it, no card is told."""
    try:
        return subprocess.run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                               "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _number(text: str) -> Optional[float]:
    try:
        return float(text)
    except ValueError:
        return None  # "[N/A]"


def cards() -> List[Dict]:
    cards = []
    for line in _nvidia().splitlines():
        parts = [p.strip() for p in line.rsplit(",", 4)]
        if len(parts) == 5:
            use, used, total, heat = map(_number, parts[1:])
            cards.append({"nome": parts[0], "uso_%": use, "memória_usada_GB": used and round(used / 1024, 1),
                          "memória_total_GB": total and round(total / 1024, 1), "temperatura_°C": heat})
    return cards


def read() -> Dict:
    memory, disks = psutil.virtual_memory(), []
    for d in psutil.disk_partitions():
        try:
            if "fixed" in d.opts:
                use = psutil.disk_usage(d.mountpoint)
                disks.append({"disco": d.mountpoint, "livre_GB": round(use.free / GB), "total_GB": round(use.total / GB)})
        except OSError:
            pass  # locked or going away
    return {"processador": {"uso_%": psutil.cpu_percent(0.5), "núcleos": psutil.cpu_count(logical=False)},
            "memória": {"usada_GB": round((memory.total - memory.available) / GB, 1), "total_GB": round(memory.total / GB, 1)},
            "discos": disks, "placas_de_vídeo": cards()}
