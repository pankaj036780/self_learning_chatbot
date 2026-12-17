# LearnBot AI

A single-user Python chatbot for asking questions about text PDFs, recalling saved facts and reusing corrections after review. The free demo uses keyword retrieval and sentence extraction. It needs no paid API, GPU or Ollama. See [local setup](LOCAL.md) for optional model features on your PC.

## Deploy on Render
 
[Deploy to Render](https://render.com/deploy?repo=https://github.com/pankaj036780/self_learning_chatbot)


1. Sign in at https://dashboard.render.com/ and choose New → Blueprint. Connect the GitHub repository and choose main.
2. Check the plan is Free. Set LEARNBOT_PASSWORD in Render to a unique random ASCII password of at least 16 characters. Keep it out of GitHub and chat. Apply the blueprint.
3. Open the assigned HTTPS URL. Sign in as learnbot using that password. Only /healthz is intended for anonymous health checks. Everyone with the password shares all chats, documents, corrections and deletion rights. Keep the password private.
4. Try “Remember that my preferred language is Java”, start a new conversation and ask “What is my preferred language?” Then upload a small non-sensitive text PDF and ask about it.

Render Free sleeps after 15 idle minutes. Waking can take about a minute. Sleep, restart or redeployment clears all cloud SQLite data. Keep originals on your PC. This demo has no separate user accounts or durable storage. Use small trusted PDFs. Avoid confidential data.

If using New → Web Service manually, select Python and Free, then copy buildCommand and startCommand from render.yaml and set both listed environment variables. Do not use START.bat on Render.

## Verify locally

Use Python 3.12 in a fresh virtual environment. Run each command separately.

~~~sh
python -m pip install -r requirements-cloud.txt
python -m unittest -v test_app
python check_cloud.py
~~~

The smoke test launches Uvicorn on loopback with a temporary password and database. It checks anonymous access, login, chat, history and state. For normal offline use run python app.py.
