"""
JARVIS — System Monitor
═══════════════════════

Provides real-time system resource monitoring using psutil.
Also tracks JARVIS process health and agent activity statistics.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any

import psutil

from core.logger import get_logger

log = get_logger(__name__)


class SystemMonitor:
    """Real-time system resource monitor."""

    def get_snapshot(self) -> dict[str, Any]:
        """Capture a complete system metrics snapshot."""
        cpu = psutil.cpu_percent(interval=0.1)
        cpu_per_core = psutil.cpu_percent(interval=None, percpu=True)
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        battery = psutil.sensors_battery()
        net = psutil.net_io_counters()
        boot_time = datetime.fromtimestamp(psutil.boot_time(), tz=timezone.utc)
        uptime_hours = (time.time() - psutil.boot_time()) / 3600

        # JARVIS process stats
        try:
            jarvis_proc = psutil.Process()
            jarvis_cpu = jarvis_proc.cpu_percent(interval=None)
            jarvis_mem_mb = jarvis_proc.memory_info().rss / 1e6
            jarvis_threads = jarvis_proc.num_threads()
        except Exception:
            jarvis_cpu = 0.0
            jarvis_mem_mb = 0.0
            jarvis_threads = 0

        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "cpu": {
                "percent": cpu,
                "per_core": cpu_per_core,
                "count": psutil.cpu_count(),
            },
            "memory": {
                "total_gb": round(mem.total / 1e9, 2),
                "used_gb": round(mem.used / 1e9, 2),
                "available_gb": round(mem.available / 1e9, 2),
                "percent": mem.percent,
            },
            "disk": {
                "total_gb": round(disk.total / 1e9, 1),
                "used_gb": round(disk.used / 1e9, 1),
                "free_gb": round(disk.free / 1e9, 1),
                "percent": disk.percent,
            },
            "battery": {
                "percent": battery.percent if battery else None,
                "plugged": battery.power_plugged if battery else None,
                "minutes_left": battery.secsleft / 60 if battery and battery.secsleft > 0 else None,
            },
            "network": {
                "bytes_sent_mb": round(net.bytes_sent / 1e6, 1),
                "bytes_recv_mb": round(net.bytes_recv / 1e6, 1),
            },
            "system": {
                "boot_time": boot_time.isoformat(),
                "uptime_hours": round(uptime_hours, 1),
            },
            "jarvis_process": {
                "cpu_percent": jarvis_cpu,
                "memory_mb": round(jarvis_mem_mb, 1),
                "threads": jarvis_threads,
            },
        }

    def get_top_processes(self, limit: int = 10) -> list[dict[str, Any]]:
        """Return top CPU/RAM consuming processes."""
        procs = []
        for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
            try:
                procs.append({
                    "pid": proc.info["pid"],
                    "name": proc.info["name"],
                    "cpu_percent": proc.info["cpu_percent"] or 0,
                    "memory_percent": round(proc.info["memory_percent"] or 0, 2),
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        return sorted(procs, key=lambda x: x["cpu_percent"], reverse=True)[:limit]


# ── Global Singleton ──────────────────────────────────────────────────────────
system_monitor = SystemMonitor()
