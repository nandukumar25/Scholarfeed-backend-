# Scholarfeed backend

A small Python server that pulls fresh papers from arXiv and OpenAlex, stores them in SQLite,
and serves them to your feed.

## Endpoints
- GET /api/papers?topic=AI&q=search words&user=someone  returns papers, ranked by trend and by what that user liked
- POST /api/events  body: {"user","paper_id","topic","kind":"like" or "save"}  records a like or save
- GET /api/health  returns ok

## Run it on your computer
pip install -r requirements.txt
python server.py
Then open http://localhost:8000/api/papers

## Put it online (Render, free tier)
1. Create a GitHub account and a new repository, then upload these files.
2. Sign up at render.com and choose New, then Web Service, and connect your GitHub repository.
3. Build command: pip install -r requirements.txt
   Start command: gunicorn server:app --workers 1 --threads 4 --bind 0.0.0.0:$PORT
4. Deploy. Render gives you a public address like https://scholarfeed.onrender.com
5. Give that address to Claude so the Scholarfeed page can fetch from it.

Note: free hosts may reset the SQLite file when they restart. For lasting storage, add a persistent disk or a hosted database later.
