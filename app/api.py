import base64
import hashlib
import io
import json
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from PIL import Image
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import config, db, queue
from app.categorize import CATEGORIES, merchant_key

STATIC = Path(__file__).parent / "static"
FORMATS = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}


@asynccontextmanager
async def lifespan(_):
    if config.HOSTED_NAME and not config.APP_PASSWORD:
        raise RuntimeError("set APP_PASSWORD before hosting")
    db.init()
    yield


app = FastAPI(title="UPI Ledger", lifespan=lifespan)
# the host check blocks DNS rebinding when running locally without a password
app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.ALLOWED_HOSTS)


@app.middleware("http")
async def require_password(request, call_next):
    if config.APP_PASSWORD:
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        try:
            password = base64.b64decode(token).partition(b":")[2]
        except ValueError:
            password = b""
        if scheme.lower() != "basic" or not secrets.compare_digest(
            password, config.APP_PASSWORD.encode()
        ):
            return Response(status_code=401, headers={"WWW-Authenticate": "Basic"})
    return await call_next(request)


def get_conn():
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


class Correction(BaseModel):
    status: Literal["ok", "rejected"]
    amount_paise: int | None = Field(None, gt=0, lt=10**11)
    merchant: str | None = Field(None, min_length=1, max_length=80)
    utr: str | None = Field(None, pattern=r"^\d{12}$")
    paid_at: datetime | None = None
    direction: Literal["debit", "credit"] | None = None
    category: str | None = None


def _image_suffix(data: bytes) -> str:
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
            return FORMATS[image.format]
    except Exception as exc:
        raise HTTPException(415, "not a PNG, JPEG or WEBP image") from exc


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.post("/uploads", status_code=202)
def create_upload(file: UploadFile, conn=Depends(get_conn)):
    data = file.file.read(config.MAX_UPLOAD_BYTES + 1)
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "file too large")
    suffix = _image_suffix(data)
    digest = hashlib.sha256(data).hexdigest()

    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    path = config.UPLOAD_DIR / f"{digest}{suffix}"
    if not path.exists():
        partial = path.with_suffix(f".{time.time_ns()}.part")
        partial.write_bytes(data)
        partial.replace(path)

    with db.transaction(conn):
        row = conn.execute("SELECT id FROM uploads WHERE sha256=?", (digest,)).fetchone()
        if row:
            return {"upload_id": row["id"], "duplicate": True}
        upload_id = conn.execute(
            "INSERT INTO uploads (sha256, path, filename, created_at) VALUES (?,?,?,?)",
            (digest, str(path), (file.filename or "upload")[:200], time.time()),
        ).lastrowid
        queue.enqueue(conn, upload_id)
    return {"upload_id": upload_id, "duplicate": False}


@app.get("/uploads/{upload_id}/image")
def get_image(upload_id: int, conn=Depends(get_conn)):
    row = conn.execute("SELECT path FROM uploads WHERE id=?", (upload_id,)).fetchone()
    if not row or not Path(row["path"]).exists():
        raise HTTPException(404)
    return FileResponse(row["path"])


@app.get("/jobs")
def list_jobs(status: str | None = None, conn=Depends(get_conn)):
    rows = conn.execute(
        "SELECT j.id, j.upload_id, u.filename, j.status, j.attempts, j.error FROM jobs j "
        "JOIN uploads u ON u.id=j.upload_id WHERE ?1 IS NULL OR j.status=?1 ORDER BY j.id DESC",
        (status,),
    )
    return [dict(row) for row in rows]


@app.post("/jobs/{job_id}/retry")
def retry_job(job_id: int, conn=Depends(get_conn)):
    if not queue.retry(conn, job_id):
        raise HTTPException(409, "only dead jobs can be retried")
    return {"status": "queued"}


def _serialize(row) -> dict:
    return {**dict(row), "reasons": json.loads(row["reasons"])}


@app.get("/transactions")
def list_transactions(status: str | None = None, conn=Depends(get_conn)):
    rows = conn.execute(
        "SELECT * FROM transactions WHERE ?1 IS NULL OR status=?1 ORDER BY id DESC", (status,)
    )
    return [_serialize(row) for row in rows]


@app.patch("/transactions/{txn_id}")
def correct_transaction(txn_id: int, correction: Correction, conn=Depends(get_conn)):
    changes = correction.model_dump(exclude_none=True)
    if "category" in changes and changes["category"] not in CATEGORIES:
        raise HTTPException(422, "unknown category")
    if "paid_at" in changes:
        changes["paid_at"] = changes["paid_at"].replace(tzinfo=None).isoformat(timespec="minutes")
    try:
        with db.transaction(conn):
            row = conn.execute("SELECT * FROM transactions WHERE id=?", (txn_id,)).fetchone()
            if not row:
                raise HTTPException(404)
            merged = {**dict(row), **changes}
            if merged["status"] == "ok" and not (merged["amount_paise"] and merged["paid_at"]):
                raise HTTPException(422, "amount and date are required to approve")
            if "category" in changes:
                changes["category_source"] = "user"
                key = merchant_key(merged["merchant"], merged["vpa"])
                if key:
                    conn.execute(
                        "INSERT INTO merchant_memory VALUES (?,?) ON CONFLICT(merchant_key) "
                        "DO UPDATE SET category=excluded.category",
                        (key, changes["category"]),
                    )
            changes["reasons"] = "[]"
            # column names come from the Correction model, never from raw input
            assignments = ", ".join(f"{column}=?" for column in changes)
            conn.execute(
                f"UPDATE transactions SET {assignments} WHERE id=?", (*changes.values(), txn_id)
            )
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "another transaction already has this UTR") from exc
    return _serialize(conn.execute("SELECT * FROM transactions WHERE id=?", (txn_id,)).fetchone())


@app.get("/summary")
def summary(month: str = Query(pattern=r"^\d{4}-\d{2}$"), conn=Depends(get_conn)):
    rows = conn.execute(
        "SELECT category, SUM(amount_paise) AS total FROM transactions WHERE status='ok' "
        "AND direction='debit' AND substr(paid_at,1,7)=? GROUP BY category ORDER BY total DESC",
        (month,),
    ).fetchall()
    pending = conn.execute("SELECT COUNT(*) FROM transactions WHERE status='review'").fetchone()[0]
    return {
        "month": month,
        "total_paise": sum(row["total"] for row in rows),
        "by_category": {row["category"]: row["total"] for row in rows},
        "pending_review": pending,
    }


@app.get("/categories")
def categories():
    return CATEGORIES


@app.get("/health")
def health(conn=Depends(get_conn)):
    rows = conn.execute("SELECT status, COUNT(*) FROM jobs GROUP BY status")
    return {"jobs": dict(rows.fetchall())}
