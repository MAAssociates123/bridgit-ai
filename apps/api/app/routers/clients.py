"""One conversation per client. A first message with files opens the job."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile

from app.engine.chat import ChatError, handle_chat, handle_workspace_chat
from app.job_intake import normalize_job_type
from app import jobs_store
from app.routers.jobs import (
    _attach_uploads,
    _db_error,
    _files_reply,
    _pairs_from_upload,
    _run_process,
)

router = APIRouter(prefix="/clients", tags=["clients"])

_ACTIVE = {"queued", "processing", "needs_input"}
_JOBTYPE_RE = re.compile(
    r"\b(vat|quarterly|quarter|year.?end|annual|company\s+accounts|accounts)\b",
    re.I,
)


def infer_job_type(message: str) -> str | None:
    match = _JOBTYPE_RE.search(message or "")
    if not match:
        return None
    token = match.group(1).lower().replace(" ", "_")
    if token in {"quarterly", "quarter", "vat"}:
        return "vat_return"
    if token in {"year_end", "yearend", "annual", "accounts", "company_accounts"}:
        return "company_accounts"
    return normalize_job_type(token)


def _client_jobs(client_name: str) -> list[dict]:
    needle = jobs_store.normalize_client_name(client_name).casefold()
    rows = []
    for job in jobs_store.list_jobs():
        name = jobs_store.normalize_client_name(job.get("client_name") or "").casefold()
        if name == needle:
            rows.append(job)
    return rows


def _active_job(jobs: list[dict]) -> dict | None:
    hits = [job for job in jobs if job.get("status") in _ACTIVE]
    if not hits:
        return None
    hits.sort(key=lambda job: job.get("created_at") or "")
    return hits[-1]


@router.post("/{client_name}/chat")
async def client_chat(
    client_name: str,
    background_tasks: BackgroundTasks,
    message: str = Form(""),
    history: str = Form("[]"),
    files: list[UploadFile] | None = File(default=None),
):
    """Talk to one client. Files on a quiet thread open a job without a form."""
    import json

    name = (client_name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name the client first.")
    text = (message or "").strip()
    try:
        prior = json.loads(history or "[]")
    except json.JSONDecodeError:
        prior = []
    if not isinstance(prior, list):
        prior = []

    incoming = files or []
    if incoming and not isinstance(incoming, list):
        incoming = [incoming]
    uploads: list[tuple[str, bytes]] = []
    for item in incoming:
        if item is None or not item.filename:
            continue
        uploads.extend(_pairs_from_upload(item.filename, await item.read()))

    try:
        jobs = _client_jobs(name)
        active = _active_job(jobs)
        job_id = active.get("id") if active else None

        if uploads and not job_id:
            guessed = infer_job_type(text)
            created = jobs_store.create_job(
                title=f"{name} - {datetime.now(timezone.utc).strftime('%b %Y')}",
                client_name=name,
                job_type=guessed,
            )
            job_id = created["id"]
            active = created

        reply = ""
        if uploads and job_id:
            job = jobs_store.get_job(job_id) or active
            attached, skipped = _attach_uploads(job, uploads)
            kick = any(item.get("kind") in {"bank", "comparative"} for item in attached)
            process_started = False
            if kick and (job or {}).get("status") != "processing":
                jobs_store.set_job_status(job_id, "processing", reason="files on the client thread")
                background_tasks.add_task(_run_process, job_id)
                process_started = True
            reply = _files_reply(attached, skipped, process_started=process_started)
            if not text and not infer_job_type(text):
                reply = (
                    reply
                    + " What period does this cover, and is this VAT or year-end accounts?"
                ).strip()

        if text and job_id:
            if reply:
                jobs_store.append_job_chat(
                    job_id, role="assistant", text=reply, extra={"source": "upload"}
                )
            try:
                out = handle_chat(job_id, text)
                extra = (out.get("reply") or "").strip()
                reply = (reply + "\n\n" + extra).strip() if extra else reply
            except ChatError as exc:
                if not reply:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
        elif text and not job_id:
            reply = handle_workspace_chat(text, prior, client_name=name)
        elif reply and not text:
            jobs_store.append_job_chat(job_id, role="user", text="Uploaded files")
            jobs_store.append_job_chat(
                job_id, role="assistant", text=reply, extra={"source": "upload"}
            )

        if not reply:
            raise HTTPException(status_code=400, detail="Type a message or drop a file.")
        return {"reply": reply, "job_id": job_id}
    except HTTPException:
        raise
    except ChatError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise _db_error(exc) from exc
