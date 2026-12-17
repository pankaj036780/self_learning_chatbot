# LearnBot AI v3 — UI and response update

Stop v2 before starting. Extract this package. To retain existing records, copy the old data folder into the new project folder while both servers are stopped. Back up the old folder first.

START_AI.bat is recommended: install Ollama first and start it. The launcher downloads the model and installs semantic dependencies. START.bat is extractive fallback only. Open http://127.0.0.1:8765.

The left sidebar hides after 15 seconds when not hovered or focused; use the menu button to reopen. The conversation scrolls independently. The right panel is independently scrollable and can be toggled on narrow screens.

AI mode synthesizes answers using an improved prompt. Local fallback ranks and displays up to four relevant sentences, not a generative answer. Personal memory is gated by query intent. Existing stored answers are unchanged; ask again to see new behavior.

Run python -m unittest -v test_app to verify core workflows. Browser and actual Ollama/FAISS inference were not verified in the build environment.

# LearnBot AI v2 — reconstructed showcase
Python 3.11 or 3.12 recommended, Windows 64-bit. Single-user localhost only.

## Quick start
Extract ZIP. Double-click START.bat. Or run `python -m pip install -r requirements.txt` and `python app.py`. Open http://127.0.0.1:8765. Local mode needs no model or API key; it extracts matching PDF passages and recalls saved facts, not general generative answers.

## Full SRS AI mode
Install Ollama from https://ollama.com/download and ensure it is running. Double-click START_AI.bat. It installs semantic dependencies and downloads llama3.2:3b. The first PDF upload downloads the embedding model (all-MiniLM-L6-v2). Internet and several GB disk space required for initial setup. 16 GB RAM recommended. Subsequent local inference can work offline once models are cached. If model service fails, the application explicitly reports fallback. Alternatively set SEMANTIC=1, LLM_URL (OpenAI-compatible chat completions endpoint), LLM_MODEL and optionally LLM_KEY in your environment before running app.py. Remote providers receive selected context; do not upload sensitive data.

## Demonstration
1. Upload a text PDF, ask a question about it, expand page references.
2. Say “Remember that my preferred language is Java”. Create a new conversation and ask “What is my preferred language?”
3. Ask a question, submit a correction, approve it, ask the same question again. Pending/rejected corrections are not used. Ratings are recorded but do not automatically train a model.
4. Restart the app and inspect persistent history and memory.
5. In full AI mode ask a general question and follow up in the same chat.

## Architecture
index.html -> JSON REST API (app.py) -> SQLite + engine.py -> PyMuPDF / Sentence Transformers / FAISS / configurable LLM. FAISS index cached on disk and rebuilt when document content changes. Semantic mode is opt-in. Data folder contains database and index; back it up. This version uses a fresh database; it does not migrate v1 data automatically. Custom HTML/CSS/JS replaces Streamlit. No OCR, multi-user authentication, autonomous model training, or production security certification. Source passages are retrieval evidence, not verified claims.

## Tests
Run `python -m unittest -v test_app` after installing requirements. Tests use temporary data and local retrieval. Full model mode requires separate verification on target hardware. VS Code: select .venv/Scripts/python.exe as interpreter when using launcher.
