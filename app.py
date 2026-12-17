"""LearnerBot local REST application."""
import base64
import binascii
import json
import logging
import os
import sqlite3
import threading
import tempfile
from urllib.parse import unquote
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from engine import Retrieval, generate, similarity
from improve import extract_answer, memory_query
from books import MAX_BYTES, index_schema, ingest, search

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv('LEARNBOT_DATA', str(ROOT / 'data')))
DATA.mkdir(parents=True, exist_ok=True)
DB = DATA / 'learnbot.db'
LOCK = threading.RLock()
RETRIEVAL = Retrieval(DATA)


@contextmanager
def db(path=DB):
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys=ON')
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize(c):
    c.executescript('''CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, title TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, chat INTEGER REFERENCES chats(id) ON DELETE CASCADE, role TEXT, body TEXT, sources TEXT DEFAULT '[]');
    CREATE TABLE IF NOT EXISTS memory(id INTEGER PRIMARY KEY, body TEXT UNIQUE);
    CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY, name TEXT);
    CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY, doc INTEGER REFERENCES docs(id) ON DELETE CASCADE, page INTEGER, body TEXT);
    CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY, question TEXT, correction TEXT, status TEXT DEFAULT 'pending', rating INTEGER DEFAULT 0);''')
    index_schema(c)


with db() as c:
    initialize(c)


def rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql,args)]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def chunks(c):
    return rows(c,'SELECT chunks.id, chunks.page, chunks.body, docs.name FROM chunks JOIN docs ON docs.id=chunks.doc ORDER BY chunks.id')


def dispatch(c, path, d):
    if path == '/api/new':
        return {'id':c.execute('INSERT INTO chats(title) VALUES (?)',('New conversation',)).lastrowid}
    if path == '/api/memory':
        body = d['body'].strip(); require(0 < len(body) <= 4000,'Invalid memory')
        c.execute('INSERT OR IGNORE INTO memory(body) VALUES (?)',(body,))
    elif path == '/api/delete':
        kind = d['kind']; require(kind in ('memory','docs','chats','feedback'),'Invalid category')
        c.execute('DELETE FROM '+kind+' WHERE id=?',(int(d['id']),))
    elif path == '/api/upload':
        raw = base64.b64decode(d['data'],validate=True)
        return ingest(c,d['name'],raw=raw)
    elif path == '/api/feedback':
        correction=d.get('correction','').strip(); rating=int(d.get('rating',0)); require(rating in (-1,0,1) and (correction or rating),'Provide feedback')
        c.execute('INSERT INTO feedback(question,correction,rating) VALUES (?,?,?)',(d['question'],correction,rating))
    elif path == '/api/review':
        f=c.execute('SELECT * FROM feedback WHERE id=? AND status="pending"',(d['id'],)).fetchone(); require(f is not None,'Already reviewed')
        c.execute('UPDATE feedback SET status=? WHERE id=?',('approved' if d['approve'] else 'rejected',d['id']))
    elif path == '/api/ask':
        q=d['q'].strip(); cid=int(d['chat']); require(0<len(q)<=8000 and c.execute('SELECT id FROM chats WHERE id=?',(cid,)).fetchone(),'Invalid question or chat')
        history=rows(c,'SELECT role,body FROM messages WHERE chat=? ORDER BY id DESC LIMIT 8',(cid,))[::-1]
        mem=rows(c,'SELECT * FROM memory'); fixes=rows(c,'SELECT * FROM feedback WHERE status="approved" AND correction<>\'\' ORDER BY id DESC')
        relevant=[x['body'] for x in mem if memory_query(q) and (similarity(q,x['body'])>.08 or 'remember' in q.lower())]
        sources=[]; mode='Local'; warning=''
        if q.lower().startswith('remember that '):
            body=q[14:].strip(); require(body,'Empty memory'); c.execute('INSERT OR IGNORE INTO memory(body) VALUES (?)',(body,)); answer=('Saved to temporary memory: ' if os.getenv('LEARNBOT_CLOUD') else 'Saved to persistent memory: ')+body
        elif any(similarity(q,x['question'])>.65 for x in fixes):
            answer=next(x['correction'] for x in fixes if similarity(q,x['question'])>.65); mode='Approved correction'
        else:
            sources=RETRIEVAL.search(q,chunks(c)) if os.getenv('SEMANTIC')=='1' and not os.getenv('LEARNBOT_CLOUD') else search(c,q); warning=RETRIEVAL.warning if os.getenv('SEMANTIC')=='1' and not os.getenv('LEARNBOT_CLOUD') else ''
            if relevant: answer='### From your saved memory\n\n'+'\n'.join('- '+m for m in relevant); sources=[]
            elif sources: answer=extract_answer(q,sources)
            elif q.lower().strip('!?.') in ('hi','hello','hey'): answer='Hello! I am LearnerBot. Ask about a PDF, save a memory, or connect a language model.'
            else: answer='No matching local knowledge. Upload a relevant PDF, save a memory, or connect an LLM for general questions.'
            if os.getenv('LLM_URL'):
                try:
                    answer=generate(q,history,relevant,sources); mode='LLM'
                except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
                    logging.warning('LLM request failed: %s',type(exc).__name__)
                    warning=(warning+'; ' if warning else '')+'AI service unavailable; showing local fallback.'
        if warning: answer+='\n\n[Service notice: '+warning+']'
        c.execute('UPDATE chats SET title=? WHERE id=? AND title="New conversation"',(q[:45],cid))
        c.execute('INSERT INTO messages(chat,role,body) VALUES (?,?,?)',(cid,'user',q))
        c.execute('INSERT INTO messages(chat,role,body,sources) VALUES (?,?,?,?)',(cid,'assistant',answer,json.dumps(sources)))
        return {'answer':answer,'mode':mode,'warning':warning}
    else:
        raise ValueError('Unknown endpoint')
    return {'ok':True}


class Handler(BaseHTTPRequestHandler):
    def send(self,obj,status=200):
        data=json.dumps(obj).encode(); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        if self.path=='/':
            self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.end_headers(); self.wfile.write((ROOT/'index.html').read_bytes()); return
        with LOCK, db() as c:
            if self.path.startswith('/api/chat/') and self.path.split('/')[-1].isdigit():
                self.send(rows(c,'SELECT * FROM messages WHERE chat=? ORDER BY id',(int(self.path.split('/')[-1]),))); return
            if self.path!='/api/state':
                self.send({'error':'Not found'},404); return
            self.send({'chats':rows(c,'SELECT * FROM chats ORDER BY id DESC'),'memory':rows(c,'SELECT * FROM memory'),'docs':rows(c,'SELECT docs.*,count(chunks.id) AS chunks FROM docs LEFT JOIN chunks ON docs.id=chunks.doc GROUP BY docs.id'),'feedback':rows(c,'SELECT * FROM feedback ORDER BY id DESC'),'mode':'AI configured' if os.getenv('LLM_URL') else 'Extractive fallback','retrieval':RETRIEVAL.mode if os.getenv('SEMANTIC')=='1' else 'Indexed document search','warning':RETRIEVAL.warning})

    def do_POST(self):
        try:
            if self.path=='/api/upload-book':
                require(self.headers.get_content_type()=='application/pdf','PDF required')
                n=int(self.headers.get('Content-Length',0))
                require(0<n<=MAX_BYTES,'PDF exceeds 50 MB')
                with tempfile.NamedTemporaryFile(suffix='.pdf',delete=False) as f:
                    path=f.name
                    try:
                        remaining=n
                        while remaining:
                            block=self.rfile.read(min(remaining,65536))
                            require(block,'Incomplete upload')
                            f.write(block)
                            remaining-=len(block)
                        f.close()
                        with LOCK, db() as c:
                            result=ingest(c,unquote(self.headers.get('X-Filename','book.pdf')),filename=path)
                        self.send(result)
                    finally:
                        Path(path).unlink(missing_ok=True)
                return
            require(self.headers.get_content_type()=='application/json','JSON required')
            n=int(self.headers.get('Content-Length',0)); require(0<n<28_000_000,'Invalid request size')
            d=json.loads(self.rfile.read(n)); require(isinstance(d,dict),'JSON object required')
            with LOCK, db() as c:
                out=dispatch(c,self.path,d)
            self.send(out)
        except (ValueError, KeyError, TypeError, binascii.Error, RuntimeError) as exc:
            self.send({'error':str(exc)},400)
        except (OSError, sqlite3.Error):
            logging.exception('Request failed'); self.send({'error':'Storage or service error; see terminal'},500)


if __name__=='__main__':
    port=int(os.getenv('PORT','8765')); url=f'http://127.0.0.1:{port}'
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    print('LearnerBot: '+url,flush=True)
    if os.getenv('NO_BROWSER')!='1': webbrowser.open(url)
    server.serve_forever()

