"""Single-owner cloud entry point. Local launchers still use app.py."""
import json
import os
import secrets
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from starlette.concurrency import run_in_threadpool
os.environ["LEARNBOT_CLOUD"] = "1"
from app import ROOT, LOCK, RETRIEVAL, db, dispatch, rows

password = os.environ["LEARNBOT_PASSWORD"].encode()
if len(password) < 16 or not password.isascii():
    raise RuntimeError("Set LEARNBOT_PASSWORD to at least 16 ASCII characters")
web = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
basic = HTTPBasic()


def owner(credentials: HTTPBasicCredentials = Depends(basic)):
    if not (secrets.compare_digest(credentials.username, "learnbot") &
            secrets.compare_digest(credentials.password.encode(), password)):
        raise HTTPException(401, "Sign in", headers={"WWW-Authenticate": "Basic"})


@web.middleware("http")
async def protect(request: Request, call_next):
    response = await call_next(request)
    response.headers.update({"Cache-Control":"no-store", "X-Frame-Options":"DENY",
                             "X-Content-Type-Options":"nosniff"})
    return response


@web.get("/healthz")
def health():
    return {"ok": True}


@web.get("/", dependencies=[Depends(owner)])
def home():
    return HTMLResponse((ROOT/"index.html").read_text(encoding="utf8")
                        .replace("Local demonstration","Private cloud demo")
                        .replace("Local storage","Temporary storage · Data resets after sleep or restart"))


@web.get("/api/state", dependencies=[Depends(owner)])
def state():
    with LOCK, db() as c:
        return dict(chats=rows(c,"SELECT * FROM chats ORDER BY id DESC"),
                    memory=rows(c,"SELECT * FROM memory"),
                    docs=rows(c,"SELECT docs.*,count(chunks.id) AS chunks FROM docs LEFT JOIN chunks ON docs.id=chunks.doc GROUP BY docs.id"),
                    feedback=rows(c,"SELECT * FROM feedback ORDER BY id DESC"),
                    mode="AI configured" if os.getenv("LLM_URL") else "Extractive fallback",
                    retrieval=RETRIEVAL.mode, warning=RETRIEVAL.warning)


@web.get("/api/chat/{chat}", dependencies=[Depends(owner)])
def messages(chat: int):
    with LOCK, db() as c:
        return rows(c,"SELECT * FROM messages WHERE chat=? ORDER BY id",(chat,))


def submit(action, data):
    with LOCK, db() as c:
        return dispatch(c, "/api/"+action, data)


@web.post("/api/{action}", dependencies=[Depends(owner)])
async def post(action: str, request: Request):
    from fastapi.responses import JSONResponse
    if request.headers.get("content-type","").split(";")[0].lower() != "application/json":
        return JSONResponse({"error":"JSON required"},415)
    body = bytearray()
    async for block in request.stream():
        if len(body)+len(block) >= 28_000_000:
            return JSONResponse({"error":"Request too large"},413)
        body.extend(block)
    try:
        data = json.loads(body)
        if not isinstance(data, dict):
            raise ValueError()
        result = await run_in_threadpool(submit, action, data)
        return result
    except (ValueError, KeyError, TypeError, RuntimeError, AttributeError, OverflowError):
        return JSONResponse({"error":"Check the input or PDF and try again."},400)
