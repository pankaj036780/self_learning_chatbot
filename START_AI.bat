@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-semantic.txt
if errorlevel 1 goto end
where ollama >nul 2>&1
if errorlevel 1 (
 echo Install Ollama from https://ollama.com/download first.
 goto end
)
ollama pull llama3.2:3b
if errorlevel 1 goto end
set SEMANTIC=1
set LLM_URL=http://127.0.0.1:11434/v1/chat/completions
set LLM_MODEL=llama3.2:3b
.venv\Scripts\python.exe app.py
:end
pause
