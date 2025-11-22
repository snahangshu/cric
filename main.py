from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Dict, Any

app = FastAPI()

# Allow React Native app to call API (Android emulator / device)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # in prod, restrict this
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# -------------------
# Mock data
# -------------------

matches = [
    {
        "id": 1,
        "series": "South Africa tour of India 2025",
        "match_label": "SA vs IND, 2nd Test",
        "venue": "Barsapara Stadium, Guwahati, Assam, India",
        "format": "Test",
        "status": "Live",
        "day": "Day 1",
        "session": "Session 3",
        "teams": {
            "home": {"code": "IND", "name": "India"},
            "away": {"code": "SA", "name": "South Africa"},
        },
        "score_summary": {
            "SA": {"runs": 175, "wickets": 3, "overs": 60.3, "innings": "1st Inn"},
            "IND": {"note": "Yet to bat"},
        },
        "win_predictor": {
            "IND": 50,
            "SA": 25,
            "DRAW": 25,
        },
    },
    {
        "id": 2,
        "series": "The Ashes 2025-26",
        "match_label": "ENG vs AUS, 1st Test",
        "venue": "Optus Stadium, Perth, Australia",
        "format": "Test",
        "status": "Live",
        "day": "Day 2",
        "session": "Session 2",
        "teams": {
            "home": {"code": "AUS", "name": "Australia"},
            "away": {"code": "ENG", "name": "England"},
        },
        "score_summary": {
            "ENG": {"innings1": "172", "innings2": "164"},
            "AUS": {"innings1": "132", "innings2": "136-1"},
        },
        "win_predictor": {
            "AUS": 60,
            "ENG": 15,
            "DRAW": 25,
        },
    },
]

live_details: Dict[int, Dict[str, Any]] = {
    1: {
        "match_id": 1,
        "curr_innings_team": "SA",
        "score": "175-3",
        "overs": 60.3,
        "crr": 2.89,
        "day": "Day 1",
        "session": "Session 3",
        "overs_left_today": 29.3,
        "current_batters": [
            {
                "name": "Tristan Stubbs",
                "runs": 43,
                "balls": 105,
                "fours": 4,
                "sixes": 1,
                "sr": 41.0,
                "strike": True,
            },
            {
                "name": "Tony de Zorzi",
                "runs": 2,
                "balls": 5,
                "fours": 0,
                "sixes": 0,
                "sr": 40.0,
                "strike": False,
            },
        ],
        "current_bowler": {
            "name": "Jasprit Bumrah",
            "overs": 14.3,
            "maidens": 1,
            "runs": 30,
            "wickets": 1,
            "econ": 2.07,
        },
        "partnership": {"runs": 9, "balls": 19},
        "win_predictor": {"IND": 50, "SA": 25, "DRAW": 25},
    }
}

scorecards: Dict[int, Dict[str, Any]] = {
    1: {
        "match_id": 1,
        "innings": [
            {
                "team": "SA 1st Inn",
                "total": "175-3",
                "overs": 60.3,
                "batting": [
                    {
                        "name": "Aiden Markram",
                        "dismissal": "b Bumrah",
                        "runs": 38,
                        "balls": 81,
                        "fours": 5,
                        "sixes": 0,
                        "sr": 46.91,
                    },
                    {
                        "name": "Ryan Rickelton",
                        "dismissal": "c R Pant b Yadav",
                        "runs": 35,
                        "balls": 82,
                        "fours": 5,
                        "sixes": 0,
                        "sr": 42.68,
                    },
                    {
                        "name": "Tristan Stubbs",
                        "dismissal": "not out",
                        "runs": 43,
                        "balls": 105,
                        "fours": 4,
                        "sixes": 1,
                        "sr": 40.95,
                    },
                    {
                        "name": "Temba Bavuma (c)",
                        "dismissal": "c Jaiswal b Jadeja",
                        "runs": 41,
                        "balls": 92,
                        "fours": 5,
                        "sixes": 0,
                        "sr": 44.57,
                    },
                    {
                        "name": "Tony de Zorzi",
                        "dismissal": "not out",
                        "runs": 2,
                        "balls": 5,
                        "fours": 0,
                        "sixes": 0,
                        "sr": 40.0,
                    },
                ],
                "extras": {
                    "total": 16,
                    "breakdown": {"b": 8, "lb": 6, "nb": 2, "w": 0},
                },
            }
        ],
    }
}


# -------------------
# Helper
# -------------------

def find_match(match_id: int) -> Dict[str, Any]:
    for m in matches:
        if m["id"] == match_id:
            return m
    raise HTTPException(status_code=404, detail="Match not found")


# -------------------
# Routes
# -------------------

@app.get("/matches/live")
def get_live_matches():
    return {"matches": matches}


@app.get("/match/{match_id}/live")
def get_match_live(match_id: int):
    match = find_match(match_id)
    detail = live_details.get(match_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Live details not found")
    return {"match": match, "live": detail}


@app.get("/match/{match_id}/scorecard")
def get_match_scorecard(match_id: int):
    match = find_match(match_id)
    scorecard = scorecards.get(match_id)
    if not scorecard:
        raise HTTPException(status_code=404, detail="Scorecard not found")
    return {"match": match, "scorecard": scorecard}
