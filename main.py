import os
import asyncio
from typing import Dict, Any, List, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import httpx
from dotenv import load_dotenv

# Firebase
import firebase_admin
from firebase_admin import credentials, messaging

load_dotenv()

# ---------- CONFIG ----------

CRICKETDATA_API_KEY = os.getenv("CRICKETDATA_API_KEY")
CRICKETDATA_BASE_URL = os.getenv("CRICKETDATA_BASE_URL", "https://api.cricapi.com/v1")

if not CRICKETDATA_API_KEY:
    raise RuntimeError("CRICKETDATA_API_KEY not set")

# These paths might differ depending on your CricketData plan.
# Check docs and update if needed.
ENDPOINT_CURRENT_MATCHES = "currentMatches"     # documented free endpoint :contentReference[oaicite:2]{index=2}
ENDPOINT_CRICSCORE = "cricScore"               # +/-7 days fixtures/live/results :contentReference[oaicite:3]{index=3}
ENDPOINT_SCORECARD = "scorecard"               # TODO: confirm from CricketData docs
ENDPOINT_BALL_BY_BALL = "ballByBall"           # TODO: confirm from CricketData docs
ENDPOINT_SERIES_LIST = "series"                # TODO: confirm from CricketData docs
ENDPOINT_SERIES_INFO = "series_info"           # TODO: confirm from CricketData docs

FIREBASE_PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID")
FIREBASE_CRED_PATH = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")

# ---------- FIREBASE INIT ----------

if FIREBASE_CRED_PATH and os.path.exists(FIREBASE_CRED_PATH):
    cred = credentials.Certificate(FIREBASE_CRED_PATH)
    firebase_admin.initialize_app(cred)
else:
    print("⚠ Firebase not configured – notifications endpoints will still exist but won't send.")

# ---------- FASTAPI APP ----------

app = FastAPI(title="Cric Backend Real Data")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------- MODELS ----------

class RegisterNotificationRequest(BaseModel):
    device_token: str
    match_id: str
    platform: Optional[str] = "android"


class NotificationTestRequest(BaseModel):
    match_id: str
    title: str = "Match Update"
    body: str = "Test notification from backend"


# in-memory store; replace with DB in production
match_notification_tokens: Dict[str, List[str]] = {}

# Track WebSocket connections
active_match_connections: Dict[str, List[WebSocket]] = {}


# ---------- CRICKETDATA CLIENT ----------

class CricketDataClient:
    def __init__(self, api_key: str, base_url: str):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(timeout=15.0)

    async def _get(self, path: str, **params) -> Dict[str, Any]:
        url = f"{self.base_url}/{path}"
        q = {"apikey": self.api_key, **params}
        r = await self._client.get(url, params=q)
        if r.status_code != 200:
            raise HTTPException(status_code=502,
                                detail=f"CricketData error {r.status_code}: {r.text}")
        data = r.json()
        if not data.get("status", "success") == "success":
            # CricketData typically returns status + message
            raise HTTPException(status_code=502,
                                detail=f"CricketData API response: {data}")
        return data

    async def get_current_matches(self) -> Dict[str, Any]:
        return await self._get(ENDPOINT_CURRENT_MATCHES, offset=0)

    async def get_cricscore_window(self) -> Dict[str, Any]:
        """Last 7 + next 7 days fixtures/live/results."""
        return await self._get(ENDPOINT_CRICSCORE)

    async def get_scorecard(self, match_id: str) -> Dict[str, Any]:
        # Adjust param name according to docs, often 'id' or 'matchId'
        return await self._get(ENDPOINT_SCORECARD, id=match_id)

    async def get_ball_by_ball(self, match_id: str) -> Dict[str, Any]:
        return await self._get(ENDPOINT_BALL_BY_BALL, id=match_id)

    async def get_series_list(self) -> Dict[str, Any]:
        return await self._get(ENDPOINT_SERIES_LIST)

    async def get_series_info(self, series_id: str) -> Dict[str, Any]:
        return await self._get(ENDPOINT_SERIES_INFO, id=series_id)


cric_client = CricketDataClient(CRICKETDATA_API_KEY, CRICKETDATA_BASE_URL)


# ---------- HELPERS ----------

def build_live_match_summary(match: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convert CricketData currentMatches item into a simplified structure
    that matches your React Native UI needs.
    Shape of 'match' is documented in CricketData 'currentMatches' guide. :contentReference[oaicite:4]{index=4}
    """
    info = match.get("info", {})
    teams = info.get("teams", [])
    score = match.get("score", {})

    return {
        "id": match.get("id") or match.get("matchId") or info.get("id"),
        "name": info.get("name"),
        "series": info.get("series"),
        "venue": info.get("venue"),
        "status": info.get("status"),
        "teams": teams,
        "score": score,
        "date": info.get("date"),
    }


def build_graph_data_from_balls(balls: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Turn ball-by-ball feed into arrays your Graphs tab can use.
    Assumes each ball has: over, ball, runs, wicket(bool/int).
    You must tweak keys according to CricketData ball-by-ball schema. :contentReference[oaicite:5]{index=5}
    """
    runs_per_over: Dict[int, int] = {}
    wickets_per_over: Dict[int, int] = {}

    for b in balls:
        over = int(b.get("over", 0))
        runs = int(b.get("runs", 0))
        wicket = 1 if b.get("wicket") else 0

        runs_per_over[over] = runs_per_over.get(over, 0) + runs
        wickets_per_over[over] = wickets_per_over.get(over, 0) + wicket

    cumulative_runs = []
    run_rate = []
    total = 0

    overs_sorted = sorted(runs_per_over.keys())
    for over in overs_sorted:
        total += runs_per_over[over]
        cumulative_runs.append({"over": over, "runs": total})
        rr = total / over if over > 0 else 0
        run_rate.append({"over": over, "rr": round(rr, 2)})

    wickets_chart = [
        {"over": over, "wickets": wickets_per_over[over]} for over in overs_sorted
    ]

    return {
        "runs_per_over": [{"over": o, "runs": runs_per_over[o]} for o in overs_sorted],
        "cumulative_runs": cumulative_runs,
        "run_rate": run_rate,
        "wickets_per_over": wickets_chart,
    }


async def send_firebase_notification(tokens: List[str], title: str, body: str, data=None):
    if not firebase_admin._apps:
        print("Firebase not initialized; skipping notification send.")
        return

    message = messaging.MulticastMessage(
        tokens=tokens,
        notification=messaging.Notification(title=title, body=body),
        data=data or {},
    )
    response = messaging.send_multicast(message)
    print(f"Sent notifications: success {response.success_count}, failure {response.failure_count}")


# ---------- BASIC ROOT ----------

@app.get("/")
def root():
    return {"message": "Cric backend with real data is running"}


# ---------- MATCHES / LIVE / SCORECARD ----------

@app.get("/matches/live")
async def get_live_matches():
    data = await cric_client.get_current_matches()
    matches = data.get("data", [])
    simplified = [build_live_match_summary(m) for m in matches]
    return {"matches": simplified, "raw_count": len(matches)}


@app.get("/match/{match_id}/live")
async def get_match_live(match_id: str):
    data = await cric_client.get_current_matches()
    matches = data.get("data", [])
    match = next(
        (m for m in matches if str(m.get("id") or m.get("matchId")) == str(match_id)),
        None,
    )
    if not match:
        raise HTTPException(status_code=404, detail="Match not found in current matches")

    # In a real integration you might call a dedicated live endpoint here
    summary = build_live_match_summary(match)
    return {"match": summary}


@app.get("/match/{match_id}/scorecard")
async def get_match_scorecard(match_id: str):
    data = await cric_client.get_scorecard(match_id)
    # You will need to adjust this mapping according to the exact scorecard response
    return {"match_id": match_id, "scorecard": data}


# ---------- COMMENTARY (BALL-BY-BALL AS TEXT) ----------

@app.get("/match/{match_id}/commentary")
async def get_match_commentary(match_id: str):
    ball_data = await cric_client.get_ball_by_ball(match_id)
    # Assume ball_data["balls"] is a list newest->oldest or vice versa
    balls = ball_data.get("balls", [])

    commentary = []
    for b in balls:
        over = b.get("over")
        ball_no = b.get("ball")
        runs = b.get("runs")
        text = b.get("commentary") or f"{runs} run(s) at {over}.{ball_no}"
        commentary.append(
            {
                "over": over,
                "ball": ball_no,
                "runs": runs,
                "wicket": b.get("wicket"),
                "text": text,
            }
        )

    return {"match_id": match_id, "commentary": commentary}


# ---------- GRAPHS DATA ----------

@app.get("/match/{match_id}/graphs")
async def get_match_graphs(match_id: str):
    ball_data = await cric_client.get_ball_by_ball(match_id)
    balls = ball_data.get("balls", [])
    graphs = build_graph_data_from_balls(balls)
    return {"match_id": match_id, "graphs": graphs}


# ---------- SERIES ENDPOINTS ----------

@app.get("/series/current")
async def get_current_series():
    data = await cric_client.get_series_list()
    # Adjust mapping based on CricketData series schema
    return {"series": data.get("data", data)}


@app.get("/series/{series_id}")
async def get_series(series_id: str):
    data = await cric_client.get_series_info(series_id)
    return {"series": data}


# ---------- NOTIFICATIONS (FCM) ----------

@app.post("/notifications/register")
def register_notification(req: RegisterNotificationRequest):
    tokens = match_notification_tokens.setdefault(req.match_id, [])
    if req.device_token not in tokens:
        tokens.append(req.device_token)
    return {"status": "registered", "match_id": req.match_id}


@app.post("/notifications/test")
async def test_notification(req: NotificationTestRequest):
    tokens = match_notification_tokens.get(req.match_id, [])
    if not tokens:
        raise HTTPException(status_code=404, detail="No tokens registered for this match")

    await send_firebase_notification(tokens, req.title, req.body, data={"matchId": req.match_id})
    return {"status": "sent", "token_count": len(tokens)}


# ---------- WEBSOCKET: LIVE BALL-BY-BALL ----------

@app.websocket("/ws/match/{match_id}")
async def websocket_match(ws: WebSocket, match_id: str):
    await ws.accept()
    conns = active_match_connections.setdefault(match_id, [])
    conns.append(ws)
    print(f"WebSocket connected: match {match_id}, total {len(conns)}")

    last_ball_id: Optional[str] = None

    try:
        while True:
            # Poll CricketData ball-by-ball feed
            try:
                ball_data = await cric_client.get_ball_by_ball(match_id)
                balls = ball_data.get("balls", [])
            except HTTPException as e:
                await ws.send_json({"type": "error", "detail": str(e.detail)})
                await asyncio.sleep(5)
                continue

            # Assume each ball has unique 'id' or construct one
            new_events = []
            for b in balls:
                ball_id = str(
                    b.get("id")
                    or f"{b.get('over')}-{b.get('ball')}-{b.get('innings','1')}"
                )
                if ball_id == last_ball_id:
                    break
                new_events.append((ball_id, b))

            # send in reverse so we go oldest -> newest
            for ball_id, b in reversed(new_events):
                last_ball_id = ball_id
                await ws.send_json(
                    {
                        "type": "ball",
                        "id": ball_id,
                        "over": b.get("over"),
                        "ball": b.get("ball"),
                        "runs": b.get("runs"),
                        "wicket": b.get("wicket"),
                        "batsman": b.get("batsman"),
                        "bowler": b.get("bowler"),
                        "text": b.get("commentary"),
                    }
                )

            await asyncio.sleep(4)  # polling interval

    except WebSocketDisconnect:
        print(f"WebSocket disconnected for match {match_id}")
    finally:
        if match_id in active_match_connections and ws in active_match_connections[match_id]:
            active_match_connections[match_id].remove(ws)
