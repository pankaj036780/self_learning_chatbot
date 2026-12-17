"""Integration: real HTTP requests, oversized-book fix, mock LLM, isolation."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, build_opener, HTTPCookieProcessor

import fitz


class Provider(BaseHTTPRequestHandler):
    def do_POST(self):
        payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        assert payload['model']=='test-model'
        assert payload['max_tokens']==1200
        assert 'Quantum' in payload['messages'][-1]['content']
        answer={'choices':[{'message':{'content':'### Definition\n\n- Quantum example\n- Second point'}}]}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(answer).encode())


with socket.socket() as sock:
    sock.bind(('127.0.0.1',0))
    port=sock.getsockname()[1]
mock=ThreadingHTTPServer(('127.0.0.1',0),Provider)
threading.Thread(target=mock.serve_forever,daemon=True).start()
browser,other=[build_opener(HTTPCookieProcessor()) for _ in range(2)]


def call(path, data=None, client=browser, pdf=False):
    headers={'Content-Type':'application/pdf','X-Filename':'large-book.pdf'} if pdf else {'Content-Type':'application/json'}
    raw=data if pdf else None if data is None else json.dumps(data).encode()
    with client.open(Request(f'http://127.0.0.1:{port}'+path,raw,headers),timeout=30) as response:
        return response.read() if path=='/' else json.load(response)


with tempfile.TemporaryDirectory() as temp:
    env=dict(os.environ,LEARNBOT_DATA=temp,LLM_URL=f'http://127.0.0.1:{mock.server_port}',LLM_MODEL='test-model')
    server=subprocess.Popen([sys.executable,'-m','uvicorn','cloud:web','--port',str(port)],env=env)
    try:
        for _ in range(100):
            try:
                call('/healthz')
                break
            except OSError:
                time.sleep(.1)
        call('/')
        call('/',client=other)
        assert call('/api/state')['mode']=='AI configured'
        with fitz.open() as doc:
            for i in range(650):
                page=doc.new_page()
                page.insert_text((72,72),'Quantum example: electron wave properties.' if i==649 else 'Unrelated chapter on chemistry.')
            doc.embfile_add('test-padding.bin',os.urandom(8*1024*1024))
            raw=doc.tobytes()
        assert len(raw)>5*1024*1024
        result=call('/api/upload-book',raw,pdf=True)
        assert result['pages']==650 and result['chunks']==650
        assert not call('/api/state',client=other)['docs']
        cid=call('/api/new',{})['id']
        response=call('/api/ask',{'chat':cid,'q':'Explain Quantum example'})
        assert response['mode']=='LLM' and '### Definition' in response['answer']
        messages=call('/api/chat/'+str(cid))
        assert any(s['page']==650 for s in json.loads(messages[-1]['sources']))
        print(f'PASS: {len(raw)/1024**2:.1f} MiB / 650 pages; late-page retrieval; isolated session; configured mock LLM')
    finally:
        server.terminate()
        server.wait()
        mock.shutdown()
