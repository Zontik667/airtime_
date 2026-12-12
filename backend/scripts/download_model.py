"""Install the MediaPipe pose model into backend/models.

Default: the official Pose Landmarker bundle from Google's model server.
--from-npm: if that server is unreachable, assemble a bundle from the models in
Google's npm package @mediapipe/pose (needs npm).
"""
import shutil
import subprocess
import sys
import tarfile
import tempfile
import types
import urllib.request
import zipfile
from pathlib import Path

DEST = Path(__file__).resolve().parent.parent / "models"
URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
       "pose_landmarker_{v}/float16/latest/pose_landmarker_{v}.task")


def official(v: str):
    out = DEST / f"pose_landmarker_{v}.task"
    tmp = out.with_suffix(".part")
    with urllib.request.urlopen(URL.format(v=v), timeout=60) as r, tmp.open("wb") as f:
        shutil.copyfileobj(r, f)
    tmp.replace(out)


def from_npm(v: str):
    try:
        from mediapipe.tasks.cc.metadata.python import _pywrap_metadata_version  # noqa
    except ImportError:   # some wheels omit this helper; it only reports a version
        stub = types.ModuleType("_pywrap_metadata_version")
        stub.GetMinimumMetadataParserVersion = lambda buf: "1.0.0"
        for name in ("mediapipe.tasks.cc", "mediapipe.tasks.cc.metadata",
                     "mediapipe.tasks.cc.metadata.python"):
            sys.modules[name] = types.ModuleType(name)
        sys.modules[name]._pywrap_metadata_version = stub
    from mediapipe.tasks.python.metadata.metadata_writers import metadata_writer as mw

    def with_meta(data: bytes, mean: float, std: float) -> bytes:
        w = mw.MetadataWriter.create(bytearray(data))
        w.add_general_info("pose")
        w.add_image_input(norm_mean=[mean] * 3, norm_std=[std] * 3)
        return bytes(w.populate()[0])

    with tempfile.TemporaryDirectory() as td:
        npm = shutil.which("npm")
        if not npm:
            raise SystemExit("npm is required for --from-npm (install Node.js).")
        subprocess.run([npm, "pack", "@mediapipe/pose@0.5.1675469404"], cwd=td, check=True)
        with tarfile.open(next(Path(td).glob("*.tgz"))) as tar:
            read = lambda n: tar.extractfile(f"package/{n}").read()
            det = with_meta(read("pose_solution_packed_assets.data"), 127.5, 127.5)
            lm = with_meta(read(f"pose_landmark_{v}.tflite"), 0.0, 255.0)
    with zipfile.ZipFile(DEST / f"pose_landmarker_{v}.task", "w") as z:
        for name, data in (("pose_detector.tflite", det),
                           ("pose_landmarks_detector.tflite", lm)):
            info = zipfile.ZipInfo(name)
            # pad the header so the model starts on a 64-byte boundary
            pad = -(z.fp.tell() + 30 + len(name) + 4) % 64
            info.extra = b"\xfe\xca" + pad.to_bytes(2, "little") + bytes(pad)
            z.writestr(info, data)


if __name__ == "__main__":
    DEST.mkdir(exist_ok=True)
    for variant in ("full", "lite"):
        if "--from-npm" in sys.argv:
            from_npm(variant)
            continue
        try:
            official(variant)
        except OSError as e:
            print(f"Official download failed ({e}); trying the npm package.")
            from_npm(variant)
    print("Model installed in", DEST)
