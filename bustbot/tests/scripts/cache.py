"""Disk cache: expired entries are dropped on load, and saves are spaced out."""
import json, os, sys, tempfile, time
os.environ.update(CACHE_FILE=tempfile.mktemp(), FEEDBACK_FILE=tempfile.mktemp())
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
import sources as S
path = os.environ["CACHE_FILE"]
json.dump({"old": [time.time() - 9 * 86400, 1], "new": [time.time(), 2], "junk": {"a": 1}}, open(path, "w"))
s = S.Sources(None, "k", None)
assert set(s._disk) == {"new"}, s._disk
s._disk["a"] = [time.time(), 1]; s._save_disk()
s._disk["b"] = [time.time(), 1]; s._save_disk()
on = json.load(open(path)); assert "a" in on and "b" not in on, on.keys()
s.flush_disk(force=True); assert "b" in json.load(open(path))
print("ok")
