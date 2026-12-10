#!/usr/bin/env python3
"""Build 80s/90s Christmas ad breaks for the reruns channel.

Downloads the commercial tapes listed in adbreaks_sources.txt from the
Internet Archive, cuts the long ones at black frames into 2.5-4.5 minute
breaks, and encodes every break the same way: 640x480 4:3, 29.97 fps,
H.264 8-bit SDR, AAC stereo 48 kHz, loudness-normalized to -23 LUFS,
with a short fade at each end.

Output files (ErsatzTV/Jellyfin episode names):
  <out>/Xmas Reruns - S02E01 - 80s Ad Break 01.mp4 ... (80s: E01-E29)
  <out>/Xmas Reruns - S02E31 - 90s Ad Break 01.mp4 ... (90s: E31-E59)

Safe to re-run: finished downloads and breaks are skipped.
Uses ffmpeg/ffprobe from PATH, or the linuxserver/ffmpeg Docker image.

  python3 adbreaks.py --sources adbreaks_sources.txt \
      --work /mnt/media/Ephemera/_adbreak-sources \
      --out "/mnt/media/Ephemera/Xmas Reruns/Season 02"
"""
import argparse, json, os, re, shutil, subprocess, sys, urllib.parse

MIN_LEN, TARGET_LEN, MAX_LEN = 150.0, 210.0, 270.0   # seconds per break
MAX_PER_DECADE = 29
FIRST_EP = {"80": 1, "90": 31}
EDGE = 0.4          # skip this much tape noise at the start/end of a source
FADE = 0.25
LUFS = -23

USE_DOCKER = False
MOUNTS = []


def tool(name, args):
    if USE_DOCKER:
        cmd = ["docker", "run", "--rm", "--user", f"{os.getuid()}:{os.getgid()}",
               "--entrypoint", name]
        for m in MOUNTS:
            cmd += ["-v", f"{m}:{m}"]
        return cmd + ["linuxserver/ffmpeg"] + args
    return [name] + args


def run(name, args, check=True):
    p = subprocess.run(tool(name, args), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if check and p.returncode != 0:
        sys.stderr.write(p.stderr[-3000:])
        raise SystemExit(f"{name} failed")
    return p


def probe(path):
    p = run("ffprobe", ["-v", "error", "-print_format", "json", "-show_format", "-show_streams", path])
    j = json.loads(p.stdout)
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    has_audio = any(s["codec_type"] == "audio" for s in j["streams"])
    sar = v.get("sample_aspect_ratio", "1:1")
    try:
        a, b = (int(x) for x in sar.split(":"))
        sar = a / b if a and b else 1.0
    except ValueError:
        sar = 1.0
    return {"dur": float(j["format"]["duration"]), "w": int(v["width"]), "h": int(v["height"]),
            "sar": sar, "audio": has_audio}


def detect_cuts(path, dur):
    """Midpoints of black gaps (plus silences if black gaps are scarce)."""
    p = run("ffmpeg", ["-hide_banner", "-nostats", "-i", path,
                       "-vf", "scale=160:-2,blackdetect=d=0.05:pix_th=0.12",
                       "-af", "silencedetect=n=-45dB:d=0.25", "-f", "null", "-"], check=False)
    black = [(float(a) + float(b)) / 2 for a, b in
             re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", p.stderr)]
    sil_s = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", p.stderr)]
    sil_e = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", p.stderr)]
    silence = [(a + b) / 2 for a, b in zip(sil_s, sil_e)]
    cuts = list(black)
    if len(black) < dur / 90:
        cuts += [s for s in silence if all(abs(s - c) > 1.0 for c in black)]
    return sorted(c for c in cuts if EDGE < c < dur - EDGE)


def pack(dur, cuts):
    """Choose cut points so every break lands between MIN_LEN and MAX_LEN."""
    out, pos = [], (cuts[0] if cuts and cuts[0] < 8 else EDGE)
    end = dur - EDGE
    while end - pos >= MIN_LEN:
        if end - pos <= MAX_LEN:
            out.append((pos, end))
            break
        cand = [c for c in cuts if pos + MIN_LEN <= c <= pos + MAX_LEN]
        nxt = min(cand, key=lambda c: abs(c - pos - TARGET_LEN)) if cand else pos + TARGET_LEN
        if end - nxt < MIN_LEN * 0.5 and cand:      # avoid a tiny leftover: take the latest cut
            nxt = max(cand)
        out.append((pos, nxt))
        pos = nxt
    return out


def crop_for(path, info):
    """Crop pillar/letterbox bars, return a filter prefix for this input."""
    start = min(30.0, info["dur"] / 3)
    p = run("ffmpeg", ["-hide_banner", "-nostats", "-ss", f"{start:.2f}", "-i", path, "-t", "20",
                       "-vf", "cropdetect=limit=40:round=2:reset=0", "-f", "null", "-"], check=False)
    m = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", p.stderr)
    w, h = info["w"], info["h"]
    if m:
        cw, ch, cx, cy = (int(x) for x in m[-1])
        if cw >= w * 0.5 and ch >= h * 0.5 and (cw < w * 0.92 or ch < h * 0.92):
            return f"crop={cw}:{ch}:{cx}:{cy},", cw * info["sar"] / ch
    return "", w * info["sar"] / h


def download(ident, fname, dest):
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    url = (f"https://archive.org/download/{urllib.parse.quote(ident)}/"
           f"{urllib.parse.quote(fname)}")
    print(f"  downloading {ident}/{fname}")
    tmp = dest + ".part"
    r = subprocess.run(["curl", "-fL", "--retry", "4", "-C", "-", "-sS", "-o", tmp, url])
    if r.returncode != 0:
        print(f"  !! download failed for {ident}/{fname}, skipping")
        return
    os.replace(tmp, dest)


def encode(pieces, dest):
    """pieces: list of (path, start, end, info, crop, aspect)."""
    args, filt, labels = ["-hide_banner", "-loglevel", "error", "-y"], [], []
    n = 0
    for path, s, e, info, crop, aspect in pieces:
        args += ["-ss", f"{s:.3f}", "-t", f"{e - s:.3f}", "-i", path]
        if aspect > 1.5:    # still widescreen after cropping: keep shape, letterbox
            scale = "scale=640:480:force_original_aspect_ratio=decrease,pad=640:480:(ow-iw)/2:(oh-ih)/2"
        else:               # 4:3 TV picture
            scale = "scale=640:480"
        filt.append(f"[{n}:v]{crop}yadif=deint=interlaced,{scale},setsar=1,"
                    f"fps=30000/1001,format=yuv420p[v{n}]")
        if info["audio"]:
            filt.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo[a{n}]")
            labels.append(f"[v{n}][a{n}]")
        else:
            filt.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{e - s:.3f}[a{n}]")
            labels.append(f"[v{n}][a{n}]")
        n += 1
    total = sum(e - s for _, s, e, *_ in pieces)
    fo = max(total - FADE, 0)
    filt.append("".join(labels) + f"concat=n={n}:v=1:a=1[cv][ca]")
    filt.append(f"[cv]fade=t=in:d={FADE},fade=t=out:st={fo:.3f}:d={FADE}[vo]")
    filt.append(f"[ca]afade=t=in:d={FADE},afade=t=out:st={fo:.3f}:d={FADE},"
                f"loudnorm=I={LUFS}:TP=-2:LRA=11,aresample=48000[ao]")
    tmp = dest + ".part.mp4"
    args += ["-filter_complex", ";".join(filt), "-map", "[vo]", "-map", "[ao]",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-profile:v", "high",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
             "-movflags", "+faststart", "-max_muxing_queue_size", "9999", tmp]
    run("ffmpeg", args)
    os.replace(tmp, dest)
    return total


def main():
    global USE_DOCKER, MOUNTS
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--plan-only", action="store_true", help="download + plan, do not encode")
    a = ap.parse_args()
    a.work, a.out = os.path.abspath(a.work), os.path.abspath(a.out)
    os.makedirs(a.work, exist_ok=True)
    os.makedirs(a.out, exist_ok=True)
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        USE_DOCKER, MOUNTS = True, [a.work, a.out]
        print("ffmpeg not on PATH, using the linuxserver/ffmpeg Docker image")

    rows = []
    for line in open(a.sources, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        dec, ident, fname, mode = (x.strip() for x in line.split("|"))
        rows.append((dec, ident, fname, mode))

    print(f"1/3 downloading {len(rows)} files to {a.work}")
    for dec, ident, fname, mode in rows:
        download(ident, fname, os.path.join(a.work, ident, fname))

    print("2/3 finding commercial boundaries")
    breaks = {"80": [], "90": []}          # decade -> list of (source label, pieces)
    singles = {"80": [], "90": []}
    for dec, ident, fname, mode in rows:
        path = os.path.join(a.work, ident, fname)
        if not os.path.exists(path):
            continue
        info = probe(path)
        crop, aspect = crop_for(path, info)
        if mode == "single" or info["dur"] < 60:
            singles[dec].append((path, 0.0, info["dur"], info, crop, aspect))
            continue
        if mode == "whole" and info["dur"] <= MAX_LEN + 60:
            breaks[dec].append((ident, [(path, 0.0, info["dur"], info, crop, aspect)]))
            continue
        spans = pack(info["dur"], detect_cuts(path, info["dur"]))
        print(f"  {ident}: {info['dur'] / 60:.1f} min -> {len(spans)} breaks")
        for s, e in spans:
            breaks[dec].append((ident, [(path, s, e, info, crop, aspect)]))
    for dec, items in singles.items():
        group, length = [], 0.0
        for it in items:
            group.append(it)
            length += it[2] - it[1]
            if length >= TARGET_LEN:
                breaks[dec].append(("singles", group))
                group, length = [], 0.0
        if group:
            if length >= 60 or not breaks[dec]:
                breaks[dec].append(("singles", group))
            else:                        # too short alone: lead off the first break
                src, pcs = breaks[dec][0]
                breaks[dec][0] = (src, group + pcs)

    print("3/3 encoding")
    summary = []
    for dec in ("80", "90"):
        # round-robin across sources so neighbouring breaks come from different tapes
        by_src = {}
        for src, pcs in breaks[dec]:
            by_src.setdefault(src, []).append(pcs)
        order = []
        while any(by_src.values()):
            for src in list(by_src):
                if by_src[src]:
                    order.append((src, by_src[src].pop(0)))
        if len(order) > MAX_PER_DECADE:
            print(f"  {dec}s: {len(order)} breaks found, keeping the first {MAX_PER_DECADE}")
            order = order[:MAX_PER_DECADE]
        for i, (src, pcs) in enumerate(order, 1):
            ep = FIRST_EP[dec] + i - 1
            name = f"Xmas Reruns - S02E{ep:02d} - {dec}s Ad Break {i:02d}.mp4"
            dest = os.path.join(a.out, name)
            length = sum(e - s for _, s, e, *_ in pcs)
            if a.plan_only:
                pass
            elif os.path.exists(dest):
                length = probe(dest)["dur"]
            else:
                print(f"  {name} ({length:.0f} s, from {src})")
                encode(pcs, dest)
                length = probe(dest)["dur"]
            summary.append((dec, ep, name, length, src))

    print("\nepisode\tseconds\tsource\tfile")
    for dec, ep, name, length, src in summary:
        print(f"S02E{ep:02d}\t{length:.2f}\t{src}\t{name}")
    for dec in ("80", "90"):
        ls = [x[3] for x in summary if x[0] == dec]
        if ls:
            print(f"{dec}s: {len(ls)} breaks, {sum(ls) / 60:.1f} min total, "
                  f"shortest {min(ls):.0f} s, longest {max(ls):.0f} s")


if __name__ == "__main__":
    main()
