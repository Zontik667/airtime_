"""Start AIRTIME ANALYZER: python run.py"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
env = ROOT / ".env"
if env.exists():
    for line in env.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())

models = Path(os.getenv("MODEL_DIR", ROOT / "backend" / "models"))
if not all((models / f"pose_landmarker_{v}.task").exists() for v in ("full", "lite")):
    print("Downloading the pose model (first run only)...")
    subprocess.run([sys.executable, str(ROOT / "backend" / "scripts" / "download_model.py")],
                   check=True)

sys.path.insert(0, str(ROOT / "backend"))
import uvicorn  # noqa: E402

host, port = os.getenv("HOST", "127.0.0.1"), int(os.getenv("PORT", "8000"))
print(f"Open http://localhost:{port}")
uvicorn.run("main:app", host=host, port=port, app_dir=str(ROOT / "backend"))
