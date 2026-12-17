# LearnerBot v4

A public, session-isolated AI workspace for asking questions about textbooks, recalling saved facts and applying approved corrections.

## Render deployment

Keep the existing Render web service connected to this repository and its main branch. Build: `pip install -r requirements-cloud.txt`. Start: `uvicorn cloud:web --host 0.0.0.0 --port $PORT`. The existing Blueprint remains compatible.

### Enable generative AI (required for natural-language answers)

Set these three environment variables in the Render dashboard for your existing service (not in GitHub):

- LLM_URL: full OpenAI-compatible chat-completions endpoint
- LLM_MODEL: a model ID supported by your provider
- LLM_KEY: provider API key (secret)

For example, Groq's endpoint is https://api.groq.com/openai/v1/chat/completions. Select an available model from https://console.groq.com/docs/models and check your provider's pricing and usage limits. Never commit the key. The app uses a 45-second request timeout and 1,200 output-token cap. Without a configured provider, it explicitly stays in extractive fallback. Provider errors retain local retrieval. Selected excerpts, recent history, and relevant memory may be sent to the configured provider; avoid confidential information.

### Book uploads

- Up to 50 MiB (52,428,800 bytes), 1,500 pages, and 5 million extracted characters per PDF.
- Stream binary data to a temporary file rather than base64 JSON. Temporary PDFs are deleted after extraction.
- SQLite FTS5/BM25 selects relevant passages without loading all pages into memory; the large-book index uses stemming and is independent per session.
- Text PDFs only. OCR scanned books before uploading. PDFs containing very dense text, corrupt or encrypted PDFs may be rejected.
- Upload progress covers network transfer; indexing displays a separate activity state.

### Public demo resource limits

Each browser gets its own temporary SQLite database. Sessions expire after an idle hour; up to 32 sessions are retained and older idle sessions may be evicted. Storage is bounded to 16,384 SQLite pages per workspace. Two expensive operations can run concurrently. Questions are limited to six per minute per session and 120 per hour across the process. These are demo safeguards, not anti-abuse guarantees or a provider spending cap. Render's free filesystem is ephemeral and sleeping/redeploying resets sessions. Permanent accounts, OCR, and durable cloud DB are not part of this update. Do not upload sensitive data. Optional local semantic FAISS mode remains separate (see LOCAL.md).

## Verify locally

Python 3.12 recommended. Install requirements-cloud.txt, then:

~~~sh
python -m unittest -v test_app
python check_cloud.py
python check_v4.py
~~~

check_v4.py generates an 8+ MiB, 650-page synthetic PDF, tests binary upload, retrieves the final page, checks session isolation and uses a mock LLM endpoint (no external API or credentials). Real provider inference and actual Render capacity still need testing after deployment.

For local use run python app.py. Data from prior local versions can be retained; the full-text index migrates on startup.
