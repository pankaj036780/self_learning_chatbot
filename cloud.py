"""Public demo. Each browser gets its own disposable database."""
import json
import os
import secrets
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool

os.environ["LEARNBOT_CLOUD"] = "1"
os.environ["SEMANTIC"] = "0"
os.environ.pop("LLM_URL", None)
from app import ROOT, LOCK, RETRIEVAL, db, dispatch, initialize, rows

web = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
storage = tempfile.TemporaryDirectory()
sessions = {}
cookie = "learnbot_session"


def remove(token):
    sessions.pop(token)
    (Path(storage.name) / token).unlink(missing_ok=True)


@contextmanager
def workspace(token):
    with LOCK:
        if token not in sessions or time.monotonic() - sessions[token] > 3600:
            raise ValueError("Session expired. Refresh the page.")
        sessions[token] = time.monotonic()
        with db(Path(storage.name) / token) as c:
            c.execute("PRAGMA max_page_count=1024")
            yield c


@web.exception_handler(ValueError)
async def expired(request, error):
    return JSONResponse({"error":"Session expired. Refresh the page."}, 409)


@web.middleware("http")
async def protect(request: Request, call_next):
    response = await call_next(request)
    response.headers.update({"Cache-Control":"no-store", "X-Frame-Options":"DENY",
                             "X-Content-Type-Options":"nosniff"})
    return response


@web.get("/healthz")
def health():
    return {"ok": True}


@web.get("/")
def home(request: Request):
    with LOCK:
        now = time.monotonic()
        for old, last in list(sessions.items()):
            if now - last > 3600:
                remove(old)
        token = request.cookies.get(cookie)
        if token not in sessions:
            if len(sessions) >= 128:
                remove(min(sessions, key=sessions.get))
            token = secrets.token_urlsafe(32)
            with db(Path(storage.name) / token) as c:
                initialize(c)
        sessions[token] = now
    response = HTMLResponse((ROOT/"index.html").read_text(encoding="utf8")
        .replace("Local demonstration", "Public demo")
        .replace("Local storage · Configured LLM may receive retrieved context.",
                 "Temporary browser session · Avoid sensitive information · PDFs up to 5 MB"))
    response.set_cookie(cookie, token, httponly=True, samesite="lax",
                        secure=request.url.hostname not in ("127.0.0.1","localhost"))
    return response


@web.get("/api/state")
def state(request: Request):
    with workspace(request.cookies.get(cookie)) as c:
        return dict(chats=rows(c,"SELECT * FROM chats ORDER BY id DESC"),
                    memory=rows(c,"SELECT * FROM memory"),
                    docs=rows(c,"SELECT docs.*,count(chunks.id) AS chunks FROM docs LEFT JOIN chunks ON docs.id=chunks.doc GROUP BY docs.id"),
                    feedback=rows(c,"SELECT * FROM feedback ORDER BY id DESC"),
                    mode="AI configured" if os.getenv("LLM_URL") else "Extractive fallback",
                    retrieval=RETRIEVAL.mode, warning=RETRIEVAL.warning)


@web.get("/api/chat/{chat}")
def messages(chat: int, request: Request):
    with workspace(request.cookies.get(cookie)) as c:
        return rows(c,"SELECT * FROM messages WHERE chat=? ORDER BY id",(chat,))


def submit(action, data, token):
    with workspace(token) as c:
        return dispatch(c, "/api/"+action, data)


@web.post("/api/{action}")
async def post(action: str, request: Request):
    token = request.cookies.get(cookie)
    if token not in sessions:
        return JSONResponse({"error":"Refresh the page to start a session."},409)
    limit = 6700000 if action == "upload" else 65536
    if request.headers.get("content-type","").split(";")[0].lower() != "application/json":
        return JSONResponse({"error":"JSON required"},415)
    body = bytearray()
    async for block in request.stream():
        if len(body)+len(block) > limit:
            return JSONResponse({"error":"Request too large"},413)
        body.extend(block)
    try:
        data = json.loads(body)
        if not isinstance(data, dict):
            raise ValueError()
        result = await run_in_threadpool(submit, action, data, token)
        return result
    except sqlite3.Error:
        return JSONResponse({"error":"Session storage limit reached."}, 413)
    except (ValueError, KeyError, TypeError, RuntimeError, AttributeError, OverflowError):
        return JSONResponse({"error":"Check the input or PDF and try again."},400)
