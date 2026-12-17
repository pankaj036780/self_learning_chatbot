import base64
import os
import tempfile
import unittest

import fitz

TEMP = tempfile.TemporaryDirectory()
os.environ['LEARNBOT_DATA'] = TEMP.name
os.environ.pop('SEMANTIC', None)
os.environ.pop('LLM_URL', None)
from app import db, dispatch  # noqa: E402


class Workflow(unittest.TestCase):
    def call(self, path, **data):
        with db() as c:
            return dispatch(c, '/api/'+path, data)

    def test_workflow(self):
        chat=self.call('new')['id']
        self.call('ask',chat=chat,q='Remember that my preferred language is Java')
        other=self.call('new')['id']
        self.assertIn('Java',self.call('ask',chat=other,q='What is my preferred language?')['answer'])
        with fitz.open() as doc:
            doc.new_page().insert_text((72,72),'FAISS provides vector similarity search.')
            raw=doc.tobytes()
        self.assertEqual(self.call('upload',name='test.pdf',data=base64.b64encode(raw).decode())['chunks'],1)
        self.assertIn('FAISS provides',self.call('ask',chat=chat,q='What is FAISS?')['answer'])
        self.call('feedback',question='What is FAISS?',correction='Approved answer')
        self.assertNotIn('Approved answer',self.call('ask',chat=chat,q='What is FAISS?')['answer'])
        with db() as c:
            fid=c.execute('SELECT id FROM feedback').fetchone()[0]
        self.call('review',id=fid,approve=True)
        self.assertEqual(self.call('ask',chat=chat,q='What is FAISS?')['answer'],'Approved answer')
        self.call('delete',kind='chats',id=chat)
        with db() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM messages WHERE chat=?',(chat,)).fetchone()[0],0)

    def test_memory_intent(self):
        chat=self.call("new")["id"]
        self.call("ask",chat=chat,q="Remember that my preferred language is Java")
        self.assertNotIn("preferred language is Java",self.call("ask",chat=chat,q="What is Java?")["answer"])

    def test_invalid_pdf(self):
        with self.assertRaises(ValueError):
            self.call('upload',name='bad.pdf',data='YWJj')
