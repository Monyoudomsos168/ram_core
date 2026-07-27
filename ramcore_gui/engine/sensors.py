"""Live system telemetry: CPU load, memory, and best-effort temperatures.

Windows has no universal temperature API. We probe three sources once at start
and then poll only the ones that answered:

1. ``nvidia-smi``  — NVIDIA GPU temp / utilisation / VRAM / power.
2. LibreHardwareMonitor's WMI namespace — CPU package temps, if the user
   happens to run LHM.
3. ``MSAcpi_ThermalZoneTemperature`` — an ACPI thermal zone; frequently
   unimplemented, and usually not the CPU die.

When none answer, the GUI says so plainly rather than inventing a number.
"""

from __future__ import annotations

import shutil
import time

import psutil
from PySide6.QtCore import QThread, Signal

from .winquery import json_rows as _json_rows, powershell as _powershell, run as _run

#: Temperatures move slowly and each probe costs a subprocess — poll them at
#: 1/4 the rate of the cheap psutil counters.
_TEMP_EVERY = 4


# --------------------------------------------------------------- sources ---

class NvidiaSmi:
    """NVIDIA GPU telemetry."""

    name = "nvidia-smi"
    _QUERY = ("name,temperature.gpu,utilization.gpu,"
              "memory.used,memory.total,power.draw")

    def available(self) -> bool:
        return shutil.which("nvidia-smi") is not None and _run(
            ["nvidia-smi", "-L"], timeout=5.0) is not None

    def read(self) -> list[dict]:
        raw = _run(["nvidia-smi", f"--query-gpu={self._QUERY}",
                    "--format=csv,noheader,nounits"], timeout=5.0)
        if not raw:
            return []

        def num(text):
            try:
                return float(text)
            except ValueError:
                return None

        gpus = []
        for line in raw.strip().splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 6:
                continue
            gpus.append({
                "name": parts[0],
                "temp": num(parts[1]),
                "util": num(parts[2]),
                "mem_used": num(parts[3]),    # MiB
                "mem_total": num(parts[4]),   # MiB
                "power": num(parts[5]),       # W
            })
        return gpus


class LibreHardwareMonitor:
    """CPU/GPU temps from a running LibreHardwareMonitor (or OpenHardwareMonitor)."""

    name = "LibreHardwareMonitor"
    _NAMESPACES = ("root/LibreHardwareMonitor", "root/OpenHardwareMonitor")

    def __init__(self):
        self._namespace = None

    def _script(self, namespace: str) -> str:
        return (f"Get-CimInstance -Namespace {namespace} -ClassName Sensor "
                f"-ErrorAction Stop | Where-Object {{ $_.SensorType -eq "
                f"'Temperature' }} | Select-Object Name,Value | "
                f"ConvertTo-Json -Compress")

    def available(self) -> bool:
        for ns in self._NAMESPACES:
            if _json_rows(_powershell(self._script(ns))):
                self._namespace = ns
                self.name = ns.split("/")[-1]
                return True
        return False

    def read(self) -> dict[str, float]:
        if not self._namespace:
            return {}
        out = {}
        for row in _json_rows(_powershell(self._script(self._namespace))):
            label, value = row.get("Name"), row.get("Value")
            if label and isinstance(value, (int, float)):
                out[str(label)] = float(value)
        return out


class AcpiThermalZone:
    """Motherboard ACPI thermal zone — coarse, and often not implemented."""

    name = "ACPI thermal zone"
    _SCRIPT = ("Get-CimInstance -Namespace root/WMI -ClassName "
               "MSAcpi_ThermalZoneTemperature -ErrorAction Stop | "
               "Select-Object InstanceName,CurrentTemperature | "
               "ConvertTo-Json -Compress")

    def available(self) -> bool:
        return bool(_json_rows(_powershell(self._SCRIPT)))

    def read(self) -> dict[str, float]:
        out = {}
        for i, row in enumerate(_json_rows(_powershell(self._SCRIPT))):
            raw = row.get("CurrentTemperature")
            if not isinstance(raw, (int, float)):
                continue
            celsius = raw / 10.0 - 273.15   # tenths of a Kelvin
            if -50 < celsius < 150:
                out[f"Thermal zone {i}"] = celsius
        return out


# --------------------------------------------------------------- sampler ---

class TelemetrySampler(QThread):
    """Emits a system snapshot roughly once per second."""

    #: See module docstring for the payload shape.
    sample = Signal(dict)
    #: Emitted once after probing, with a human-readable source name or "".
    sourcesResolved = Signal(str)

    def __init__(self, interval_ms: int = 1000, parent=None):
        super().__init__(parent)
        self._interval = interval_ms / 1000.0
        self._stopping = False
        self._nvidia: NvidiaSmi | None = None
        self._temp_source = None
        self._gpus: list[dict] = []
        self._temps: dict[str, float] = {}

    def stop(self) -> None:
        self._stopping = True

    def _probe(self) -> None:
        nvidia = NvidiaSmi()
        if nvidia.available():
            self._nvidia = nvidia

        for candidate in (LibreHardwareMonitor(), AcpiThermalZone()):
            if self._stopping:
                return
            try:
                if candidate.available():
                    self._temp_source = candidate
                    break
            except Exception:  # noqa: BLE001
                continue

        names = []
        if self._nvidia:
            names.append(self._nvidia.name)
        if self._temp_source:
            names.append(self._temp_source.name)
        self.sourcesResolved.emit(" + ".join(names))

    def run(self) -> None:  # noqa: D102
        psutil.cpu_percent(percpu=True)   # prime the delta-based counter

        # Publish CPU and memory before probing sensors. Probing shells out to
        # PowerShell and can take seconds; doing it first would leave the
        # dashboard blank for that whole time on every launch.
        self.msleep(200)                  # let the CPU counter accumulate a delta
        try:
            self.sample.emit(self._snapshot(1))
        except Exception:  # noqa: BLE001
            pass
        self._probe()

        counter = 0
        while not self._stopping:
            started = time.time()
            try:
                self.sample.emit(self._snapshot(counter))
            except Exception:  # noqa: BLE001 — telemetry must never kill the app
                pass
            counter += 1
            # Sleep in slices so Stop is responsive.
            while not self._stopping and time.time() - started < self._interval:
                self.msleep(50)

    def _snapshot(self, counter: int) -> dict:
        # percpu=True always returns a list, but the signature also allows a
        # bare float — normalise so the averaging below is unambiguous.
        per_core = psutil.cpu_percent(percpu=True)
        if not isinstance(per_core, list):
            per_core = [float(per_core)]
        virtual = psutil.virtual_memory()
        swap = psutil.swap_memory()

        if counter % _TEMP_EVERY == 0:
            if self._nvidia:
                self._gpus = self._nvidia.read()
            if self._temp_source:
                self._temps = self._temp_source.read()

        temps = dict(self._temps)
        for i, gpu in enumerate(self._gpus):
            if gpu.get("temp") is not None:
                label = gpu["name"] if len(self._gpus) == 1 else f"{gpu['name']} #{i}"
                temps[label] = gpu["temp"]

        try:
            freq = psutil.cpu_freq()
            freq_mhz = freq.current if freq else None
        except Exception:  # noqa: BLE001 — unsupported on some hosts
            freq_mhz = None

        return {
            "cpu_percent": sum(per_core) / len(per_core) if per_core else 0.0,
            "cpu_per_core": per_core,
            "cpu_freq_mhz": freq_mhz,
            "ram_used": virtual.used,
            "ram_total": virtual.total,
            "ram_percent": virtual.percent,
            "swap_used": swap.used,
            "swap_total": swap.total,
            "temps": temps,
            "gpus": list(self._gpus),
            "has_temps": bool(temps),
        }
