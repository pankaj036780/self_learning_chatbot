"""Bounded PDF ingestion and SQLite full-text retrieval."""
import os
import re
from pathlib import Path

import fitz

MAX_MB = 50
MAX_BYTES = MAX_MB * 1024 * 1024
MAX_PAGES = 1500
MAX_TEXT = 5_000_000


def index_schema(c):
    existed=c.execute("SELECT 1 FROM sqlite_master WHERE name='chunk_search'").fetchone()
    c.executescript("""
    CREATE VIRTUAL TABLE IF NOT EXISTS chunk_search USING fts5(body, content='chunks', content_rowid='id', tokenize='porter unicode61');
    CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
      INSERT INTO chunk_search(rowid, body) VALUES (new.id,new.body);
    END;
    CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
      INSERT INTO chunk_search(chunk_search,rowid,body) VALUES('delete',old.id,old.body);
    END;
    """)
    if not existed:
        c.execute("INSERT INTO chunk_search(chunk_search) VALUES('rebuild')")


def ingest(c, name, *, filename=None, raw=None):
    size = os.path.getsize(filename) if filename else len(raw)
    if size > MAX_BYTES:
        raise ValueError("PDF exceeds 50 MB")
    try:
        opened=fitz.open(filename, filetype='pdf') if filename else fitz.open(stream=raw,filetype='pdf')
    except (fitz.FileDataError, ValueError, RuntimeError) as exc:
        raise ValueError("Invalid PDF") from exc
    with opened as doc:
        if doc.needs_pass:
            raise ValueError("Password protected PDF")
        if len(doc)>MAX_PAGES:
            raise ValueError("PDF exceeds 1,500 pages")
        did=c.execute("INSERT INTO docs(name) VALUES (?)",(Path(name).name[:200],)).lastrowid
        total=count=0
        for i,page in enumerate(doc):
            words=page.get_text(sort=True).split()
            total+=sum(len(w)+1 for w in words)
            if total>MAX_TEXT:
                raise ValueError("PDF exceeds 5 million extracted characters")
            parts=[(did,i+1,' '.join(words[j:j+180])) for j in range(0,len(words),150)]
            c.executemany("INSERT INTO chunks(doc,page,body) VALUES (?,?,?)",parts)
            count+=len(parts)
        if not count:
            raise ValueError("No text found. Scanned PDFs require OCR first.")
        return {"chunks":count,"pages":len(doc),"warning":""}


def search(c,question):
    stop=set("the a an is are of to in and what how does do my me it for tell about can you explain please give list from document book pdf".split())
    terms=list(dict.fromkeys(w.lower() for w in re.findall(r"\w+",question) if w.lower() not in stop and len(w)>1))[:16]
    if not terms:
        return []
    query=' OR '.join('"'+w+'"' for w in terms)
    return [dict(r) for r in c.execute("""SELECT chunks.id,chunks.page,chunks.body,docs.name
       FROM chunk_search JOIN chunks ON chunks.id=chunk_search.rowid JOIN docs ON docs.id=chunks.doc
       WHERE chunk_search MATCH ? ORDER BY bm25(chunk_search) LIMIT 6""",(query,))]
