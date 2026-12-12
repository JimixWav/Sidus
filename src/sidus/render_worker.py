"""Subprocess entry point: render one job described by a JSON file, then exit hard."""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path

from . import config
from .adapters.base import RenderProtocol


def run(job: dict) -> dict:
    import soundfile

    from .adapters.serum1 import Serum1Host
    from .adapters.serum2 import Serum2Host
    from .adapters.vital import VitalHost

    hosts = {"serum1": Serum1Host, "serum2": Serum2Host, "vital": VitalHost}
    plugin = job["plugin"]
    if plugin not in hosts:
        raise ValueError(f"unknown plugin {plugin!r}")
    protocol = RenderProtocol(**job["protocol"])
    t0 = time.perf_counter()
    host = hosts[plugin](config.load()[plugin]["vst3"], protocol, Path(job["result"]).parent)
    t1 = time.perf_counter()
    timings = {"plugin_s": t1 - t0}
    info: dict = {"read_back": None, "timings": timings}
    for take, out in enumerate(job["outs"]):
        t2 = time.perf_counter()
        read_back = None
        if job["preset"]:
            preset = Path(job["preset"])
            apply = host.apply_fst if preset.suffix.lower() == ".fst" else host.apply_preset
            read_back = asdict(apply(preset))
        else:
            host.apply_init()
        t3 = time.perf_counter()
        audio = host.render()
        t4 = time.perf_counter()
        # Float WAV keeps peaks above 0 dBFS intact; loudness is dealt with later.
        soundfile.write(out, audio, protocol.sample_rate, subtype="FLOAT")
        if take == 0:
            info["read_back"] = read_back
            timings |= {"state_s": t3 - t2, "render_s": t4 - t3}
    return {"ok": True, "info": info}


def main() -> None:
    job = json.loads(Path(sys.argv[1]).read_text())
    try:
        outcome = run(job)
    except Exception as exc:
        outcome = {"ok": False, "reason": f"{type(exc).__name__}: {exc}"}
    Path(job["result"]).write_text(json.dumps(outcome))
    sys.stdout.flush()
    sys.stderr.flush()
    # Plugins may crash while the interpreter shuts down: skip the teardown.
    os._exit(0)


if __name__ == "__main__":
    main()
