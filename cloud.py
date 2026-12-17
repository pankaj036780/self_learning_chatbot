"""Public demo. Each browser gets its own disposable database."""
import asyncio
import json
import threading
from urllib.parse import unquote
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
from books import MAX_BYTES, ingest
from app import ROOT, LOCK, RETRIEVAL, db, dispatch, initialize, rows

web = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
storage = tempfile.TemporaryDirectory()
sessions = {}
locks = {}
active = {}
slots = asyncio.Semaphore(2)
ask_times = {}
global_asks = []
cookie = "learnbot_session"


def remove(token):
    sessions.pop(token)
    locks.pop(token,None)
    ask_times.pop(token,None)
    (Path(storage.name) / token).unlink(missing_ok=True)


@contextmanager
def workspace(token):
    with LOCK:
        if token not in sessions or time.monotonic() - sessions[token] > 3600:
            raise ValueError("Session expired. Refresh the page.")
        sessions[token] = time.monotonic()
        lock = locks[token]
        active[token]=active.get(token,0)+1
    try:
        with lock, db(Path(storage.name) / token) as c:
            c.execute("PRAGMA max_page_count=16384")
            yield c
    finally:
        with LOCK:
            active[token]-=1
            if not active[token]: active.pop(token)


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
            if old not in active and now - last > 3600:
                remove(old)
        token = request.cookies.get(cookie)
        if token not in sessions:
            if len(sessions) >= 32:
                idle=[t for t in sessions if t not in active]
                if not idle: return HTMLResponse("Server busy. Please try again.",status_code=503)
                remove(min(idle,key=sessions.get))
            token = secrets.token_urlsafe(32)
            with db(Path(storage.name) / token) as c:
                initialize(c)
            locks[token]=threading.RLock()
        sessions[token] = now
    response = HTMLResponse((ROOT/"index.html").read_text(encoding="utf8")
        .replace("Local demonstration", "Public demo")
        .replace("Local storage · Configured LLM may receive retrieved context.",
                 "Temporary browser session · PDF up to 50 MB · AI provider may receive selected text"))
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
                    retrieval="Indexed document search", warning="")


@web.get("/api/chat/{chat}")
def messages(chat: int, request: Request):
    with workspace(request.cookies.get(cookie)) as c:
        return rows(c,"SELECT * FROM messages WHERE chat=? ORDER BY id",(chat,))


def submit(action, data, token):
    with workspace(token) as c:
        return dispatch(c, "/api/"+action, data)


def process_book(token, path, name):
    with workspace(token) as c:
        return ingest(c,name,filename=path)


@web.post("/api/upload-book")
async def upload_book(request: Request):
    token=request.cookies.get(cookie)
    if token not in sessions:
        return JSONResponse({"error":"Refresh to start a session."},409)
    if request.headers.get("content-type","").split(";")[0]!="application/pdf":
        return JSONResponse({"error":"Select a PDF."},415)
    async with slots:
        with tempfile.NamedTemporaryFile(suffix=".pdf",delete=False) as f:
            path=f.name
            try:
                size=0
                async for block in request.stream():
                    size+=len(block)
                    if size>MAX_BYTES:
                        return JSONResponse({"error":"PDF exceeds 50 MB."},413)
                    f.write(block)
                f.close()
                return await run_in_threadpool(process_book,token,path,unquote(request.headers.get("x-filename","book.pdf")))
            except sqlite3.Error:
                return JSONResponse({"error":"Session storage limit reached. Remove a book first."},413)
            except (ValueError,RuntimeError,OSError) as exc:
                return JSONResponse({"error":str(exc) if isinstance(exc,ValueError) else "Invalid or unreadable PDF."},400)
            finally:
                Path(path).unlink(missing_ok=True)


@web.post("/api/{action}")
async def post(action: str, request: Request):
    token = request.cookies.get(cookie)
    if token not in sessions:
        return JSONResponse({"error":"Refresh the page to start a session."},409)
    if action == "upload":
        return JSONResponse({"error":"Use the book upload control."},400)
    limit = 65536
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
        if action == "ask":
            with LOCK:
                now=time.monotonic()
                recent=[t for t in ask_times.get(token,[]) if now-t<60]
                if len(recent)>=6:
                    return JSONResponse({"error":"Please wait a minute before sending more questions."},429)
                global_asks[:]=[t for t in global_asks if now-t<3600]
                if len(global_asks)>=120:
                    return JSONResponse({"error":"Demo hourly question quota reached. Try later."},429)
                global_asks.append(now)
                ask_times[token]=recent+[now]
            async with slots:
                result = await run_in_threadpool(submit, action, data, token)
        else:
            result = await run_in_threadpool(submit, action, data, token)
        return result
    except sqlite3.Error:
        return JSONResponse({"error":"Session storage limit reached."}, 413)
    except (ValueError, KeyError, TypeError, RuntimeError, AttributeError, OverflowError):
        return JSONResponse({"error":"Check the input or PDF and try again."},400)

