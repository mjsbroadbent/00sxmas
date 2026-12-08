FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Face recognition model (OpenCV Zoo SFace, Apache-2.0, ~37 MB): too big for the repo, so fetched here
# and checked against a known hash.
RUN python - <<'PY'
import hashlib, urllib.request
url = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx"
data = urllib.request.urlopen(url, timeout=120).read()
assert hashlib.sha256(data).hexdigest() == "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79", "SFace model hash mismatch"
open("/app/face_sface.onnx", "wb").write(data)
PY
# Age estimation model (DEX VGG-16 on IMDB-WIKI, ONNX Model Zoo, Apache-2.0, ~540 MB): ranks a few recent
# photo candidates so a throwback photo in a new article loses to a genuinely recent one.
RUN python - <<'PY'
import hashlib, urllib.request
url = "https://media.githubusercontent.com/media/onnx/models/main/validated/vision/body_analysis/age_gender/models/vgg_ilsvrc_16_age_imdb_wiki.onnx"
h = hashlib.sha256()
with urllib.request.urlopen(url, timeout=600) as r, open("/app/age_dex.onnx", "wb") as f:
    while chunk := r.read(1 << 20):
        h.update(chunk)
        f.write(chunk)
assert h.hexdigest() == "de4ee80ac6d7cb98143896e0bb153b569409b893e7256b09fbbfb1f858f899e8", "age model hash mismatch"
PY
COPY bot.py sources.py overrides.json face_yunet.onnx busted.png fresh.png ./
VOLUME /data
CMD ["python", "-u", "bot.py"]
