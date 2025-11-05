"""
Global News Topic Tracker - Debug Enhanced PoC
"""

import asyncio
import logging
from typing import Any, Dict, List

import aiohttp
import feedparser
import hdbscan
import numpy as np
import trafilatura
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from sentence_transformers import SentenceTransformer
from simhash import Simhash
from transformers import Pipeline, pipeline
from uvicorn import run as uvicorn_run

# --- Config
RSS_FEEDS = [
    "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en",
]
POLL_INTERVAL = 15  # seconds
EMBEDDING_MODEL_NAME = "all-MiniLM-L6-v2"
SUMMARIZER_MODEL = "sshleifer/distilbart-cnn-12-6"
MIN_CLUSTER_SIZE = 2
LOG_LEVEL = logging.INFO

# --- Logging
logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("gntt_poc")

# --- In-memory stores
ARTICLES: List[Dict[str, Any]] = []
TOPICS: List[Dict[str, Any]] = []

# --- Models
_embedding_model: SentenceTransformer | None = None
_summarizer: Pipeline | None = None


def safe_text_extract(html: str | None) -> str:
    if not html:
        return ""
    try:
        text = trafilatura.extract(html, include_comments=False, include_tables=False)
        return text or ""
    except Exception as e:
        logger.debug("trafilatura extraction failed: %s", e)
        return ""


def compute_simhash(text: str) -> int:
    try:
        return int(Simhash(text).value)
    except Exception:
        return 0


def get_embedding(texts: List[str]) -> np.ndarray:
    global _embedding_model
    if _embedding_model is None:
        logger.info("Loading embedding model: %s", EMBEDDING_MODEL_NAME)
        _embedding_model = SentenceTransformer(EMBEDDING_MODEL_NAME)
    return _embedding_model.encode(
        texts, show_progress_bar=False, convert_to_numpy=True
    )


def get_summarizer() -> Pipeline:
    global _summarizer
    if _summarizer is None:
        logger.info("Loading summarizer model: %s", SUMMARIZER_MODEL)
        _summarizer = pipeline("summarization", model=SUMMARIZER_MODEL)
    return _summarizer


async def fetch_feed(session: aiohttp.ClientSession, url: str) -> List[Dict[str, Any]]:
    logger.info("🌐 Fetching feed: %s", url)
    try:
        async with session.get(url, timeout=20) as resp:
            text = await resp.text()
    except Exception as e:
        logger.warning("Failed to fetch feed %s: %s", url, e)
        return []

    feed = feedparser.parse(text)
    items = []
    for entry in feed.entries:
        link = entry.get("link")
        if not link:
            continue
        title = entry.get("title", "")
        published = entry.get("published", entry.get("updated", ""))
        summary = entry.get("summary", "")
        items.append(
            {"url": link, "title": title, "published": published, "summary": summary}
        )
    logger.info("✅ Feed contained %d items", len(items))
    return items


async def fetch_article_html(session: aiohttp.ClientSession, url: str) -> str:
    try:
        async with session.get(url, timeout=20) as r:
            return await r.text()
    except Exception as e:
        logger.debug("Failed to fetch article %s: %s", url, e)
        return ""


async def poller_loop():
    logger.info("🚀 Poller started (interval=%ds)", POLL_INTERVAL)
    async with aiohttp.ClientSession() as session:
        while True:
            try:
                logger.info("🔄 Poller tick: checking feeds...")
                tasks = [fetch_feed(session, url) for url in RSS_FEEDS]
                results = await asyncio.gather(*tasks, return_exceptions=True)

                flat = []
                for r in results:
                    if isinstance(r, Exception):
                        logger.warning("Feed task failed: %s", r)
                        continue
                    flat.extend(r)

                new_count = 0
                for item in flat:
                    url = item.get("url")
                    if not url:
                        continue
                    if any(a["url"] == url for a in ARTICLES):
                        continue

                    html = await fetch_article_html(session, url)
                    text = safe_text_extract(html)
                    if not text:  # fallback
                        text = item.get("summary", "")

                    if len(text) < 30:
                        logger.debug(
                            "Skipping too short article: %s (len=%d)", url, len(text)
                        )
                        continue

                    sh = compute_simhash(text)
                    if any(a["simhash"] == sh for a in ARTICLES):
                        logger.debug("Duplicate by simhash: %s", url)
                        continue

                    art = {
                        "id": len(ARTICLES) + 1,
                        "url": url,
                        "title": item.get("title") or "",
                        "published": item.get("published"),
                        "text": text,
                        "simhash": sh,
                        "embedding": None,
                    }
                    ARTICLES.append(art)
                    new_count += 1
                    logger.info("📰 Ingested: %s", art["title"])

                if new_count:
                    logger.info(
                        "Added %d new articles (total=%d)", new_count, len(ARTICLES)
                    )
                    await compute_embeddings_and_cluster()
                else:
                    logger.info("No new valid articles this poll")

            except Exception as e:
                logger.exception("Error in poller loop: %s", e)

            await asyncio.sleep(POLL_INTERVAL)


async def compute_embeddings_and_cluster():
    try:
        if not ARTICLES:
            logger.info("No articles yet to cluster")
            return

        texts = [a["text"] for a in ARTICLES]
        logger.info("Computing embeddings for %d articles", len(texts))
        embs = get_embedding(texts)
        for i, a in enumerate(ARTICLES):
            a["embedding"] = embs[i]

        X = np.vstack([a["embedding"] for a in ARTICLES])
        logger.info("Clustering %d embeddings with HDBSCAN", X.shape[0])
        clusterer = hdbscan.HDBSCAN(
            min_cluster_size=MIN_CLUSTER_SIZE, metric="euclidean"
        )
        labels = clusterer.fit_predict(X)

        groups: Dict[int, List[int]] = {}
        for idx, lbl in enumerate(labels):
            if lbl < 0:
                continue
            groups.setdefault(int(lbl), []).append(idx)

        TOPICS.clear()
        for lbl, idxs in groups.items():
            members = [ARTICLES[i] for i in idxs]
            centroid = np.mean([m["embedding"] for m in members], axis=0)
            label = members[0]["title"][:120] or f"topic-{lbl}"
            TOPICS.append(
                {
                    "id": int(lbl),
                    "label": label,
                    "member_ids": [m["id"] for m in members],
                    "centroid": centroid,
                    "score": float(len(members)),
                }
            )
        logger.info("🎯 Built %d topics", len(TOPICS))

    except Exception as e:
        logger.exception("Embedding/clustering failed: %s", e)


def summarize_topic(topic_id: int, max_chars: int = 800) -> Dict[str, Any]:
    t = next((tt for tt in TOPICS if tt["id"] == topic_id), None)
    if t is None:
        raise ValueError("Topic not found")

    members = [a for a in ARTICLES if a["id"] in t["member_ids"]]
    members.sort(key=lambda x: x.get("published") or "", reverse=True)
    combined = "\n\n".join([m["text"] for m in members[:6]])
    if not combined:
        return {"topic_id": topic_id, "summary": ""}

    summarizer = get_summarizer()
    combined = combined[: max_chars * 10]
    try:
        out = summarizer(combined, max_length=180, min_length=60, do_sample=False)
        summary = out[0]["summary_text"].strip()
    except Exception as e:
        logger.exception("Summarization failed: %s", e)
        summary = combined[:400]

    citations = [{"title": m["title"], "url": m["url"]} for m in members[:3]]
    return {
        "topic_id": topic_id,
        "label": t["label"],
        "summary": summary,
        "citations": citations,
    }


# --- FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="GNTT Debug PoC", version="0.2")

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],  # Vite default ports
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class TopicOut(BaseModel):
    id: int
    label: str
    score: float
    member_count: int


@app.get("/topics", response_model=List[TopicOut])
async def get_topics():
    return [
        TopicOut(
            id=t["id"],
            label=t["label"],
            score=t["score"],
            member_count=len(t["member_ids"]),
        )
        for t in TOPICS
    ]


@app.get("/summary/{topic_id}")
async def get_summary(topic_id: int):
    try:
        res = summarize_topic(topic_id)
        return res
    except ValueError:
        raise HTTPException(status_code=404, detail="Topic not found")
    except Exception as e:
        logger.exception("Failed to produce summary: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@app.on_event("startup")
async def startup_event():
    # kick off background poller when FastAPI starts
    asyncio.create_task(poller_loop())
    logger.info("Background poller task started ✅")


if __name__ == "__main__":
    uvicorn_run("gntt_poc:app", host="127.0.0.1", port=8000, log_level="info")
