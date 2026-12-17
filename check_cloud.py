"""Run separately with python check_cloud.py after installing cloud dependencies."""
import os, secrets, subprocess, sys, tempfile, time, socket, base64, json
from urllib.request import Request, build_opener, HTTPCookieProcessor
from urllib.error import HTTPError

with socket.socket() as sock:
    sock.bind(("127.0.0.1",0))
    port = sock.getsockname()[1]
a, b = [build_opener(HTTPCookieProcessor()) for _ in range(2)]
def call(path, data=None, browser=a):
    headers = {"Content-Type":"application/json"}
    req=Request(f"http://127.0.0.1:{port}"+path, None if data is None else json.dumps(data).encode(),headers)
    with browser.open(req,timeout=5) as response:
        return json.load(response) if path != "/" else response.read()

with tempfile.TemporaryDirectory() as temp:
    env=dict(os.environ,LEARNBOT_DATA=temp,LLM_URL="",SEMANTIC="0")
    server=subprocess.Popen([sys.executable,"-m","uvicorn","cloud:web","--port",str(port)],env=env)
    try:
        for _ in range(100):
            try:
                if call("/healthz",browser=a)["ok"]: break
            except OSError: time.sleep(.1)
        assert b"Public demo" in call("/")
        assert b"Public demo" in call("/",browser=b)
        cid=call("/api/new",{})["id"]
        assert "LearnerBot" in call("/api/ask",{"chat":cid,"q":"Hi"})["answer"]
        call("/api/memory",{"body":"private"})
        assert not call("/api/state",browser=b)["memory"]
        assert not call("/api/chat/"+str(cid),browser=b)
        call("/api/delete",{"kind":"chats","id":cid},b)
        call("/")
        assert len(call("/api/chat/"+str(cid)))==2
        assert call("/api/state")["chats"][0]["id"]==cid
        print("Cloud smoke test passed")
    finally:
        server.terminate()
        server.wait()
