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
COPY bot.py sources.py overrides.json face_yunet.onnx ./
VOLUME /data
CMD ["python", "-u", "bot.py"]
