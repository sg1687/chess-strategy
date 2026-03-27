#!/usr/bin/env python3
"""
Chess Strategy Analyzer
Fetches your recent games from chess.com and uses Claude to provide personalized improvement tips.
"""

import argparse
import sys
from datetime import datetime, timedelta
from collections import defaultdict
import requests
import chess
import chess.pgn
import io
import anthropic


# ─── Chess.com API ──────────────────────────────────────────────────────────

CHESSCOM_HEADERS = {"User-Agent": "chess-strategy-analyzer/1.0"}


def get_recent_months(num_months: int) -> list[tuple[int, int]]:
    """Return (year, month) tuples for the last N months."""
    months = []
    today = datetime.today()
    for i in range(num_months):
        d = today - timedelta(days=30 * i)
        months.append((d.year, d.month))
    return months


def fetch_games(username: str, num_months: int = 2) -> list[dict]:
    """Fetch recent games from chess.com for a given username."""
    all_games = []
    months = get_recent_months(num_months)

    for year, month in months:
        url = f"https://api.chess.com/pub/player/{username}/games/{year}/{month:02d}"
        try:
            resp = requests.get(url, headers=CHESSCOM_HEADERS, timeout=10)
            resp.raise_for_status()
            games = resp.json().get("games", [])
            all_games.extend(games)
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 404:
                continue  # No games this month
            raise

    return all_games


# ─── PGN Parsing ────────────────────────────────────────────────────────────

def parse_pgn_game(raw_game: dict, username: str) -> "dict | None":
    """Extract key info from a raw chess.com game object."""
    try:
        pgn_str = raw_game.get("pgn", "")
        game = chess.pgn.read_game(io.StringIO(pgn_str))
        if game is None:
            return None

        headers = game.headers
        white_info = raw_game.get("white", {})
        black_info = raw_game.get("black", {})
        white_username = white_info.get("username", "").lower()
        black_username = black_info.get("username", "").lower()
        username_lower = username.lower()

        if username_lower == white_username:
            player_color = "white"
            opponent = black_info.get("username", "?")
            opponent_rating = black_info.get("rating", "?")
            player_result = white_info.get("result", "?")
        elif username_lower == black_username:
            player_color = "black"
            opponent = white_info.get("username", "?")
            opponent_rating = white_info.get("rating", "?")
            player_result = black_info.get("result", "?")
        else:
            return None  # Player not in this game

        # Determine outcome
        if player_result == "win":
            outcome = "win"
        elif player_result in ("checkmated", "timeout", "resigned", "lose", "abandoned"):
            outcome = "loss"
        elif player_result in ("agreed", "stalemate", "repetition", "insufficient",
                               "timevsinsufficient", "50move"):
            outcome = "draw"
        else:
            # Fallback: parse from PGN result header
            result = headers.get("Result", "*")
            if result == "1-0":
                outcome = "win" if player_color == "white" else "loss"
            elif result == "0-1":
                outcome = "win" if player_color == "black" else "loss"
            elif result == "1/2-1/2":
                outcome = "draw"
            else:
                outcome = "unknown"

        # Collect opening moves
        moves = []
        board = game.board()
        for move in game.mainline_moves():
            moves.append(board.san(move))
            board.push(move)

        opening_moves = " ".join(moves[:14]) if moves else ""
        total_moves = len(moves)

        # Accuracy from the API response (more reliable than PGN headers)
        accuracies = raw_game.get("accuracies", {})
        player_accuracy = accuracies.get(player_color)

        # Opening name from ECO URL (most descriptive)
        eco_url = raw_game.get("eco", headers.get("ECOUrl", ""))
        opening_name = eco_url.split("/")[-1].replace("-", " ") if eco_url else "Unknown"
        eco_code = headers.get("ECO", "?")

        return {
            "opponent": opponent,
            "opponent_rating": opponent_rating,
            "player_color": player_color,
            "outcome": outcome,
            "player_result": player_result,
            "opening_name": opening_name,
            "eco": eco_code,
            "time_control": raw_game.get("time_control", headers.get("TimeControl", "?")),
            "time_class": raw_game.get("time_class", "?"),
            "opening_moves": opening_moves,
            "total_moves": total_moves,
            "accuracy": player_accuracy,
            "termination": headers.get("Termination", player_result),
            "date": headers.get("Date", "?"),
        }
    except Exception:
        return None


# ─── Data Aggregation ───────────────────────────────────────────────────────

def aggregate_stats(games: list[dict]) -> dict:
    """Summarize win/loss rates, openings, accuracy trends etc."""
    stats = {
        "total": len(games),
        "wins": 0, "losses": 0, "draws": 0,
        "as_white": 0, "as_black": 0,
        "white_wins": 0, "black_wins": 0,
        "openings": defaultdict(lambda: {"played": 0, "wins": 0, "losses": 0, "draws": 0, "unknowns": 0}),
        "accuracies": [],
        "terminations": defaultdict(int),
        "time_controls": defaultdict(int),
        "avg_game_length": 0,
    }

    total_moves = 0
    for g in games:
        outcome = g["outcome"]
        color = g["player_color"]

        if outcome == "win":
            stats["wins"] += 1
            if color == "white":
                stats["white_wins"] += 1
            else:
                stats["black_wins"] += 1
        elif outcome == "loss":
            stats["losses"] += 1
        elif outcome == "draw":
            stats["draws"] += 1

        if color == "white":
            stats["as_white"] += 1
        else:
            stats["as_black"] += 1

        opening = g["opening_name"] or "Unknown"
        stats["openings"][opening]["played"] += 1
        if outcome == "win":
            stats["openings"][opening]["wins"] += 1
        elif outcome == "loss":
            stats["openings"][opening]["losses"] += 1
        elif outcome == "draw":
            stats["openings"][opening]["draws"] += 1

        if g["accuracy"]:
            try:
                stats["accuracies"].append(float(g["accuracy"]))
            except (ValueError, TypeError):
                pass

        term = g["termination"].lower()
        if "checkmate" in term:
            stats["terminations"]["checkmate"] += 1
        elif "time" in term:
            stats["terminations"]["time"] += 1
        elif "resignation" in term or "resigned" in term:
            stats["terminations"]["resignation"] += 1
        elif "agreement" in term:
            stats["terminations"]["agreement"] += 1
        else:
            stats["terminations"]["other"] += 1

        stats["time_controls"][g.get("time_class", g["time_control"])] += 1
        total_moves += g["total_moves"]

    if games:
        stats["avg_game_length"] = round(total_moves / len(games), 1)

    if stats["accuracies"]:
        stats["avg_accuracy"] = round(sum(stats["accuracies"]) / len(stats["accuracies"]), 1)
    else:
        stats["avg_accuracy"] = None

    # Sort openings by games played
    stats["openings"] = dict(
        sorted(stats["openings"].items(), key=lambda x: -x[1]["played"])
    )

    # Recent form: last 5 game outcomes
    stats["recent_form"] = [
        "W" if g["outcome"] == "win" else "L" if g["outcome"] == "loss" else "D"
        for g in games[:5]
    ]

    return stats


def build_analysis_prompt(username: str, stats: dict, games: list[dict]) -> str:
    """Build the prompt for Claude with structured game data."""
    wins, losses, draws = stats["wins"], stats["losses"], stats["draws"]
    total = stats["total"]
    win_rate = round(wins / total * 100, 1) if total else 0

    lines = [
        f"I'm analyzing chess games for player: {username}",
        f"\n## OVERALL PERFORMANCE ({total} recent games)",
        f"- Record: {wins}W / {losses}L / {draws}D  ({win_rate}% win rate)",
        f"- As White: {stats['as_white']} games ({stats['white_wins']} wins)",
        f"- As Black: {stats['as_black']} games ({stats['black_wins']} wins)",
    ]

    if stats["avg_accuracy"] is not None:
        lines.append(f"- Average accuracy: {stats['avg_accuracy']}%")

    lines.append(f"- Average game length: {stats['avg_game_length']} moves")

    # Terminations
    terms = stats["terminations"]
    lines.append(f"\n## HOW GAMES END")
    for k, v in sorted(terms.items(), key=lambda x: -x[1]):
        lines.append(f"- {k.capitalize()}: {v}")

    # Opening analysis (top 8)
    lines.append(f"\n## OPENING REPERTOIRE (top openings)")
    for name, data in list(stats["openings"].items())[:8]:
        p = data["played"]
        w = data.get("wins", 0)
        l = data.get("losses", 0)
        d = data.get("draws", 0)
        wr = round(w / p * 100) if p else 0
        lines.append(f"- {name}: {p} games, {w}W/{l}L/{d}D ({wr}% win rate)")

    # Time class breakdown
    tc = stats["time_controls"]
    if tc:
        tc_str = ", ".join(f"{k}: {v}" for k, v in sorted(tc.items(), key=lambda x: -x[1]))
        lines.append(f"\n## TIME CONTROLS\n- {tc_str}")

    # Sample opening moves for pattern analysis (last 10 games)
    lines.append(f"\n## RECENT GAME OPENINGS (last 10 games, for pattern analysis)")
    for g in games[:10]:
        outcome_symbol = "✓" if g["outcome"] == "win" else ("✗" if g["outcome"] == "loss" else "=")
        acc_str = f" acc={g['accuracy']}%" if g.get("accuracy") else ""
        lines.append(
            f"[{outcome_symbol}] {g['player_color'].upper()}{acc_str} | "
            f"{g['eco']} {g['opening_name']} | {g['opening_moves'][:60]}..."
        )

    lines.append("""
## YOUR TASK
Based on this data, provide a detailed, personalized chess improvement analysis with:

1. **Strengths** — what the player is doing well
2. **Key Weaknesses** — 2-3 specific areas to improve with supporting evidence from the stats
3. **Opening Recommendations** — specific advice on their repertoire (what to keep, drop, or add)
4. **Tactical/Strategic Focus** — based on how games end and game length patterns
5. **Actionable Weekly Plan** — 3 concrete practice recommendations they can start today

Be specific and data-driven. Reference the actual stats and openings where relevant.
Avoid generic chess advice — tailor everything to this player's patterns.
""")

    return "\n".join(lines)


# ─── Claude Analysis ────────────────────────────────────────────────────────

SYSTEM_PROMPT = (
    "You are an expert chess coach with deep knowledge of opening theory, "
    "tactics, and strategy. Analyze the player's game data and provide "
    "specific, actionable advice tailored to their patterns and level."
)


def stream_analysis_tokens(username: str, stats: dict, games: list[dict]):
    """Synchronous generator that yields text tokens from Claude's streaming response."""
    client = anthropic.Anthropic()
    prompt = build_analysis_prompt(username, stats, games)
    with client.messages.stream(
        model="claude-opus-4-6",
        max_tokens=2048,
        thinking={"type": "adaptive"},
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        for text in stream.text_stream:
            yield text


def analyze_with_claude(username: str, stats: dict, games: list[dict]) -> None:
    """Stream Claude's analysis to stdout (CLI usage)."""
    print(f"\n{'═' * 60}")
    print(f"  Chess Strategy Analysis for {username}")
    print(f"{'═' * 60}\n")
    for text in stream_analysis_tokens(username, stats, games):
        print(text, end="", flush=True)
    print("\n")


# ─── CLI ────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Analyze your chess.com games with Claude AI"
    )
    parser.add_argument("username", help="Your chess.com username")
    parser.add_argument(
        "--months", type=int, default=2,
        help="Number of recent months to analyze (default: 2)"
    )
    parser.add_argument(
        "--min-games", type=int, default=5,
        help="Minimum number of games required for analysis (default: 5)"
    )
    args = parser.parse_args()

    username = args.username

    print(f"Fetching games for {username} from chess.com...")
    try:
        raw_games = fetch_games(username, num_months=args.months)
    except requests.exceptions.HTTPError as e:
        if e.response.status_code == 404:
            print(f"Error: Player '{username}' not found on chess.com.", file=sys.stderr)
            sys.exit(1)
        raise
    except requests.exceptions.ConnectionError:
        print("Error: Could not connect to chess.com. Check your internet connection.", file=sys.stderr)
        sys.exit(1)

    if not raw_games:
        print(f"No games found for {username} in the last {args.months} month(s).", file=sys.stderr)
        sys.exit(1)

    print(f"Parsing {len(raw_games)} games...")
    games = []
    for raw in raw_games:
        if raw.get("pgn") and raw.get("rules", "chess") == "chess":
            parsed = parse_pgn_game(raw, username)
            if parsed:
                games.append(parsed)

    # Filter out unknown time control / variants, focus on standard/rapid/blitz
    games = [g for g in games if g["outcome"] != "unknown"]

    if len(games) < args.min_games:
        print(
            f"Only found {len(games)} parseable games (minimum {args.min_games} required). "
            "Try increasing --months.",
            file=sys.stderr,
        )
        sys.exit(1)

    print(f"Analyzing {len(games)} games with Claude...\n")
    stats = aggregate_stats(games)
    analyze_with_claude(username, stats, games)


if __name__ == "__main__":
    main()
