#!/usr/bin/env python3
"""Plan channel 1 for a reset at RESET_ISO: order the reruns by time of day (reorder_reruns.py),
start the timed final pass so it ends ~10 min before the Dec 18 8:12 PM pre-show, write
ersatztv/channel1.yaml (build_channel1.py) and run.html (gen_run.py)."""
import subprocess, sys, os, shutil, datetime as dt
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
reset = sys.argv[1]
END = dt.datetime(2026, 12, 18, 20, 2)
shutil.copy('ersatztv/reruns.yaml', '/tmp/reruns.base.yaml')
start = dt.datetime(2026, 12, 13, 1, 21)
for _ in range(6):
    shutil.copy('/tmp/reruns.base.yaml', 'ersatztv/reruns.yaml')
    subprocess.run([sys.executable, 'tools/reorder_reruns.py', start.isoformat()], check=True, capture_output=True)
    out = subprocess.run([sys.executable, 'tools/build_channel1.py', reset, start.isoformat()], check=True,
                         capture_output=True, text=True, env=dict(os.environ, PLAN_ONLY='1')).stdout
    total = float([l for l in out.splitlines() if l.startswith('PASS_TOTAL')][0].split()[1])
    new = (END - dt.timedelta(seconds=total)).replace(second=0, microsecond=0)
    if new == start: break
    start = new
subprocess.run([sys.executable, 'tools/build_channel1.py', reset, start.isoformat()], check=True)
subprocess.run([sys.executable, 'tools/gen_run.py'], check=True)
