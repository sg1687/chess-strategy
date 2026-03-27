# ♟ Chess Strategy Analyzer

A web app that fetches your [chess.com](https://chess.com) games and uses Claude AI to provide personalized improvement tips.

![Python](https://img.shields.io/badge/Python-3.9%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-0.100%2B-green)
![Claude](https://img.shields.io/badge/Claude-API-orange)

## Features

- **Game Fetching** — Pulls your recent games directly from the chess.com API (1–6 months)
- **Stats Dashboard** — Win/loss/draw breakdown, accuracy, openings, color performance, recent form
- **Interactive Charts** — W/L/D donut, how-games-end donut, opening performance bar chart (Chart.js)
- **AI Analysis** — Streams a personalized coaching report from Claude covering strengths, weaknesses, openings, tactics, and a weekly training plan
- **Dark / Light Mode** — Toggle with persistence via `localStorage`
- **Responsive Design** — Works on desktop and mobile

## Screenshots

| Dark Mode | Light Mode |
|-----------|------------|
| *(run the app to see it!)* | *(toggle the ☀/☾ button)* |

## Setup

### 1. Clone the repo

```bash
git clone https://github.com/sg1687/chess-strategy.git
cd chess-strategy
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Set your Anthropic API key

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
```

To make it permanent, add the line above to your `~/.zshrc` or `~/.bashrc`.

Get a key at [console.anthropic.com](https://console.anthropic.com).

### 4. Run the web app

```bash
python3 -m uvicorn app:app --reload --port 8000
```

Then open **http://localhost:8000** in your browser.

## Usage

1. Enter your chess.com username
2. Choose how many months of games to analyze (1–6)
3. Click **♟ Analyze**
4. Watch your stats populate in real time, then read the AI coaching report

## Run via CLI (no web server)

```bash
python3 chess_analyzer.py <username>
```

## Project Structure

```
chess-strategy/
├── app.py              # FastAPI web server with SSE streaming
├── chess_analyzer.py   # chess.com API client, stats aggregation, Claude prompt
├── static/
│   └── index.html      # Single-page UI (vanilla JS, Chart.js, marked.js)
├── requirements.txt
└── .gitignore
```

## Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | Python, FastAPI, Server-Sent Events |
| AI | Anthropic Claude API (streaming) |
| Data | chess.com Public API |
| Frontend | Vanilla JS, Chart.js 4, marked.js |
| Fonts | Google Fonts (Playfair Display + Inter) |

## License

MIT
