#!/usr/bin/env python3
"""Find films whose picture is the wrong shape or has black bars baked in.

For every video it reads the stored size and shape flag, then looks at frames
from several points in the film to find the real picture area. It flags:

  NO SHAPE FLAG  DVD-size file with no aspect flag, so its true shape is a guess
  BARS           black bars that are part of the picture (they shrink it on a TV
                 when they sit inside other bars)
  BORDER ALL ROUND  bars on all four sides once shown on a 16:9 screen
  CHECK SHAPE    picture fills a 4:3 frame, or its shape is unusual

A test can't know that a face is squished, so with --stills it saves one frame
per flagged film drawn as 4:3, as flagged, and 16:9. Pick the one where round
things look round.

  python3 aspectcheck.py "/mnt/media/Movies/Christmas on Mars (2008)"
  python3 aspectcheck.py /mnt/media/Movies --stills /tmp/aspect

Read-only: it never changes a film. Uses ffmpeg/ffprobe from PATH, or the
linuxserver/ffmpeg Docker image.
"""
import argparse, json, os, re, shutil, subprocess, sys

EXTS = {".mkv", ".mp4", ".m4v", ".avi", ".mov", ".mpg", ".mpeg", ".ts", ".webm"}
SCREEN = 16 / 9
COMMON = [4 / 3, 1.375, 1.66, 16 / 9, 1.85, 2.0, 2.20, 2.35, 2.40]
MIN_BAR = 0.012         # ignore edges thinner than this share of the frame


def run(tool, args, mounts):
    if shutil.which(tool):
        cmd = [tool]
    else:
        cmd = ["docker", "run", "--rm", "--user", f"{os.getuid()}:{os.getgid()}"]
        for m in mounts:
            cmd += ["-v", f"{m}:{m}"]
        cmd += ["--entrypoint", tool, "linuxserver/ffmpeg"]
    return subprocess.run(cmd + args, capture_output=True, text=True, errors="replace")


def ratio(text):
    m = re.fullmatch(r"(\d+):(\d+)", text or "")
    return int(m[1]) / int(m[2]) if m and int(m[1]) and int(m[2]) else None


def probe(path):
    p = run("ffprobe", ["-v", "error", "-print_format", "json", "-show_format",
                        "-show_streams", "-select_streams", "V:0", path], [os.path.dirname(path)])
    if p.returncode:
        raise RuntimeError(p.stderr.strip()[-200:] or "ffprobe failed")
    data = json.loads(p.stdout)
    if not data.get("streams"):
        raise RuntimeError("no video track")
    v = data["streams"][0]
    return v["width"], v["height"], ratio(v.get("sample_aspect_ratio")), float(data["format"].get("duration", 0))


def picture_box(path, w, h, dur, samples):
    """Union of the non-black area over all sample points: (left, top, right, bottom)."""
    box = None
    for i in range(samples):
        at = dur * (0.1 + 0.8 * i / max(1, samples - 1))
        p = run("ffmpeg", ["-hide_banner", "-nostats", "-ss", f"{at:.1f}", "-i", path, "-t", "2", "-an", "-sn",
                           "-vf", "cropdetect=limit=0.094:round=2:reset=0", "-f", "null", "-"],
                [os.path.dirname(path)])
        found = re.findall(r"crop=(-?\d+):(-?\d+):(\d+):(\d+)", p.stderr)
        if not found:
            continue
        cw, ch, x, y = map(int, found[-1])
        if cw <= 0 or ch <= 0:      # fully black sample
            continue
        b = (x, y, x + cw, y + ch)
        box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
    return box


def judge(w, h, sar, box):
    """Return (displayed ratio, picture ratio, flags)."""
    px = sar or 1.0
    shown = w * px / h
    left, top, right, bottom = box[0], box[1], w - box[2], h - box[3]
    pic = (box[2] - box[0]) * px / (box[3] - box[1])
    flags = []
    if sar in (None, 1.0) and w in (704, 720) and h in (480, 576):
        flags.append("NO SHAPE FLAG")
    tb, lr = (top + bottom) / h > MIN_BAR, (left + right) / w > MIN_BAR
    if tb:
        flags.append(f"BARS top {top} bottom {bottom}")
    if lr:
        flags.append(f"BARS left {left} right {right}")
    # Bars the TV adds on the other axis turn baked-in bars into a full border.
    if (tb and (lr or shown < SCREEN * 0.98)) or (lr and shown > SCREEN * 1.02):
        flags.append("BORDER ALL ROUND")
    if min(abs(pic / c - 1) for c in COMMON) > 0.03:
        flags.append("CHECK SHAPE (unusual)")
    elif h in (480, 576) and sar and sar != 1 and abs(shown / (4 / 3) - 1) < 0.03 and not tb and not lr:
        flags.append("CHECK SHAPE (4:3 DVD, fine if the film really is 4:3)")
    return shown, pic, flags


def still(path, dur, shown, dest):
    parts = "".join(f"[s{i}]scale={round(480 * r / 2) * 2}:480,setsar=1[o{i}];" for i, r in enumerate((4 / 3, shown, SCREEN)))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    p = run("ffmpeg", ["-v", "error", "-y", "-ss", f"{dur * 0.3:.1f}", "-i", path, "-filter_complex",
                       f"[0:V:0]thumbnail=100,split=3[s0][s1][s2];{parts}[o0][o1][o2]hstack=3",
                       "-frames:v", "1", dest], [os.path.dirname(path), os.path.dirname(dest)])
    if p.returncode:
        print(f"    still failed: {p.stderr.strip()[-200:]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", help="video files or folders")
    ap.add_argument("--samples", type=int, default=8, help="points to look at per film (default 8)")
    ap.add_argument("--stills", metavar="DIR", help="save a comparison picture for each flagged film")
    a = ap.parse_args()
    files = []
    for p in map(os.path.abspath, a.paths):
        if os.path.isfile(p):
            files.append(p)
        elif os.path.isdir(p):
            files += [os.path.join(d, f) for d, _, fs in os.walk(p) for f in fs if os.path.splitext(f)[1].lower() in EXTS]
        else:
            sys.exit(f"not found: {p}")
    flagged = failed = 0
    for f in sorted(files):
        name = os.path.splitext(os.path.basename(f))[0]
        try:
            w, h, sar, dur = probe(f)
            box = picture_box(f, w, h, dur, a.samples)
            if not box:
                raise RuntimeError("no picture found in any sample")
        except (RuntimeError, ValueError, KeyError) as e:
            failed += 1
            print(f"FAIL  {name}: {e}", flush=True)
            continue
        shown, pic, flags = judge(w, h, sar, box)
        flagged += bool(flags)
        print(f"{'CHECK' if flags else 'ok   '} {name}: {w}x{h}, shown {shown:.2f}, picture {pic:.2f}"
              + (f"  <- {'; '.join(flags)}" if flags else ""), flush=True)
        if flags and a.stills:
            still(f, dur, shown, os.path.join(os.path.abspath(a.stills), name + ".jpg"))
    print(f"\n{len(files)} checked, {flagged} to look at, {failed} failed")


if __name__ == "__main__":
    main()
