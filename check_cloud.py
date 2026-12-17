"""Run separately with python check_cloud.py after installing cloud dependencies."""
import os, secrets, subprocess, sys, tempfile, time, socket, base64, json
from urllib.request import Request, urlopen
from urllib.error import HTTPError

with socket.socket() as sock:
    sock.bind(("127.0.0.1",0))
    port = sock.getsockname()[1]
key = secrets.token_hex(16)
def call(path, data=None, auth=True):
    headers = {"Content-Type":"application/json"}
    if auth:
        headers["Authorization"]="Basic "+base64.b64encode(("learnbot:"+key).encode()).decode()
    req=Request(f"http://127.0.0.1:{port}"+path, None if data is None else json.dumps(data).encode(),headers)
    with urlopen(req,timeout=5) as response:
        return json.load(response) if path != "/" else response.read()

with tempfile.TemporaryDirectory() as temp:
    env=dict(os.environ,LEARNBOT_DATA=temp,LEARNBOT_PASSWORD=key,LLM_URL="",SEMANTIC="0")
    server=subprocess.Popen([sys.executable,"-m","uvicorn","cloud:web","--port",str(port)],env=env)
    try:
        for _ in range(100):
            try:
                if call("/healthz",auth=False)["ok"]: break
            except OSError: time.sleep(.1)
        for path,data in [("/",None),("/api/state",None),("/api/chat/1",None),("/api/new",{})]:
            try: call(path,data,False)
            except HTTPError as e: assert e.code==401
            else: raise AssertionError(path)
        assert b"Private cloud demo" in call("/")
        cid=call("/api/new",{})["id"]
        assert "Hello" in call("/api/ask",{"chat":cid,"q":"Hi"})["answer"]
        assert len(call("/api/chat/"+str(cid)))==2
        assert call("/api/state")["chats"][0]["id"]==cid
        print("Cloud smoke test passed")
    finally:
        server.terminate()
        server.wait()
