#!/usr/bin/env python3
"""Fetch and normalize the Christmas music videos / TV moments in xmas_clips.txt.

Each clip is downloaded at 480p or less with yt-dlp, then encoded exactly like
the ad breaks (adbreaks.py): 640x480, 29.97 fps, H.264 SDR, AAC, -23 LUFS.
Output: <out>/Xmas Reruns - S03Exx - <title>.mp4   (80s E01-E19, 90s E21-E39)

  python3 xmas_clips.py --list xmas_clips.txt --ytdlp ~/bin/yt-dlp \
      --work /mnt/media/Ephemera/_adbreak-sources/clips \
      --out "/mnt/media/Ephemera/Xmas Reruns/Season 03"
"""
import argparse, os, re, shutil, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import adbreaks as ab


def safe(t):
    return re.sub(r'[\\/:*?"<>|]', "", t).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ytdlp", default="yt-dlp")
    a = ap.parse_args()
    a.work, a.out = os.path.abspath(a.work), os.path.abspath(a.out)
    os.makedirs(a.work, exist_ok=True)
    os.makedirs(a.out, exist_ok=True)
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        ab.USE_DOCKER, ab.MOUNTS = True, [a.work, a.out]
    rows = []
    for line in open(a.list, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#"):
            dec, ep, vid, title = (x.strip() for x in line.split("|", 3))
            rows.append((dec, int(ep), vid, title))
    done = []
    for dec, ep, vid, title in rows:
        dest = os.path.join(a.out, f"Xmas Reruns - S03E{ep:02d} - {safe(title)}.mp4")
        if not os.path.exists(dest):
            src = os.path.join(a.work, f"{vid}.mp4")
            if not os.path.exists(src):
                print(f"downloading {title}")
                r = subprocess.run([os.path.expanduser(a.ytdlp), "-q", "--no-warnings",
                                    "-f", "bv*[vcodec^=avc1][height<=480]+ba[ext=m4a]/bv*[height<=480]+ba/b[height<=480]/b",
                                    "--merge-output-format", "mp4", "-o", src,
                                    f"https://www.youtube.com/watch?v={vid}"])
                if r.returncode != 0 or not os.path.exists(src):
                    print(f"  !! download failed: {title} ({vid})")
                    continue
            info = ab.probe(src)
            crop, aspect = ab.crop_for(src, info)
            print(f"encoding {title} ({info['dur']:.0f} s)")
            ab.encode([(src, 0.0, info["dur"], info, crop, aspect)], dest)
        done.append((ep, ab.probe(dest)["dur"], os.path.basename(dest)))
    print("\nepisode\tseconds\tfile")
    for ep, d, n in done:
        print(f"S03E{ep:02d}\t{d:.2f}\t{n}")
    print(f"{len(done)} of {len(rows)} clips ready, {sum(d for _, d, _ in done) / 60:.1f} min total")


if __name__ == "__main__":
    main()
