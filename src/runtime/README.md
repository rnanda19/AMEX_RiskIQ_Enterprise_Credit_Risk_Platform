# src/runtime - notebook runtime (WARP limits + temperature monitor)

Copied unchanged from Corporate Credit Risk IQ (`src/runtime/`), the owner's own runtime files:

| File | What it does |
|---|---|
| `nb_runtime.py` | thread caps, 92% CPU and RAM caps, process priority, and a 20 s cooling hold after each 10 minutes of continuous running, taken only when a CPU/GPU/RAM/laptop sensor reads 50 C or more |
| `temp_monitor.py` | small always-on-top temperature window (orange at 50 C, red blinking at 60 C) |
| `temp_sources.py` | sensor readers used by the monitor |

Use at the top of a notebook (optional - the committed notebooks were not re-executed, so their saved outputs are
unchanged; add this cell before the next laptop run):

```python
import sys
sys.path.insert(0, str(PROJECT_ROOT / "src" / "runtime"))
try:
    import nb_runtime
    rt = nb_runtime.start(monitor=True)   # thread cap, 92% RAM/CPU caps, launches the temperature monitor
except Exception as e:                     # runtime is optional: the notebook runs the same without it
    print(f"nb_runtime not available: {e}")
...
rt.tick("after stage X")                   # 20 s hold only after 10 min AND a sensor >= 50 C
```

The runtime only changes how fast and how safely a notebook runs on the laptop, never its results.
