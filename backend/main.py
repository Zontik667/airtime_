"""AIRTIME ANALYZER API."""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timezone
from pathlib import Path
from urllib.parse import urlparse

from fastapi import (Depends, FastAPI, File, Form, HTTPException, Request, Response,
                     UploadFile, WebSocket, WebSocketDisconnect)
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

import ai_coach
import auth
import camera_module
import progress_tracker
import video_processor
from airtime_detection import MAX_AIR_S, jump_height_cm
from database import TMP_DIR, VIDEO_DIR, get_db, init_db
from models import JumpResult, TrainingHistory, User, Video
from pose_detection import MODEL_DIR, model_path
from training_recommendations import SAFETY, recommendations

log = logging.getLogger("airtime")
MAX_UPLOAD = int(os.getenv("MAX_UPLOAD_MB", "300")) * 1024 * 1024
ALLOWED = {".mp4", ".mov", ".avi"}
TMP_TTL = 2 * 3600
FRONTEND = Path(__file__).resolve().parent.parent / "frontend" / "dist"

init_db()
app = FastAPI(title="AIRTIME ANALYZER")
executor = ThreadPoolExecutor(max_workers=1)
jobs: dict[str, dict] = {}
jobs_lock = threading.Lock()


def cleanup_tmp(max_age: float = TMP_TTL):
    """Uploaded videos that were not saved are removed after max_age seconds."""
    for d in TMP_DIR.iterdir():
        job = jobs.get(d.name)
        if job and job["status"] in ("queued", "processing"):
            continue
        if time.time() - d.stat().st_mtime > max_age:
            shutil.rmtree(d, ignore_errors=True)
            jobs.pop(d.name, None)


cleanup_tmp(0)


def _janitor():
    while True:
        time.sleep(600)
        cleanup_tmp()


threading.Thread(target=_janitor, daemon=True).start()


def same_origin(headers) -> bool:
    origin = headers.get("origin")
    if not origin:
        return True
    extra = os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    return urlparse(origin).netloc == headers.get("host") or origin in extra.split(",")


@app.middleware("http")
async def guard_origin(request: Request, call_next):
    if request.method not in ("GET", "HEAD", "OPTIONS") and not same_origin(request.headers):
        return JSONResponse({"detail": "Cross-origin request rejected."}, 403)
    return await call_next(request)


# ---------------------------------------------------------------- accounts
class Register(BaseModel):
    username: str = Field(min_length=2, max_length=40)
    email: str = Field(max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)


class Login(BaseModel):
    email: str
    password: str = Field(max_length=128)


def user_out(u: User | None):
    return {"id": u.id, "username": u.username, "email": u.email} if u else None


@app.post("/api/auth/register")
def register(body: Register, response: Response, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if db.scalar(select(User).where(or_(User.email == email,
                                        User.username == body.username.strip()))):
        raise HTTPException(409, "This email or username is already registered.")
    user = User(username=body.username.strip(), email=email,
                password_hash=auth.hash_password(body.password))
    db.add(user)
    db.commit()
    auth.start_session(db, response, user)
    return user_out(user)


@app.post("/api/auth/login")
def login(body: Login, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if not user or not auth.verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password.")
    auth.start_session(db, response, user)
    return user_out(user)


@app.post("/api/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    auth.end_session(db, request, response)
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: User | None = Depends(auth.optional_user)):
    return {"user": user_out(user)}


class DeleteAccount(BaseModel):
    password: str


@app.delete("/api/account")
def delete_account(body: DeleteAccount, response: Response,
                   user: User = Depends(auth.current_user),
                   db: Session = Depends(get_db)):
    if not auth.verify_password(body.password, user.password_hash):
        raise HTTPException(403, "Wrong password.")
    for v in db.scalars(select(Video).where(Video.user_id == user.id)):
        Path(v.file_path).unlink(missing_ok=True)
    db.delete(db.get(User, user.id))   # results, videos, sessions cascade
    db.commit()
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


# ---------------------------------------------------------------- video analysis
def _job_dir(job_id: str) -> Path:
    return TMP_DIR / job_id


def _job(job_id: str, need_done=False) -> dict:
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "This analysis has expired. Upload the video again.")
    if need_done and job["status"] != "done":
        raise HTTPException(409, "The analysis is not finished yet.")
    return job


def _run_job(job_id: str):
    job = jobs[job_id]
    d = _job_dir(job_id)
    src = job["source"]
    try:
        job["status"] = "processing"
        analysis = video_processor.analyze_video(
            src, job["info"], job["capture_fps"],
            lambda p: job.__setitem__("progress", p), job.get("person_id"))
        job["preview"] = video_processor.make_preview(src, d / "preview.mp4")
        job["analysis"] = analysis
        job["result"] = analysis.result
        job["progress"] = 1.0
        job["status"] = "done"
    except video_processor.VideoError as e:
        job.update(status="error", error=str(e))
    except RuntimeError as e:
        log.exception("analysis failed")
        job.update(status="error", error=str(e))
    except Exception:
        log.exception("analysis failed")
        job.update(status="error", error="Processing failed. See the server log.")


def _submit(job_id: str):
    jobs[job_id].update(status="queued", progress=0.0, error=None, result=None, analysis=None)
    executor.submit(_run_job, job_id)


@app.post("/api/videos")
def upload_video(file: UploadFile = File(...), capture_fps: float | None = Form(None)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(415, "Unsupported format. Upload an MP4, MOV or AVI file.")
    if capture_fps is not None and not 20 <= capture_fps <= 1000:
        raise HTTPException(422, "Capture FPS must be between 20 and 1000.")
    cleanup_tmp()
    with jobs_lock:
        if sum(j["status"] in ("queued", "processing") for j in jobs.values()) >= 4:
            raise HTTPException(429, "The server is busy. Try again in a minute.")
        job_id = secrets.token_urlsafe(16)
        jobs[job_id] = {"status": "uploading"}
    d = _job_dir(job_id)
    d.mkdir()
    src = d / f"source{ext}"
    try:
        size = 0
        with src.open("wb") as out:
            while chunk := file.file.read(1 << 20):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, f"File is larger than {MAX_UPLOAD >> 20} MB.")
                out.write(chunk)
        info = video_processor.video_info(src)
    except (HTTPException, video_processor.VideoError) as e:
        shutil.rmtree(d, ignore_errors=True)
        jobs.pop(job_id, None)
        if isinstance(e, HTTPException):
            raise
        raise HTTPException(422, str(e))
    jobs[job_id].update(source=src, info=info, capture_fps=capture_fps, preview=False,
                        filename=file.filename)
    _submit(job_id)
    return {"id": job_id, "info": info}


class Reanalyze(BaseModel):
    capture_fps: float | None = Field(None, ge=20, le=1000)


@app.post("/api/videos/{job_id}/reanalyze")
def reanalyze(job_id: str, body: Reanalyze):
    job = _job(job_id)
    if job["status"] in ("queued", "processing", "uploading"):
        raise HTTPException(409, "Analysis is already running.")
    job["capture_fps"] = body.capture_fps
    _submit(job_id)
    return {"id": job_id}


class PickPerson(BaseModel):
    person_id: int = Field(ge=0)


@app.post("/api/videos/{job_id}/person")
def pick_person(job_id: str, body: PickPerson):
    """Measure a different person from the same video (no new decoding)."""
    job = _job(job_id, need_done=True)
    analysis = job["analysis"]
    if analysis.track(body.person_id) is None:
        raise HTTPException(422, "Unknown person.")
    job["person_id"] = body.person_id
    job["result"] = analysis.select(body.person_id, manual=True)
    return {"id": job_id, "result": job["result"]}


@app.get("/api/videos/{job_id}")
def video_status(job_id: str):
    job = _job(job_id)
    return {"id": job_id, "status": job["status"], "progress": job.get("progress", 0),
            "error": job.get("error"), "info": job.get("info"),
            "preview": job.get("preview"), "result": job.get("result")}


@app.get("/api/videos/{job_id}/file")
def video_file(job_id: str):
    job = _job(job_id)
    d = _job_dir(job_id)
    path = d / "preview.mp4" if job.get("preview") else job["source"]
    return FileResponse(path, media_type="video/mp4" if path.suffix == ".mp4" else None)


@app.delete("/api/videos/{job_id}")
def discard_video(job_id: str):
    job = _job(job_id)
    if job["status"] in ("queued", "processing"):
        raise HTTPException(409, "Wait for processing to finish.")
    shutil.rmtree(_job_dir(job_id), ignore_errors=True)
    jobs.pop(job_id, None)
    return {"ok": True}


class Events(BaseModel):
    takeoff_frame: int = Field(ge=0)
    landing_frame: int = Field(ge=0)


def manual_jump(job: dict, ev: Events) -> dict:
    times = job["result"]["times"]
    if not ev.takeoff_frame < ev.landing_frame < len(times):
        raise HTTPException(422, "Landing must be after takeoff.")
    t0, t1 = times[ev.takeoff_frame], times[ev.landing_frame]
    T = t1 - t0
    if not 0 < T <= MAX_AIR_S:
        raise HTTPException(422, f"Air time must be between 0 and {MAX_AIR_S} s.")
    res = ((t0 - times[max(ev.takeoff_frame - 1, 0)]) +
           (t1 - times[ev.landing_frame - 1])) / 2
    return {"takeoff": t0, "landing": t1, "takeoff_frame": ev.takeoff_frame,
            "landing_frame": ev.landing_frame, "air_time_ms": T * 1000,
            "height_cm": jump_height_cm(T), "resolution_ms": res * 1000,
            "fps": job["result"]["video_fps"], "confidence": None,
            "warnings": ["Takeoff and landing were set by hand."], "manual": True}


@app.post("/api/videos/{job_id}/manual")
def manual(job_id: str, ev: Events):
    return manual_jump(_job(job_id, need_done=True), ev)


# ---------------------------------------------------------------- results
class SaveResult(BaseModel):
    source: str = Field(pattern="^(video|live)$")
    job_id: str | None = None
    jump_index: int | None = None
    manual: Events | None = None
    result_id: str | None = None
    keep_video: bool = False


def result_out(r: JumpResult) -> dict:
    return {"id": r.id, "air_time_ms": r.air_time_ms,
            "estimated_height_cm": r.estimated_height_cm,
            "takeoff_time": r.takeoff_time, "landing_time": r.landing_time,
            "video_fps": r.video_fps, "confidence": r.confidence,
            "analysis_type": r.analysis_type, "video_id": r.video_id,
            "created_at": r.created_at.replace(tzinfo=timezone.utc).isoformat()}


@app.post("/api/results")
def save_result(body: SaveResult, user: User = Depends(auth.current_user),
                db: Session = Depends(get_db)):
    """Numbers always come from server-side detection, never from the client."""
    video_id = None
    if body.source == "live":
        jump = camera_module.RESULTS.get(body.result_id or "")
        if not jump:
            raise HTTPException(404, "This live result has expired. Jump again.")
        key = f"live:{body.result_id}"
    else:
        job = _job(body.job_id or "", need_done=True)
        if body.manual:
            jump = manual_jump(job, body.manual)
        else:
            jumps = job["result"]["jumps"]
            if body.jump_index is None or not 0 <= body.jump_index < len(jumps):
                raise HTTPException(422, "Unknown jump.")
            jump = jumps[body.jump_index]
        key = f"video:{body.job_id}:{jump['takeoff_frame']}:{jump['landing_frame']}:{jump['air_time_ms']:.0f}"

    row = db.scalar(select(JumpResult).where(JumpResult.user_id == user.id,
                                             JumpResult.source_key == key))
    if body.keep_video and body.source == "video" and not (row and row.video_id):
        video_id = _keep_video(db, user, job, body.job_id)
    if row:
        if video_id:
            row.video_id = video_id
            db.commit()
        return result_out(row)
    row = JumpResult(user_id=user.id, air_time_ms=jump["air_time_ms"],
                     estimated_height_cm=jump["height_cm"],
                     takeoff_time=jump["takeoff"], landing_time=jump["landing"],
                     video_fps=jump["fps"], confidence=jump["confidence"],
                     analysis_type=body.source, video_id=video_id, source_key=key)
    db.add(row)
    db.commit()
    return result_out(row)


def _keep_video(db: Session, user: User, job: dict, job_id: str) -> int:
    """Copy the video into permanent storage (only with the user's consent)."""
    prefix = str(VIDEO_DIR / f"{user.id}_{job_id}")
    existing = db.scalar(select(Video).where(Video.file_path.startswith(prefix)))
    if existing:
        return existing.id
    d = _job_dir(job_id)
    src = d / "preview.mp4" if job.get("preview") else job["source"]
    dst = Path(prefix + src.suffix)
    shutil.copy(src, dst)
    info = job["info"]
    v = Video(user_id=user.id, file_path=str(dst), duration=info["duration"],
              fps=info["fps"], resolution=f"{info['width']}x{info['height']}")
    db.add(v)
    db.flush()
    return v.id


@app.get("/api/results")
def list_results(user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    return [result_out(r) for r in reversed(progress_tracker.results_for(db, user.id))]


def _own(db, model, row_id, user):
    row = db.get(model, row_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, "Not found.")
    return row


def _drop_video_if_unused(db: Session, video_id: int):
    if not db.scalar(select(JumpResult).where(JumpResult.video_id == video_id)):
        v = db.get(Video, video_id)
        if v:
            Path(v.file_path).unlink(missing_ok=True)
            db.delete(v)


@app.delete("/api/results/{result_id}")
def delete_result(result_id: int, user: User = Depends(auth.current_user),
                  db: Session = Depends(get_db)):
    row = _own(db, JumpResult, result_id, user)
    video_id = row.video_id
    db.delete(row)
    db.flush()
    if video_id:
        _drop_video_if_unused(db, video_id)
    db.commit()
    return {"ok": True}


@app.get("/api/saved-videos/{video_id}")
def saved_video(video_id: int, user: User = Depends(auth.current_user),
                db: Session = Depends(get_db)):
    v = _own(db, Video, video_id, user)
    if not Path(v.file_path).exists():
        raise HTTPException(404, "The video file is missing.")
    return FileResponse(v.file_path)


@app.delete("/api/videos-saved")
def delete_all_videos(user: User = Depends(auth.current_user),
                      db: Session = Depends(get_db)):
    videos = list(db.scalars(select(Video).where(Video.user_id == user.id)))
    for v in videos:
        Path(v.file_path).unlink(missing_ok=True)
        db.delete(v)
    db.commit()
    return {"deleted": len(videos)}


# ---------------------------------------------------------------- progress, coach
@app.get("/api/progress")
def progress(user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    return progress_tracker.summary(db, user.id)


class Training(BaseModel):
    training_date: date
    description: str = Field(min_length=1, max_length=1000)


@app.get("/api/trainings")
def trainings(user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(TrainingHistory).where(TrainingHistory.user_id == user.id)
                      .order_by(TrainingHistory.training_date.desc()))
    return [{"id": r.id, "training_date": r.training_date.isoformat(),
             "description": r.description} for r in rows]


@app.post("/api/trainings")
def add_training(body: Training, user: User = Depends(auth.current_user),
                 db: Session = Depends(get_db)):
    db.add(TrainingHistory(user_id=user.id, **body.model_dump()))
    db.commit()
    return {"ok": True}


@app.delete("/api/trainings/{row_id}")
def delete_training(row_id: int, user: User = Depends(auth.current_user),
                    db: Session = Depends(get_db)):
    db.delete(_own(db, TrainingHistory, row_id, user))
    db.commit()
    return {"ok": True}


class Turn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    text: str = Field(max_length=4000)


class Question(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=12)


coach_limit = ai_coach.RateLimit(int(os.getenv("COACH_LIMIT_PER_HOUR", "20")))


@app.get("/api/coach")
def coach_status(user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    p = ai_coach.get_provider()
    stats = progress_tracker.summary(db, user.id)
    return {"provider": p.name, "is_ai": p.is_ai, "stats": stats,
            "recommendations": recommendations(stats), "safety": SAFETY}


@app.post("/api/coach/chat")
def coach_chat(body: Question, user: User = Depends(auth.current_user),
               db: Session = Depends(get_db)):
    p = ai_coach.get_provider()
    if p.is_ai and not coach_limit.allow(user.id):
        raise HTTPException(429, "Too many coach questions this hour. Try again later.")
    try:
        reply = p.reply(body.message, ai_coach.build_context(db, user.id),
                        [t.model_dump() for t in body.history])
    except ai_coach.CoachError as e:
        raise HTTPException(502, str(e))
    return {"reply": reply, "provider": p.name, "is_ai": p.is_ai}


# ---------------------------------------------------------------- live camera
@app.get("/api/health")
def health():
    return {"ok": True, "pose_model": model_path().exists(),
            "ffmpeg": bool(video_processor.ffmpeg_exe())}


@app.websocket("/ws/live")
async def live(ws: WebSocket):
    if not same_origin(ws.headers):
        await ws.close(code=1008)
        return
    await ws.accept()
    session = camera_module.LiveSession()
    try:
        while True:
            raw = await ws.receive_text()
            if len(raw) > 8000:
                raise ValueError("message too large")
            events = await run_in_threadpool(session.process, json.loads(raw))
            d = session.detector
            await ws.send_json({"state": d.state, "events": events,
                                "calibrated": d.base_y is not None})
    except WebSocketDisconnect:
        pass
    except (ValueError, KeyError, TypeError):
        await ws.close(code=1003)


# ---------------------------------------------------------------- static files
@app.get("/models/{name}")
def model_file(name: str):
    if not re.fullmatch(r"pose_landmarker_(lite|full|heavy)\.task", name):
        raise HTTPException(404)
    path = MODEL_DIR / name
    if not path.exists():
        raise HTTPException(404, "Pose model is not installed on the server.")
    return FileResponse(path)


@app.get("/{path:path}")
def spa(path: str):
    if path.startswith(("api/", "ws/")):
        raise HTTPException(404)
    if not FRONTEND.exists():
        raise HTTPException(404, "Frontend is not built. Run: npm run build")
    target = (FRONTEND / path).resolve()
    if path and target.is_file() and target.is_relative_to(FRONTEND):
        return FileResponse(target)
    return FileResponse(FRONTEND / "index.html")
