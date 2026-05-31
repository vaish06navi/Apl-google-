# Captain Cool 🏏

Voice-first Dream11 fantasy cricket coach. Talk to it, it researches pitch / weather / form / injuries and builds your XI within 100 credits.

Built for **Agentic Premier League** — GDG Hyderabad, The Park.
<img width="3024" height="1964" alt="image" src="https://github.com/user-attachments/assets/537d3870-4ada-4597-87ff-ae2d7cd8fa5d" />


## Run

```bash
# 1. Install deps (use a venv if you like)
pip install -r requirements.txt

# 2. Set your Gemini API key (get one free at https://aistudio.google.com/apikey)
export GEMINI_API_KEY="your_key_here"

# 3. Start the server
uvicorn main:app --reload --port 8000

# 4. Open http://localhost:8000 in Chrome (Web Speech API)
```

## Demo script

1. Open the page. Click the mic.
2. Say: **"Build me a balanced Dream11 for tonight's match."**
3. Watch tool-call pills light up: `get_match_info` → `get_pitch_report` → `get_weather` → `get_player_form` → `get_injuries` → `optimize_xi`.
4. Final XI appears as cards with C / VC badges. Agent speaks the explanation.
5. Push back: **"Drop Russell, give me someone safer."** Agent re-optimizes live.

## Files

- `main.py` — FastAPI + Gemini 2.0 Flash agent + 6 tools
- `static/index.html` — single-page UI with Web Speech (STT + TTS)
- `data/*.json` — pre-baked match data (players, pitch, weather, injuries)

## Tools the agent calls

| Tool | Purpose |
|---|---|
| `get_match_info` | Today's match + Dream11 rules |
| `get_pitch_report` | Venue behavior, avg score, key insight |
| `get_weather` | Dew, rain, wind |
| `get_player_form` | Last 5 matches, role, credits |
| `get_injuries` | Availability per team |
| `optimize_xi` | Validates 11-player squad against credit cap + role + team-quota constraints |
