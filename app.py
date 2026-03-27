"""FastAPI web app for the Chess Strategy Analyzer."""

import asyncio
import json
import sys
from pathlib import Path

import requests
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse

from chess_analyzer import (
    aggregate_stats,
    fetch_games,
    parse_pgn_game,
    stream_analysis_tokens,
)

app = FastAPI(title="Chess Strategy Analyzer")
app.mount("/static", StaticFiles(directory="static"), name="static")


# ─── Helpers ────────────────────────────────────────────────────────────────

def make_serializable(obj):
    """Recursively convert defaultdicts and other non-serializable types to plain dicts."""
    if isinstance(obj, dict):
        return {k: make_serializable(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [make_serializable(i) for i in obj]
    return obj


def sse(event: str, data: dict) -> dict:
    return {"event": event, "data": json.dumps(data)}


# ─── Routes ─────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def root():
    return Path("static/index.html").read_text()


@app.get("/analyze")
async def analyze(username: str, months: int = 2):
    async def event_generator():
        # 1. Fetch games
        yield sse("progress", {"message": f"Fetching games for {username}..."})
        try:
            raw_games = await asyncio.get_event_loop().run_in_executor(
                None, lambda: fetch_games(username, months)
            )
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 404:
                yield sse("error", {"message": f"Player '{username}' not found on chess.com."})
            else:
                yield sse("error", {"message": "chess.com API error. Please try again."})
            return
        except requests.exceptions.ConnectionError:
            yield sse("error", {"message": "Could not connect to chess.com. Check your internet."})
            return

        if not raw_games:
            yield sse("error", {"message": f"No games found for '{username}' in the last {months} month(s)."})
            return

        # 2. Parse games
        yield sse("progress", {"message": f"Parsing {len(raw_games)} games..."})
        games = []
        for raw in raw_games:
            if raw.get("pgn") and raw.get("rules", "chess") == "chess":
                parsed = parse_pgn_game(raw, username)
                if parsed and parsed["outcome"] != "unknown":
                    games.append(parsed)

        if len(games) < 5:
            yield sse("error", {
                "message": f"Only {len(games)} valid games found. Try increasing the months range."
            })
            return

        # 3. Aggregate stats and send to frontend
        yield sse("progress", {"message": "Aggregating statistics..."})
        stats = aggregate_stats(games)
        yield sse("stats", make_serializable(stats))

        # 4. Stream Claude analysis token by token
        yield sse("progress", {"message": f"Analyzing {len(games)} games with Claude..."})

        queue: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_event_loop()

        def run_claude():
            try:
                for text in stream_analysis_tokens(username, stats, games):
                    loop.call_soon_threadsafe(queue.put_nowait, text)
            except Exception as e:
                loop.call_soon_threadsafe(queue.put_nowait, {"__error__": str(e)})
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)  # sentinel

        asyncio.create_task(loop.run_in_executor(None, run_claude))

        try:
            while True:
                token = await queue.get()
                if token is None:
                    break
                if isinstance(token, dict) and "__error__" in token:
                    yield sse("error", {"message": token["__error__"]})
                    return
                yield sse("token", {"text": token})
        except asyncio.CancelledError:
            return  # Client disconnected

        yield sse("done", {})

    return EventSourceResponse(event_generator())


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
