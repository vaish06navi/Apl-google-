"""
Captain Cool — Voice-first Dream11 agent.
Run:  uvicorn main:app --reload --port 8000
Then open http://localhost:8000
"""
import json
import os
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import google.generativeai as genai
from google.api_core.exceptions import ResourceExhausted

# ---------- setup ----------
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
if not GEMINI_API_KEY:
    print("WARNING: set GEMINI_API_KEY env var before running.")
genai.configure(api_key=GEMINI_API_KEY)

DATA = Path(__file__).parent / "data"
PLAYERS = json.loads((DATA / "players.json").read_text())
PITCH = json.loads((DATA / "pitch.json").read_text())
WEATHER = json.loads((DATA / "weather.json").read_text())
INJURIES = json.loads((DATA / "injuries.json").read_text())
MATCH = json.loads((DATA / "match.json").read_text())

ALL_PLAYERS = {p["name"]: {**p, "team": team} for team, ps in PLAYERS.items() for p in ps}


# ---------- tools ----------
def get_match_briefing() -> dict:
    """One-shot briefing: match details, Dream11 rules, pitch report, weather, injuries, AND full player pool with form for BOTH teams. Call this FIRST. You will not need to call get_pitch_report / get_weather / get_player_form / get_injuries separately."""
    venue = MATCH["venue"]
    city = MATCH["city"]
    return {
        "match": MATCH,
        "pitch": PITCH.get(venue, {}),
        "weather": WEATHER.get(city, {}),
        "injuries": INJURIES,
        "players": PLAYERS,
    }

def optimize_xi(strategy: str = "balanced", picks: list[str] | None = None) -> dict:
    """
    Validate an 11-player squad against Dream11 constraints (credit cap,
    role limits, max-per-team). Pass `picks` as a list of 11 player names.
    Returns: validity, total credits, role breakdown, violations.
    """
    rules = MATCH["dream11_rules"]
    if not picks or len(picks) != 11:
        return {"error": "Provide exactly 11 player names in `picks`."}

    selected = []
    unknown = []
    for name in picks:
        p = ALL_PLAYERS.get(name)
        if not p:
            unknown.append(name)
        else:
            selected.append(p)
    if unknown:
        return {"error": f"unknown players: {unknown}"}

    total_credits = sum(p["credits"] for p in selected)
    role_counts: dict[str, int] = {}
    team_counts: dict[str, int] = {}
    for p in selected:
        role_counts[p["role"]] = role_counts.get(p["role"], 0) + 1
        team_counts[p["team"]] = team_counts.get(p["team"], 0) + 1

    violations = []
    if total_credits > rules["credit_cap"]:
        violations.append(f"over credit cap: {total_credits:.1f} > {rules['credit_cap']}")
    for role, (lo, hi) in rules["role_constraints"].items():
        c = role_counts.get(role, 0)
        if c < lo or c > hi:
            violations.append(f"{role} count {c} outside [{lo},{hi}]")
    for team, c in team_counts.items():
        if c > rules["max_per_team"]:
            violations.append(f"too many from {team}: {c} > {rules['max_per_team']}")
        if c < rules["min_per_team"]:
            violations.append(f"too few from {team}: {c} < {rules['min_per_team']}")

    # CX magic: how differential is this team vs the average user?
    avg_ownership = sum(p.get("ownership_pct", 50) for p in selected) / 11
    differential_score = round(100 - avg_ownership, 1)  # higher = more unique
    high_risk_count = sum(1 for p in selected if p.get("risk") == "high")
    low_risk_count = sum(1 for p in selected if p.get("risk") == "low")

    # rough projected points = sum of recent form
    def player_proj(p: dict) -> float:
        runs = sum(p.get("last5_runs", []) or [0]) / 5
        wkts = sum(p.get("last5_wickets", []) or [0]) / 5 * 25  # ~25pts per wicket
        return round(runs + wkts, 1)
    projected_total = round(sum(player_proj(p) for p in selected), 0)

    return {
        "valid": len(violations) == 0,
        "violations": violations,
        "total_credits": round(total_credits, 1),
        "credits_remaining": round(rules["credit_cap"] - total_credits, 1),
        "role_breakdown": role_counts,
        "team_breakdown": team_counts,
        "strategy": strategy,
        "differential_score": differential_score,
        "avg_ownership_pct": round(avg_ownership, 1),
        "high_risk_count": high_risk_count,
        "low_risk_count": low_risk_count,
        "projected_total_points": projected_total,
        "beat_the_crowd_pct": min(95, max(5, round(40 + differential_score * 0.5 + (projected_total - 350) * 0.1, 0))),
        "selected": [
            {
                "name": p["name"], "team": p["team"], "role": p["role"],
                "credits": p["credits"], "ownership_pct": p.get("ownership_pct"),
                "risk": p.get("risk"), "projected": player_proj(p),
            }
            for p in selected
        ],
    }


TOOLS = [get_match_briefing, optimize_xi]


# ---------- agent ----------
SYSTEM_PROMPT = """You are Captain Cool — a sharp Dream11 fantasy cricket scout. You don't just pick players; you help users WIN by making smarter picks than the crowd.

WORKFLOW:
1. Call get_match_briefing ONCE — returns match, pitch, weather, injuries, all players (with form, credits, ownership%, risk).
2. Drop any player with status="ruled out".
3. Tune your XI to the user's strategy:
   - "balanced" → mix of ownership 50-80% picks, target differential 25-40
   - "safe" / "low risk" → mostly low-risk + high-ownership picks, differential 10-25
   - "risky" / "high differential" → at least 3 sub-30% ownership picks, differential 45+
4. Pick exactly 11 within 100 credits. Constraints: WK 1-4, BAT 3-6, AR 1-4, BOWL 3-6, max 7 per team, min 4 per team.
5. Call optimize_xi ONCE with your picks to validate AND get the CX metrics (differential score, beat-the-crowd %, projected points).
6. Pick Captain (2x) and Vice-Captain (1.5x).
7. Return reply in this EXACT format (UI parses it):

**Your XI for <match>**
1. <Player Name> (<TEAM>, <ROLE>, <credits>cr)  ← Captain
2. <Player Name> (<TEAM>, <ROLE>, <credits>cr)  ← Vice-Captain
3. <Player Name> (<TEAM>, <ROLE>, <credits>cr)
... (lines 3 through 11)

**Credits:** X / 100  ·  **Projected:** Y pts  ·  **Differential:** Z  ·  **Beat the crowd:** W%
**Strategy:** <one-liner>
**Why these picks:**
- <pitch/weather angle in 1 line>
- <form/matchup angle in 1 line>
- <differential / captaincy logic in 1 line>

For follow-ups ("drop X", "too risky", "swap Y for Z"), re-optimize using cached briefing data — DO NOT call get_match_briefing again.

Be tight. Sound like a friend who knows cricket cold. Use cricket lingo (pitch, dew, powerplay, death overs) — but keep it readable.
"""

MODEL_NAME = os.environ.get("GEMINI_MODEL", "gemini-flash-latest")
model = genai.GenerativeModel(
    model_name=MODEL_NAME,
    tools=TOOLS,
    system_instruction=SYSTEM_PROMPT,
)
print(f"Using model: {MODEL_NAME}")

# session state — single-user demo, fine for hackathon
SESSIONS: dict[str, Any] = {}


# ---------- API ----------
app = FastAPI()

class ChatRequest(BaseModel):
    session_id: str = "default"
    message: str

class ChatResponse(BaseModel):
    reply: str
    tool_calls: list[str]

@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    chat_obj = SESSIONS.get(req.session_id)
    if chat_obj is None:
        chat_obj = model.start_chat(enable_automatic_function_calling=True)
        SESSIONS[req.session_id] = chat_obj

    try:
        resp = chat_obj.send_message(req.message)
    except ResourceExhausted as e:
        # Free tier: 5 RPM. Surface a clean message instead of a 500.
        retry_s = 30
        msg = str(e)
        if "retry in" in msg.lower():
            try:
                retry_s = int(float(msg.lower().split("retry in")[1].split("s")[0].strip()))
            except Exception:
                pass
        raise HTTPException(
            status_code=429,
            detail=f"Gemini free-tier quota hit (5 req/min). Wait ~{retry_s}s and try again, "
                   "or upgrade billing at https://aistudio.google.com/apikey, "
                   "or set GEMINI_MODEL=gemini-1.5-flash-latest for a different quota bucket.",
        )

    # collect tool calls from history (last turn only)
    tool_calls = []
    # walk back from end until we hit the previous user message
    for content in reversed(chat_obj.history):
        if content.role == "user" and getattr(content.parts[0], "text", None):
            break
        for part in content.parts:
            fn = getattr(part, "function_call", None)
            if fn and fn.name:
                tool_calls.append(fn.name)
    tool_calls.reverse()

    return ChatResponse(reply=resp.text or "(no reply)", tool_calls=tool_calls)

@app.post("/reset")
def reset(session_id: str = "default") -> dict:
    SESSIONS.pop(session_id, None)
    return {"ok": True}

@app.get("/")
def index() -> FileResponse:
    return FileResponse(Path(__file__).parent / "static" / "index.html")

app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
