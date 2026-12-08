"""Scholarfeed backend: fetches papers from arXiv and OpenAlex, stores them in SQLite,
and serves them as JSON for the feed."""
import os, json, sqlite3, time, threading, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from flask import Flask, jsonify, request
from flask_cors import CORS

DB = os.environ.get("DB_PATH", "papers.db")
REFRESH_SECONDS = 60 * 60  # refresh every hour
ARXIV_CATS = {"AI": "cs.AI", "Genomics": "q-bio.GN", "Climate": "physics.ao-ph",
              "Neuroscience": "q-bio.NC", "Materials": "cond-mat.mtrl-sci", "Astronomy": "astro-ph.GA"}

app = Flask(__name__)
CORS(app)

def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def init():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS papers(
            id TEXT PRIMARY KEY, topic TEXT, title TEXT, summary TEXT,
            authors TEXT, venue TEXT, published TEXT, url TEXT, trend REAL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT, paper_id TEXT, topic TEXT, kind TEXT)""")

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Scholarfeed/0.1"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()

def fetch_arxiv(topic, cat, n=15):
    q = urllib.parse.urlencode({"search_query": f"cat:{cat}", "sortBy": "submittedDate",
                                "sortOrder": "descending", "max_results": n})
    root = ET.fromstring(get("http://export.arxiv.org/api/query?" + q))
    ns = {"a": "http://www.w3.org/2005/Atom"}
    out = []
    for e in root.findall("a:entry", ns):
        out.append(dict(
            id="arxiv:" + e.find("a:id", ns).text.strip(), topic=topic,
            title=" ".join(e.find("a:title", ns).text.split()),
            summary=" ".join(e.find("a:summary", ns).text.split())[:400],
            authors=", ".join(a.find("a:name", ns).text for a in e.findall("a:author", ns)[:3]),
            venue="arXiv", published=e.find("a:published", ns).text[:10],
            url=e.find("a:id", ns).text.strip(), trend=50.0))
    return out

def fetch_openalex(topic, n=10):
    q = urllib.parse.urlencode({"search": topic, "sort": "cited_by_count:desc", "per-page": n,
                                "filter": "from_publication_date:2025-01-01,has_abstract:true"})
    data = json.loads(get("https://api.openalex.org/works?" + q))
    out = []
    for w in data.get("results", []):
        inv = w.get("abstract_inverted_index") or {}
        words = sorted(((p, word) for word, ps in inv.items() for p in ps))
        abstract = " ".join(word for _, word in words)[:400]
        out.append(dict(
            id="openalex:" + w["id"], topic=topic, title=w.get("title") or "Untitled",
            summary=abstract, authors=", ".join(a["author"]["display_name"] for a in w.get("authorships", [])[:3]),
            venue=((w.get("primary_location") or {}).get("source") or {}).get("display_name") or "OpenAlex",
            published=w.get("publication_date") or "", url=w.get("doi") or w["id"],
            trend=min(100.0, 50.0 + (w.get("cited_by_count") or 0) / 5)))
    return out

def refresh():
    papers = []
    for topic, cat in ARXIV_CATS.items():
        for fn, args in ((fetch_arxiv, (topic, cat)), (fetch_openalex, (topic,))):
            try:
                papers += fn(*args)
            except Exception as ex:
                print("fetch failed:", fn.__name__, topic, ex)
            time.sleep(1)  # be polite to the free APIs
    with db() as c:
        for p in papers:
            c.execute("""INSERT INTO papers VALUES(:id,:topic,:title,:summary,:authors,:venue,:published,:url,:trend)
                         ON CONFLICT(id) DO UPDATE SET trend=excluded.trend""", p)
    print("refreshed", len(papers), "papers")

def loop():
    while True:
        refresh()
        time.sleep(REFRESH_SECONDS)

@app.get("/api/papers")
def papers():
    topic = request.args.get("topic")
    q = (request.args.get("q") or "").lower()
    limit = min(int(request.args.get("limit", 50)), 200)
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM papers ORDER BY published DESC LIMIT 1000")]
    if topic: rows = [r for r in rows if r["topic"] == topic]
    if q: rows = [r for r in rows if q in (r["title"] + r["summary"] + r["authors"]).lower()]
    user = request.args.get("user")
    if user:
        with db() as c:
            weights = {}
            for r in c.execute("SELECT topic, kind FROM events WHERE user=?", (user,)):
                weights[r["topic"]] = weights.get(r["topic"], 0) + (2 if r["kind"] == "like" else 1)
        rows.sort(key=lambda r: weights.get(r["topic"], 0) * 2 + r["trend"] / 25, reverse=True)
    else:
        rows.sort(key=lambda r: r["trend"], reverse=True)
    return jsonify(rows[:limit])

@app.post("/api/events")
def events():
    d = request.get_json(force=True)
    with db() as c:
        c.execute("INSERT INTO events(user,paper_id,topic,kind) VALUES(?,?,?,?)",
                  (d["user"], d["paper_id"], d["topic"], d["kind"]))
    return jsonify(ok=True)

@app.get("/api/health")
def health():
    return jsonify(ok=True)

init()
threading.Thread(target=loop, daemon=True).start()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
