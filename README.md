# RamCore

A Windows GUI for stress-testing a machine's CPU, GPU and memory, with a live
dashboard.

Pages: **Dashboard** · **Stress test** · **Memory** · **System** · **Log**

## ⚠️ Read this first

RamCore deliberately drives hardware to 100%. While a run is in progress the
machine gets hot, the fans spin up, and the system feels slow. On hardware with
marginal cooling, a failing fan or an aggressive overclock, sustained full load
can cause thermal throttling, crashes, shutdowns or damage. Unsaved work in
other applications may be lost if the system becomes unstable.

Run it only on hardware you own or are authorised to test. Prefer a time limit
over an unlimited run, and watch the temperatures.

The app shows this warning once and will not start a run until it is accepted.

## What it does

| Load | What it drives | Needs |
|---|---|---|
| **CPU** | One worker process per logical core in a tight arithmetic loop | — |
| **GPU compute** | OpenCL fused-multiply-add, transcendental and bandwidth kernels | `pyopencl` + an OpenCL GPU |
| **GPU 3D** | Offscreen OpenGL pipeline: instanced cubes with a heavy fragment shader | `glfw`, `PyOpenGL` |
| **GPU decode** | Loops hardware video decode to saturate NVDEC | `pynvvideocodec` + NVIDIA GPU |
| **Memory** | Allocates a random amount of RAM, makes it resident, holds it, frees it | — |

Any load whose dependency is missing is **skipped with a reason in the Log**,
never a crash — so the app is useful on a machine with no discrete GPU.

The **System** page dumps the full OpenCL and OpenGL capability report and can
copy or save it as text.

## Running from source

```powershell
pip install PySide6 psutil numpy pyopencl glfw PyOpenGL
python run_gui.py
```

`PySide6` and `psutil` are required. Everything else is optional and only
affects which loads are available.

## Building the Windows executable

```powershell
.\packaging\build.ps1            # -> dist\RamCore\RamCore.exe
.\packaging\build.ps1 -Clean     # rebuild from scratch
.\packaging\build.ps1 -OneFile   # single .exe instead of a folder
```

Needs `pip install pyinstaller`. Pillow is used, if present, for a
multi-resolution icon.

**Ship the whole `dist\RamCore` folder** (zip it) — the `.exe` alone will not
run. The default one-dir layout is deliberate: RamCore spawns one process per
CPU worker, and a one-file build re-runs the bootloader for every child, which
is slower and harder to debug. `-OneFile` is there if a single file matters
more than startup time.

## Troubleshooting

Run the built-in diagnostic — it works in the packaged build, which has no
console:

```powershell
.\dist\RamCore\RamCore.exe --selftest
```

It writes a capability report to `%TEMP%\ramcore-selftest.txt` and states, per
optional load, whether it is available and why not.

### Temperatures show "not available"

Windows exposes no standard temperature API. RamCore reads what it can find:

- **NVIDIA GPUs** — automatic, via `nvidia-smi`.
- **CPU / motherboard** — install and run
  [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor);
  RamCore picks its readings up automatically.

Without either, RamCore says so rather than inventing a number. Watch the run
yourself in that case.

## The original command-line scripts

The GUI is a front end to the same logic; the CLI scripts still work standalone:

- `cpucore.py` — CPU load
- `ramcore.py` — memory allocation loop
- `stress_all.py` — combined CPU + GPU load and capability report

## Layout

```
ramcore_gui/
  app.py            entry point (--selftest lives here too)
  mainwindow.py     nav rail, run bar, page wiring
  theme.py          colour tokens + stylesheet
  engine/
    workers.py      the stress loops, one process each
    controller.py   process orchestration, metrics aggregation
    sensors.py      live CPU/RAM/temperature telemetry
    sysinfo.py      OpenCL/OpenGL capability report (out of process)
  widgets/          chart, cards, controls, icons, nav rail
  pages/            dashboard, stress, memory, system, log
packaging/          PyInstaller spec, icon generator, build script
```

## Licence

Provided as-is, with no warranty. You are responsible for the hardware you run
it on.
