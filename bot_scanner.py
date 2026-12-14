import csv
import html
import json
import os
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
import requests

# ==========================================================
# VALUESCAN PRO — PRODUCTION CONFIGURATION (OPTION B)
# ==========================================================
# Secrets are loaded from environment variables (GitHub Secrets).
# Never hardcode API keys or tokens in a public repository.
ODDS_API_KEY = os.getenv("ODDS_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "@ValueScan_Pro").strip()

# --- DISPLAY & CURRENCY ---
CURRENCY_SYMBOL = "$"
EXAMPLE_BUDGET = 100.0

# --- STRATEGY SWITCHES ---
ENABLE_ARBITRAGE = True
ENABLE_CONSERVATIVE_SINGLES = True
ENABLE_BONUS_COMBO = True
ENABLE_DAILY_WATCHLIST = True  # Fallback: 1 strongest favorite/day if 0 arb/+EV alerts posted today

# --- ARBITRAGE SETTINGS (PRIORITY 1) ---
MIN_ARB_PROFIT = 0.005       # +0.5% minimum locked profit
MAX_ARB_PROFIT = 0.12        # +12.0% cap (filters palpable pricing errors)

# --- CONSERVATIVE SINGLES SETTINGS (PRIORITY 2 — TUNED) ---
MIN_TRUE_PROB = 0.55         # Minimum 55% true win probability
MIN_ODD = 1.15               # Minimum decimal odds
MAX_ODD = 1.95               # Maximum decimal odds
MIN_EV = 0.01                # +1.0% minimum positive edge
MAX_EV = 0.10                # +10.0% ceiling (blocks stale Pinnacle / pricing errors)
KELLY_FRACTION = 0.125       # 1/8 Kelly (low-variance sizing)
MAX_STAKE_PCT = 1.5          # Hard cap: 1.5% of bankroll max

# --- 2-LEG BONUS COMBO SETTINGS (PRIORITY 3) ---
COMBO_KELLY_FRACTION = 0.0625  # 1/16 Kelly
COMBO_MAX_STAKE_PCT = 0.5      # Hard cap: 0.5% of bankroll max
COMBO_MIN_PROB = 0.35          # Minimum 35% combined win chance
MAX_COMBOS_PER_RUN = 1         # Keep the channel clean & disciplined

# --- DAILY WATCHLIST FALLBACK SETTINGS (PRIORITY 4 — FAIR PRICE, NOT +EV) ---
WATCHLIST_MIN_PROB = 0.70      # Strongest favorites only (>= 70% true win chance)
WATCHLIST_MIN_ODD = 1.12       # Minimum decimal odds
WATCHLIST_MAX_ODD = 1.55       # Maximum decimal odds
WATCHLIST_MIN_EV = -0.05       # Low margin only (within 5% of Pinnacle fair value)
WATCHLIST_MAX_STAKE_PCT = 1.0  # Flat conservative cap: 1.0% of bankroll max

# --- MARKET CONSENSUS GUARDRAIL ---
MIN_BOOKMAKERS_CONSENSUS = 3   # Require at least 3 approved books pricing the exact line
MAX_OUTLIER_RATIO = 1.15       # Block any bookmaker >15% above market median

# --- APPROVED ZERO-COMMISSION BOOKMAKERS (10 MAX = 1 CREDIT PER MARKET) ---
SHARP_BOOK = "pinnacle"
PRIMARY_BOOK = "onexbet"       # 1xBet prioritized whenever it qualifies or is close to best
APPROVED_BOOKMAKERS = [
    "pinnacle",
    "onexbet",
    "marathonbet",
    "betonlineag",
    "everygame",
    "sport888",
    "williamhill",
    "unibet_fr",
    "betclic_fr",
    "betsson",
]
BOOKMAKERS_PARAM = ",".join(APPROVED_BOOKMAKERS)

# --- STRICT SPORTS WHITELIST (MEN'S TOP-TIER FOOTBALL + NBA + ACTIVE TENNIS) ---
MENS_FOOTBALL_WHITELIST = {
    "soccer_uefa_champs_league": "UEFA Champions League",
    "soccer_uefa_europa_league": "UEFA Europa League",
    "soccer_uefa_europa_conference_league": "UEFA Conference League",
    "soccer_epl": "English Premier League",
    "soccer_spain_la_liga": "Spanish La Liga",
    "soccer_italy_serie_a": "Italian Serie A",
    "soccer_germany_bundesliga": "German Bundesliga",
    "soccer_france_ligue_one": "French Ligue 1",
    "soccer_netherlands_eredivisie": "Dutch Eredivisie",
    "soccer_portugal_primeira_liga": "Portuguese Primeira Liga",
    "soccer_turkey_super_league": "Turkish Süper Lig",
    "soccer_brazil_campeonato": "Brasileirão Série A",
    "soccer_argentina_primera_division": "Argentine Liga Profesional",
    "soccer_usa_mls": "Major League Soccer (MLS)",
    "soccer_mexico_ligamx": "Mexican Liga MX",
}

TOTALS_PRIORITY_FOOTBALL = {
    "soccer_uefa_champs_league",
    "soccer_epl",
    "soccer_spain_la_liga",
    "soccer_italy_serie_a",
    "soccer_germany_bundesliga",
    "soccer_france_ligue_one",
}

BASKETBALL_WHITELIST = {
    "basketball_nba": "NBA Basketball",
}

# --- FREE-TIER QUOTA & SCHEDULE CONTROLS ---
DAILY_CREDIT_LIMIT = 15
MAX_CREDITS_PER_RUN = 5
MIN_MONTHLY_RESERVE = 10
MAX_HOURS_AHEAD = 48
DAILY_BRIEFING_HOUR_UTC = 8

STATE_FILE = "state.json"
CSV_FILE = "bet_history.csv"

# --- 30 ROTATING DAILY DISCIPLINE & RISK BRIEFINGS ---
DAILY_BRIEFINGS = [
    ("Small edges compound; ego destroys bankrolls.",
     "A disciplined 2% mathematical edge repeated over months outperforms lucky lottery parlays every single year. Focus on steady process rather than chasing overnight jackpots.",
     "Stick strictly to 1%–1.5% on conservative singles and 0.5% max on bonus 2-leg combos."),
    ("No bet is better than a forced bet.",
     "When the scanner stays quiet, it is protecting your capital. Sportsbooks make their biggest profits from bettors who force action out of boredom.",
     "Never chase losses or invent bets outside your pre-set risk limits."),
    ("Play the price, never your favorite team.",
     "Even the heaviest favorite in football or basketball can draw or lose on a tough night. We only act when the sportsbook's odds pay more than the true mathematical risk.",
     "Keep your betting bankroll strictly separate from essential living expenses."),
    ("Verify live odds before clicking confirm.",
     "Market prices move fast, especially on arbitrage gaps. If one leg drops before you place it, the locked margin disappears immediately.",
     "Always confirm every leg is live at the listed odds before placing your first stake."),
    ("Variance is normal; discipline is optional.",
     "Even a 70% favorite loses 3 out of 10 times on average. Short losing streaks are mathematically guaranteed—how you size your stakes decides whether you survive them.",
     "Never double your stake after a loss. Flat, capped sizing keeps you in the game."),
    ("Protect your downside first.",
     "Professionals think in terms of risk before reward. Keeping drawdowns small ensures you always have capital ready when clear pricing gaps appear.",
     "Scale every $100 alert example proportionally to your own real bankroll."),
    ("Singles build wealth; long parlays build sportsbooks.",
     "Every extra leg in a traditional parlay multiplies the bookmaker's built-in margin against you. That is why singles remain the backbone of ValueScan Pro.",
     "Treat any 2-leg bonus combo strictly as optional micro-risk (0.5% max)."),
    ("Respect the sharp market.",
     "Rather than guessing from headlines or gut feelings, our engine measures prices against Pinnacle's sharp consensus—the most efficient public benchmark in sports.",
     "Only wager disposable funds you can comfortably afford to lose."),
    ("Track every single ticket.",
     "Memory tricks every bettor into remembering wins and forgetting losses. Logging stakes, odds, and results is the only way to measure true discipline.",
     "Review your real bankroll balance weekly rather than judging performance off one game."),
    ("Patience pays more than activity.",
     "You do not get paid for how many bets you place in a week—you get paid for the quality of the prices you take.",
     "Skip any alert whose odds have already dropped below fair value."),
    ("Arbitrage requires calm execution.",
     "A 1.5% locked arbitrage margin is small by design—one rushed typo or miscalculated stake can wipe out ten clean wins.",
     "Double-check team names, market type (Winner vs. Over/Under), and stake splits before confirming."),
    ("Never bet money needed tomorrow.",
     "Emotional pressure ruins decision-making. The moment you need a bet to win to pay a bill, discipline vanishes.",
     "Set a fixed monthly ceiling and walk away the moment you reach it."),
    ("Focus on long-term expected value.",
     "A smart bet can still lose, and a terrible bet can get lucky and win. Judge your decisions by the math before kickoff, not just the final whistle.",
     "Stay consistent across hundreds of events instead of reacting to one upset."),
    ("Watch out for obvious pricing errors.",
     "If a sportsbook displays an absurdly huge arbitrage gap, it may be a technical glitch that gets voided after kickoff—leaving your other leg exposed.",
     "Our engine automatically filters extreme outliers above 12%, but always apply common sense."),
    ("Bankroll management is your seatbelt.",
     "Even the best analytical edge in the world leads to ruin if stakes are oversized. Fractional Kelly sizing exists to prevent catastrophic drawdowns.",
     "Never exceed 1.5% of total bankroll on a single match."),
    ("Keep multiple accounts funded smoothly.",
     "Arbitrage opportunities split across two sportsbooks vanish quickly if you have to scramble to deposit funds at the last minute.",
     "Only participate in arbitrage if you have ready balances on the listed sportsbooks."),
    ("Ignore social media hype.",
     "Loud 'guaranteed 100% lock' claims online are marketing traps. In real sports analytics, transparency and probability replace hype.",
     "No sports outcome is ever 100% guaranteed—size every position with humility."),
    ("Two-way markets create cleaner pricing.",
     "Basketball, Tennis, and Football Over/Under markets eliminate the draw, which often creates tighter margins and cleaner arbitrage opportunities.",
     "Confirm whether a football pick is Match Winner (1X2) or Over/Under Goals before placing it."),
    ("Don't confuse a heavy favorite with a sure thing.",
     "A 1.35 favorite still loses roughly one out of every four matches. Backing heavy favorites at bad prices slowly drains accounts.",
     "We clearly label the difference between +EV pricing edges and Fair-Price Watchlist favorites."),
    ("Stay calm during winning streaks too.",
     "Overconfidence after five straight wins causes more blown bankrolls than losing streaks. Increasing stakes too fast hands back weeks of careful work.",
     "Recalculate your stake percentages calmly rather than jumping sizes emotionally."),
    ("Time your entries carefully.",
     "Pre-match pricing stabilizes closer to kickoff as lineups and sharp volume enter the market. Avoid forcing early-week guesses with thin liquidity.",
     "Focus on upcoming events within the 48-hour window where consensus is strongest."),
    ("Understand your real profit margin.",
     "On betting exchanges, commissions silently eat away small edges. That is why ValueScan Pro filters out commission exchanges automatically.",
     "Always factor in any local withdrawal or currency fees on your sportsbooks."),
    ("Consistency beats intensity.",
     "Checking alerts calmly once or twice a day with strict rules beats staring at live scores for twelve hours chasing action.",
     "Avoid live in-play tilt betting when a pre-match pick goes behind."),
    ("Know when to pass.",
     "If a bookmaker limits your stake or adjusts the line while you are logging in, simply close the app and wait for the next opportunity.",
     "There is always another match tomorrow—never force a downgraded price."),
    ("Read the tournament and kickoff time carefully.",
     "Top-tier competitions have far deeper liquidity and fairer pricing than obscure youth or lower-division fixtures.",
     "Verify the exact match, league, and kickoff time before placing any wager."),
    ("Small steady gains add up.",
     "Growing a bankroll slowly without wild swings is boring—and that is exactly what disciplined quantitative strategy looks like.",
     "Protect your starting capital above everything else."),
    ("Never chase a 'break-even' bet.",
     "Trying to win back today's loss on the last game of the night is the oldest trap in sports betting. Accept red days calmly and reset tomorrow.",
     "Close your betting apps immediately if you feel frustrated after an upset."),
    ("Treat analytics like a business.",
     "Businesses track expenses, manage risk, and demand positive margins on every transaction. Apply that exact mindset to your bankroll.",
     "Never risk more than your daily cap regardless of how confident you feel."),
    ("Consensus protects against traps.",
     "Comparing multiple major sportsbooks against Pinnacle helps expose isolated stale lines and pricing traps before you click confirm.",
     "If a price looks drastically different on your app than in the alert, skip it."),
    ("Long-term survival is the #1 rule.",
     "You cannot benefit from mathematical edges next month if you bust your bankroll today. Defense always comes before offense.",
     "Stick strictly to capped stakes, verified odds, and disposable capital only."),
]


# ==========================================================
# STATE & PERSISTENCE HELPERS
# ==========================================================
def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def today_utc_str() -> str:
    return utc_now().strftime("%Y-%m-%d")


def load_state() -> dict:
    default = {
        "sent_alerts": {},
        "last_scanned": {},
        "last_briefing_date": "",
        "last_tip_date": "",
        "last_watchlist_date": "",
        "daily_credits": {"date": today_utc_str(), "used": 0},
    }
    if not os.path.exists(STATE_FILE):
        return default
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        for k, v in default.items():
            data.setdefault(k, v)
        if data["daily_credits"].get("date") != today_utc_str():
            data["daily_credits"] = {"date": today_utc_str(), "used": 0}
        return data
    except (json.JSONDecodeError, OSError):
        return default


def prune_old_alerts(state: dict, days: int = 7) -> None:
    cutoff = utc_now() - timedelta(days=days)
    cleaned = {}
    for k, ts in state.get("sent_alerts", {}).items():
        try:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            if dt >= cutoff:
                cleaned[k] = ts
        except (ValueError, TypeError):
            continue
    state["sent_alerts"] = cleaned


def save_state(state: dict) -> None:
    prune_old_alerts(state)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, sort_keys=True)


def log_to_csv(alert_type: str, tournament: str, match: str, kickoff: str,
               market: str, pick: str, edge_pct: float, stake_info: str) -> None:
    file_exists = os.path.exists(CSV_FILE)
    with open(CSV_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow([
                "logged_utc", "type", "tournament", "match", "kickoff_utc",
                "market", "pick", "edge_pct", "stake_info", "result"
            ])
        writer.writerow([
            utc_now().strftime("%Y-%m-%d %H:%M"),
            alert_type,
            tournament,
            match,
            kickoff,
            market,
            pick,
            round(edge_pct * 100, 2),
            stake_info,
            "PENDING",
        ])


# ==========================================================
# MATH ENGINE: POWER DE-VIGGING & KELLY SIZING
# ==========================================================
def power_devig(odds_dict: dict) -> dict:
    """
    Removes bookmaker margin using the Power method (finds k > 1 such that
    sum((1 / odd_i) ** k) == 1.0). Eliminates favorite-longshot bias.
    """
    implied = {k: 1.0 / v for k, v in odds_dict.items() if v > 1.0}
    if len(implied) < 2:
        return {}

    total = sum(implied.values())
    if total <= 1.0:
        return {k: q / total for k, q in implied.items()}

    def power_sum(exp: float) -> float:
        return sum(q ** exp for q in implied.values())

    low = 1.0
    high = 10.0
    while power_sum(high) > 1.0 and high < 1000.0:
        high *= 2.0

    for _ in range(60):
        mid = (low + high) / 2.0
        if power_sum(mid) > 1.0:
            low = mid
        else:
            high = mid

    k_exp = (low + high) / 2.0
    probs = {k: q ** k_exp for k, q in implied.items()}
    norm = sum(probs.values())
    return {k: p / norm for k, p in probs.items()}


def fractional_kelly_pct(true_prob: float, odd: float, fraction: float, max_pct: float) -> float:
    ev = (true_prob * odd) - 1.0
    if ev <= 0 or odd <= 1.0:
        return 0.0
    full_kelly = ev / (odd - 1.0)
    pct = min((full_kelly * fraction) * 100.0, max_pct)
    return round(pct, 2)


# ==========================================================
# FORMATTING & TELEGRAM MESSAGING
# ==========================================================
def format_money(amount: float) -> str:
    if amount >= 1000:
        return f"{CURRENCY_SYMBOL}{amount:,.0f}"
    return f"{CURRENCY_SYMBOL}{amount:.2f}"


def parse_kickoff(commence_time: str):
    """Returns formatted kickoff string only if the match starts within MAX_HOURS_AHEAD."""
    try:
        dt = datetime.fromisoformat(commence_time.replace("Z", "+00:00"))
        now = utc_now()
        if dt <= now or dt > now + timedelta(hours=MAX_HOURS_AHEAD):
            return None
        return dt.strftime("%b %d, %Y — %H:%M UTC")
    except (ValueError, TypeError):
        return None


def format_outcome_label(market_key: str, name: str, home_team: str, away_team: str, point=None) -> str:
    if market_key == "totals":
        pt_str = f"{point:g}" if point is not None else ""
        return f"{name} {pt_str} Goals".strip()

    if name.strip().lower() == "draw":
        return "Draw (X)"
    if name == home_team:
        return f"{home_team} to Win (Home)"
    if name == away_team:
        return f"{away_team} to Win (Away)"
    return f"{name} to Win"


def send_telegram_message(text: str) -> bool:
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("[ERROR] Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID.")
        return False

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    try:
        resp = requests.post(url, json=payload, timeout=15)
        if resp.status_code != 200:
            print(f"[TELEGRAM ERROR] {resp.status_code}: {resp.text}")
            return False
        return True
    except requests.RequestException as exc:
        print(f"[TELEGRAM NETWORK ERROR] {exc}")
        return False


def maybe_send_daily_briefing(state: dict) -> None:
    now = utc_now()
    today = today_utc_str()
    if state.get("last_briefing_date") == today:
        return
    if now.hour < DAILY_BRIEFING_HOUR_UTC:
        return

    day_index = (now.timetuple().tm_yday - 1) % len(DAILY_BRIEFINGS)
    principle, body, risk_reminder = DAILY_BRIEFINGS[day_index]

    text = (
        f"☀️ <b>DAILY DISCIPLINE BRIEFING — ValueScan Pro</b>\n\n"
        f"🧠 <b>Today's Principle:</b> <i>{html.escape(principle)}</i>\n\n"
        f"{html.escape(body)}\n\n"
        f"🛡️ <b>Risk Reminder:</b> {html.escape(risk_reminder)}\n\n"
        f"<i>📡 Automated scanners are active across NBA, Tennis &amp; Top Men's Football.</i>"
    )
    if send_telegram_message(text):
        state["last_briefing_date"] = today
        print(f"[BRIEFING] Daily briefing #{day_index + 1} published for {today}.")
        time.sleep(1.5)


# ==========================================================
# THE ODDS API — ZERO-CREDIT DISCOVERY + QUOTA-SAFE FETCH
# ==========================================================
def discover_active_sports() -> dict:
    url = "https://api.the-odds-api.com/v4/sports"
    try:
        resp = requests.get(url, params={"apiKey": ODDS_API_KEY}, timeout=15)
        resp.raise_for_status()
        sports_list = resp.json()
    except requests.RequestException as exc:
        print(f"[API ERROR - /sports] {exc}")
        return {}

    active = {}
    for s in sports_list:
        if not s.get("active") or s.get("has_outrights"):
            continue
        key = s.get("key", "")
        title = s.get("title", key)

        if key in BASKETBALL_WHITELIST:
            active[key] = BASKETBALL_WHITELIST[key]
        elif key in MENS_FOOTBALL_WHITELIST:
            active[key] = MENS_FOOTBALL_WHITELIST[key]
        elif key.startswith("tennis_atp_") or key.startswith("tennis_wta_"):
            active[key] = title

    return active


def has_upcoming_events(sport_key: str) -> bool:
    url = f"https://api.the-odds-api.com/v4/sports/{sport_key}/events"
    try:
        resp = requests.get(url, params={"apiKey": ODDS_API_KEY}, timeout=15)
        if resp.status_code != 200:
            return False
        events = resp.json()
        return any(parse_kickoff(ev.get("commence_time", "")) is not None for ev in events)
    except requests.RequestException:
        return False


def fetch_odds(sport_key: str, market_key: str):
    url = f"https://api.the-odds-api.com/v4/sports/{sport_key}/odds"
    params = {
        "apiKey": ODDS_API_KEY,
        "bookmakers": BOOKMAKERS_PARAM,
        "markets": market_key,
        "oddsFormat": "decimal",
    }
    try:
        resp = requests.get(url, params=params, timeout=15)
        if resp.status_code in (401, 429):
            print(f"[API ERROR {resp.status_code}] Key invalid or quota reached.")
            return [], 0
        resp.raise_for_status()
        rem_raw = resp.headers.get("x-requests-remaining")
        remaining = int(float(rem_raw)) if rem_raw is not None else None
        print(f"[API] Scanned {sport_key} ({market_key}) | Monthly credits left: {remaining}")
        return resp.json(), remaining
    except requests.RequestException as exc:
        print(f"[API ERROR - {sport_key}/{market_key}] {exc}")
        return [], None


# ==========================================================
# MARKET EXTRACTION & GUARDRAILS
# ==========================================================
def extract_market_groups(event: dict, market_key: str) -> list:
    grouped = {}
    approved_set = set(APPROVED_BOOKMAKERS)

    for bm in event.get("bookmakers", []):
        bm_key = bm["key"]
        if bm_key not in approved_set:
            continue
        for mkt in bm.get("markets", []):
            if mkt["key"] != market_key:
                continue

            by_point = {}
            for o in mkt.get("outcomes", []):
                price = o.get("price", 0)
                if price <= 1.0:
                    continue
                pt = o.get("point") if market_key == "totals" else None
                by_point.setdefault(pt, {})[o["name"]] = price

            for pt, outcome_map in by_point.items():
                if len(outcome_map) < 2:
                    continue
                grouped.setdefault(pt, {})[bm_key] = {
                    "title": bm["title"],
                    "outcomes": outcome_map,
                }

    results = []
    for pt, books_map in grouped.items():
        counts = [len(b["outcomes"]) for b in books_map.values()]
        if not counts:
            continue
        expected_len = max(set(counts), key=counts.count)
        clean_books = {
            bk: bdata for bk, bdata in books_map.items()
            if len(bdata["outcomes"]) == expected_len
        }
        if len(clean_books) >= MIN_BOOKMAKERS_CONSENSUS:
            results.append({"point": pt, "books": clean_books, "expected_len": expected_len})

    return results


def compute_medians(books_map: dict) -> dict:
    prices_by_outcome = {}
    for bdata in books_map.values():
        for name, price in bdata["outcomes"].items():
            prices_by_outcome.setdefault(name, []).append(price)
    return {name: statistics.median(vals) for name, vals in prices_by_outcome.items() if vals}


def detect_arbitrage(event: dict, market_key: str, group: dict, diagnostics: dict) -> dict:
    books_map = group["books"]
    medians = compute_medians(books_map)
    best_odds = {}

    for bm_key, bdata in books_map.items():
        for name, price in bdata["outcomes"].items():
            med = medians.get(name, price)
            if price > med * MAX_OUTLIER_RATIO:
                continue

            if name not in best_odds:
                best_odds[name] = {"price": price, "bookmaker": bdata["title"], "bm_key": bm_key}
            else:
                cur = best_odds[name]
                if price > cur["price"] or (price == cur["price"] and bm_key == PRIMARY_BOOK):
                    best_odds[name] = {"price": price, "bookmaker": bdata["title"], "bm_key": bm_key}

    if len(best_odds) != group["expected_len"]:
        return {}

    unique_books = {v["bm_key"] for v in best_odds.values()}
    if len(unique_books) < 2:
        return {}

    inv_sum = sum(1.0 / v["price"] for v in best_odds.values())
    if diagnostics["best_arb_inv_sum"] is None or inv_sum < diagnostics["best_arb_inv_sum"]:
        diagnostics["best_arb_inv_sum"] = inv_sum

    if inv_sum >= 1.0:
        return {}

    profit_pct = (1.0 / inv_sum) - 1.0
    if not (MIN_ARB_PROFIT <= profit_pct <= MAX_ARB_PROFIT):
        return {}

    home_team = event["home_team"]
    away_team = event["away_team"]
    point = group["point"]

    def sort_key(name: str) -> int:
        low = name.strip().lower()
        if low == "over" or name == home_team:
            return 0
        if low == "draw":
            return 1
        return 2

    legs = []
    for outcome_name in sorted(best_odds.keys(), key=sort_key):
        info = best_odds[outcome_name]
        stake = round(EXAMPLE_BUDGET * ((1.0 / info["price"]) / inv_sum), 2)
        legs.append({
            "action": format_outcome_label(market_key, outcome_name, home_team, away_team, point),
            "bookmaker": info["bookmaker"],
            "bm_key": info["bm_key"],
            "odd": info["price"],
            "stake": stake,
        })

    guaranteed_profit = round((EXAMPLE_BUDGET / inv_sum) - EXAMPLE_BUDGET, 2)
    return {
        "profit_pct": profit_pct,
        "guaranteed_profit": guaranteed_profit,
        "legs": legs,
        "point": point,
    }


def evaluate_market_picks(event: dict, tournament: str, kickoff: str,
                          market_key: str, group: dict, diagnostics: dict):
    """
    Evaluates a consensus market using Pinnacle Power De-Vigging.
    Returns (ev_qualifying_list, watchlist_candidates_list).
    """
    books_map = group["books"]
    if SHARP_BOOK not in books_map:
        return [], []

    sharp_outcomes = books_map[SHARP_BOOK]["outcomes"]
    true_probs = power_devig(sharp_outcomes)
    if not true_probs:
        return [], []

    medians = compute_medians(books_map)
    home_team = event["home_team"]
    away_team = event["away_team"]
    match_name = f"{home_team} vs {away_team}"
    point = group["point"]

    ev_qualifying = []
    watchlist_candidates = []

    for bm_key, bdata in books_map.items():
        if bm_key == SHARP_BOOK:
            continue
        for sel, odd in bdata["outcomes"].items():
            true_p = true_probs.get(sel)
            if not true_p:
                continue

            med = medians.get(sel, odd)
            if odd > med * MAX_OUTLIER_RATIO:
                continue

            ev = (true_p * odd) - 1.0
            action_label = format_outcome_label(market_key, sel, home_team, away_team, point)

            # Track closest favorite candidate for diagnostic logging
            if true_p >= MIN_TRUE_PROB and (MIN_ODD <= odd <= MAX_ODD):
                best_diag = diagnostics["best_ev_seen"]
                if best_diag is None or ev > best_diag["ev"]:
                    diagnostics["best_ev_seen"] = {
                        "match": match_name,
                        "action": action_label,
                        "bookmaker": bdata["title"],
                        "odd": odd,
                        "true_prob": true_p,
                        "ev": ev,
                    }

            base_pick = {
                "event_id": event["id"],
                "tournament": tournament,
                "kickoff": kickoff,
                "match": match_name,
                "market": market_key,
                "point": point,
                "selection": sel,
                "action": action_label,
                "bm_key": bm_key,
                "bookmaker": bdata["title"],
                "odd": odd,
                "fair_odd": round(1.0 / true_p, 2),
                "true_prob": true_p,
                "ev": ev,
            }

            # Priority 2: Strict +EV Conservative Single
            if (
                true_p >= MIN_TRUE_PROB
                and (MIN_ODD <= odd <= MAX_ODD)
                and (MIN_EV <= ev <= MAX_EV)
            ):
                stake_pct = fractional_kelly_pct(true_p, odd, KELLY_FRACTION, MAX_STAKE_PCT)
                p_copy = dict(base_pick)
                p_copy["stake_pct"] = stake_pct
                p_copy["example_stake"] = round(EXAMPLE_BUDGET * (stake_pct / 100.0), 2)
                ev_qualifying.append(p_copy)

            # Priority 4: Daily Strongest Favorite Watchlist (Fair Price, Low Margin)
            if (
                true_p >= WATCHLIST_MIN_PROB
                and (WATCHLIST_MIN_ODD <= odd <= WATCHLIST_MAX_ODD)
                and (WATCHLIST_MIN_EV <= ev < MIN_EV)
            ):
                w_copy = dict(base_pick)
                w_copy["stake_pct"] = WATCHLIST_MAX_STAKE_PCT
                w_copy["example_stake"] = round(EXAMPLE_BUDGET * (WATCHLIST_MAX_STAKE_PCT / 100.0), 2)
                watchlist_candidates.append(w_copy)

    return ev_qualifying, watchlist_candidates


def select_best_single_pick(qualifying: list) -> dict:
    if not qualifying:
        return {}
    best_overall = max(qualifying, key=lambda x: x["ev"])
    onexbet_picks = [p for p in qualifying if p["bm_key"] == PRIMARY_BOOK]
    if onexbet_picks:
        best_1x = max(onexbet_picks, key=lambda x: x["ev"])
        if best_overall["ev"] - best_1x["ev"] <= 0.005:
            return best_1x
    return best_overall


def select_best_watchlist_pick(candidates: list, sent_alerts: dict) -> dict:
    """
    Picks the single best Daily Watchlist favorite across all scanned matches:
    1. Groups by match+market+selection so we pick the best bookmaker per pick
       (prioritizing 1xBet if within 1.5% EV of the absolute best price).
    2. Across all matches, prefers low-margin pricing (EV >= -2.5%) and the
       highest Pinnacle Power De-Vig win probability.
    """
    if not candidates:
        return {}

    grouped = {}
    for c in candidates:
        pt_tag = f"@{c['point']}" if c["point"] is not None else ""
        watch_key = f"WATCH|{c['event_id']}|{c['market']}{pt_tag}"
        single_key = f"SINGLE|{c['event_id']}|{c['market']}{pt_tag}"
        if watch_key in sent_alerts or single_key in sent_alerts:
            continue
        k = (c["event_id"], c["market"], c["point"], c["selection"])
        grouped.setdefault(k, []).append(c)

    best_per_selection = []
    for picks in grouped.values():
        best_book = max(picks, key=lambda x: x["ev"])
        onex = [p for p in picks if p["bm_key"] == PRIMARY_BOOK]
        if onex:
            best_1x = max(onex, key=lambda x: x["ev"])
            if best_book["ev"] - best_1x["ev"] <= 0.015:
                best_book = best_1x
        best_per_selection.append(best_book)

    if not best_per_selection:
        return {}

    # Prefer ultra-fair margin (>= -2.5%) first, then highest true probability, then best price
    best_per_selection.sort(
        key=lambda x: (x["ev"] >= -0.025, x["true_prob"], x["ev"]),
        reverse=True,
    )
    return best_per_selection[0]


# ==========================================================
# ALERT FORMATTERS
# ==========================================================
def publish_arbitrage(tournament: str, match: str, kickoff: str, market_key: str, arb: dict) -> bool:
    blocks = []
    for idx, leg in enumerate(arb["legs"], 1):
        blocks.append(
            f"📌 <b>BET {idx}: {html.escape(leg['action'])}</b>\n"
            f"👉 Bookmaker: {html.escape(leg['bookmaker'])} | Odds: <code>{leg['odd']}</code>\n"
            f"💵 Stake: <code>{format_money(leg['stake'])}</code>"
        )
    legs_text = "\n\n".join(blocks)
    market_label = "Over/Under Goals" if market_key == "totals" else "Match Winner"

    text = (
        f"🛡️ <b>ARBITRAGE ALERT (+{arb['profit_pct']*100:.2f}% LOCKED)</b>\n\n"
        f"🏆 <b>Tournament:</b> {html.escape(tournament)}\n"
        f"🏟️ <b>Match:</b> {html.escape(match)}\n"
        f"📂 <b>Market:</b> {market_label}\n"
        f"🕒 <b>Kickoff:</b> {html.escape(kickoff)}\n\n"
        f"{legs_text}\n\n"
        f"💰 <b>Projected Return (for {format_money(EXAMPLE_BUDGET)} split):</b>\n"
        f"➡️ Est. Profit: <b>+{format_money(arb['guaranteed_profit'])}</b> regardless of the result.\n\n"
        f"<i>⚠️ Always verify all legs are still live at these odds before placing Bet 1.</i>"
    )
    if send_telegram_message(text):
        details = " | ".join(f"{l['action']}@{l['odd']}({l['bookmaker']})" for l in arb["legs"])
        log_to_csv("ARBITRAGE", tournament, match, kickoff, market_label, details,
                   arb["profit_pct"], f"{format_money(EXAMPLE_BUDGET)} split")
        return True
    return False


def publish_conservative_single(pick: dict) -> bool:
    market_label = "Over/Under Goals" if pick["market"] == "totals" else "Match Winner"
    text = (
        f"🟢 <b>CONSERVATIVE SINGLE (+EV)</b>\n\n"
        f"🏆 <b>Tournament:</b> {html.escape(pick['tournament'])}\n"
        f"🏟️ <b>Match:</b> {html.escape(pick['match'])}\n"
        f"📂 <b>Market:</b> {market_label}\n"
        f"🕒 <b>Kickoff:</b> {html.escape(pick['kickoff'])}\n\n"
        f"🎯 <b>PICK: {html.escape(pick['action'])}</b>\n"
        f"🏦 <b>Bookmaker:</b> {html.escape(pick['bookmaker'])}\n"
        f"📈 <b>Odds:</b> <code>{pick['odd']}</code>\n\n"
        f"📊 <b>True Win Chance (Power De-Vig):</b> {pick['true_prob']*100:.1f}%\n"
        f"💵 <b>Suggested Stake:</b> <code>{pick['stake_pct']}%</code> of bankroll "
        f"<i>(e.g. {format_money(pick['example_stake'])} per {format_money(EXAMPLE_BUDGET)})</i>\n\n"
        f"ℹ️ <i>Edge: Offered odds ({pick['odd']}) beat Pinnacle fair value ({pick['fair_odd']}) "
        f"with +{pick['ev']*100:.2f}% EV.</i>\n"
        f"<i>⚠️ Even heavy favorites can lose. Never wager money you cannot afford to lose.</i>"
    )
    if send_telegram_message(text):
        details = f"{pick['action']}@{pick['odd']}({pick['bookmaker']})"
        log_to_csv("CONSERVATIVE_SINGLE", pick["tournament"], pick["match"], pick["kickoff"],
                   market_label, details, pick["ev"], f"{pick['stake_pct']}%")
        return True
    return False


def publish_bonus_combo(leg1: dict, leg2: dict) -> bool:
    comb_odd = round(leg1["odd"] * leg2["odd"], 2)
    comb_prob = leg1["true_prob"] * leg2["true_prob"]
    comb_ev = (comb_prob * comb_odd) - 1.0
    stake_pct = fractional_kelly_pct(comb_prob, comb_odd, COMBO_KELLY_FRACTION, COMBO_MAX_STAKE_PCT)
    example_stake = round(EXAMPLE_BUDGET * (stake_pct / 100.0), 2)

    text = (
        f"✨ <b>BONUS 2-LEG COMBO (TINY STAKE — 0.5% MAX)</b>\n\n"
        f"🏦 <b>Bookmaker:</b> {html.escape(leg1['bookmaker'])}\n\n"
        f"1️⃣ <b>{html.escape(leg1['tournament'])}</b> — {html.escape(leg1['match'])}\n"
        f"👉 <b>{html.escape(leg1['action'])}</b> @ <code>{leg1['odd']}</code> ({html.escape(leg1['kickoff'])})\n\n"
        f"2️⃣ <b>{html.escape(leg2['tournament'])}</b> — {html.escape(leg2['match'])}\n"
        f"👉 <b>{html.escape(leg2['action'])}</b> @ <code>{leg2['odd']}</code> ({html.escape(leg2['kickoff'])})\n\n"
        f"📈 <b>Combined Odds:</b> <code>{comb_odd}</code>\n"
        f"📊 <b>Est. Combined Hit Rate:</b> {comb_prob*100:.1f}%\n"
        f"✅ <b>Combined Edge (EV):</b> +{comb_ev*100:.2f}%\n"
        f"💵 <b>Max Stake:</b> <code>{stake_pct}%</code> of bankroll "
        f"<i>(e.g. {format_money(example_stake)} per {format_money(EXAMPLE_BUDGET)})</i>\n\n"
        f"<i>⚠️ Optional higher-variance bonus play. Singles remain our core strategy.</i>"
    )
    if send_telegram_message(text):
        combo_match = f"{leg1['match']} + {leg2['match']}"
        details = f"{leg1['action']}@{leg1['odd']} + {leg2['action']}@{leg2['odd']} ({leg1['bookmaker']})"
        log_to_csv("BONUS_2LEG_COMBO", f"{leg1['tournament']} / {leg2['tournament']}",
                   combo_match, leg1["kickoff"], "2-Leg Combo", details, comb_ev, f"{stake_pct}%")
        return True
    return False


def publish_daily_watchlist(pick: dict) -> bool:
    market_label = "Over/Under Goals" if pick["market"] == "totals" else "Match Winner"
    margin_str = f"{pick['ev']*100:+.2f}%"
    text = (
        f"🔵 <b>DAILY WATCHLIST — STRONGEST FAVORITE</b>\n\n"
        f"🏆 <b>Tournament:</b> {html.escape(pick['tournament'])}\n"
        f"🏟️ <b>Match:</b> {html.escape(pick['match'])}\n"
        f"📂 <b>Market:</b> {market_label}\n"
        f"🕒 <b>Kickoff:</b> {html.escape(pick['kickoff'])}\n\n"
        f"🎯 <b>PICK: {html.escape(pick['action'])}</b>\n"
        f"🏦 <b>Bookmaker:</b> {html.escape(pick['bookmaker'])}\n"
        f"📈 <b>Odds:</b> <code>{pick['odd']}</code> <i>(Pinnacle Fair Odds: <code>{pick['fair_odd']}</code>)</i>\n\n"
        f"📊 <b>True Win Chance (Power De-Vig):</b> {pick['true_prob']*100:.1f}%\n"
        f"💵 <b>Max Stake:</b> <code>{pick['stake_pct']}%</code> of bankroll "
        f"<i>(e.g. {format_money(pick['example_stake'])} per {format_money(EXAMPLE_BUDGET)})</i>\n\n"
        f"ℹ️ <i>Fair-Price Watchlist (Not +EV — margin vs. fair value: {margin_str}). "
        f"No arbitrage or +EV pricing mistake was detected in this scan, so we highlight "
        f"the strongest low-margin favorite.</i>\n"
        f"<i>⚠️ Even heavy favorites can lose. Never wager money you cannot afford to lose.</i>"
    )
    if send_telegram_message(text):
        details = f"{pick['action']}@{pick['odd']}({pick['bookmaker']})"
        log_to_csv("DAILY_WATCHLIST", pick["tournament"], pick["match"], pick["kickoff"],
                   market_label, details, pick["ev"], f"{pick['stake_pct']}%")
        return True
    return False


# ==========================================================
# MAIN SINGLE-RUN EXECUTION (24/7 GITHUB ACTIONS READY)
# ==========================================================
def build_scan_queue(active_sports: dict, state: dict) -> list:
    tasks = []
    last_scanned = state.get("last_scanned", {})

    for sport_key, title in active_sports.items():
        if not has_upcoming_events(sport_key):
            continue

        if sport_key == "basketball_nba" or sport_key.startswith("tennis_"):
            prio = 0
        elif sport_key in TOTALS_PRIORITY_FOOTBALL:
            prio = 1
        else:
            prio = 2

        markets = ["h2h"]
        if sport_key in TOTALS_PRIORITY_FOOTBALL:
            markets.append("totals")

        for mkt in markets:
            task_id = f"{sport_key}|{mkt}"
            last_ts = last_scanned.get(task_id, "1970-01-01T00:00:00+00:00")
            tasks.append((last_ts, prio, sport_key, title, mkt))

    tasks.sort(key=lambda x: (x[0], x[1]))
    return tasks


def main() -> None:
    if not ODDS_API_KEY or not TELEGRAM_BOT_TOKEN:
        print("[FATAL] ODDS_API_KEY and TELEGRAM_BOT_TOKEN must be set as environment variables.")
        sys.exit(1)

    today = today_utc_str()
    print(f"=== ValueScan Pro Cloud Run Started ({utc_now().strftime('%Y-%m-%d %H:%M UTC')}) ===")
    state = load_state()

    # 1. Daily Discipline & Risk Briefing (once per day at/after 08:00 UTC)
    maybe_send_daily_briefing(state)

    # 2. Enforce daily credit cap
    credits_used_today = state["daily_credits"]["used"]
    if DAILY_CREDIT_LIMIT - credits_used_today <= 0:
        print(f"[QUOTA] Daily limit reached ({credits_used_today}/{DAILY_CREDIT_LIMIT}). Skipping odds scan.")
        save_state(state)
        return

    # 3. Free 0-credit discovery of active whitelisted sports
    active_sports = discover_active_sports()
    if not active_sports:
        print("[INFO] No active whitelisted sports discovered.")
        save_state(state)
        return

    queue = build_scan_queue(active_sports, state)
    print(f"[DISCOVERY] {len(active_sports)} active sports | {len(queue)} league/market task(s) with games in next {MAX_HOURS_AHEAD}h.")

    credits_this_run = 0
    alerts_sent = 0
    combo_pool_by_book = {}
    watchlist_pool = []
    diagnostics = {
        "events_checked": 0,
        "consensus_markets": 0,
        "best_ev_seen": None,
        "best_arb_inv_sum": None,
    }

    for _, _, sport_key, tournament_name, market_key in queue:
        if credits_this_run >= MAX_CREDITS_PER_RUN or state["daily_credits"]["used"] >= DAILY_CREDIT_LIMIT:
            break

        events, monthly_remaining = fetch_odds(sport_key, market_key)
        credits_this_run += 1
        state["daily_credits"]["used"] += 1
        state["last_scanned"][f"{sport_key}|{market_key}"] = utc_now().isoformat()

        if monthly_remaining is not None and monthly_remaining <= MIN_MONTHLY_RESERVE:
            print(f"[QUOTA GUARD] Monthly reserve reached ({monthly_remaining} left). Stopping early.")
            break

        for event in events:
            kickoff_str = parse_kickoff(event.get("commence_time", ""))
            if not kickoff_str:
                continue

            diagnostics["events_checked"] += 1
            match_name = f"{event['home_team']} vs {event['away_team']}"
            groups = extract_market_groups(event, market_key)

            for group in groups:
                diagnostics["consensus_markets"] += 1
                pt_tag = f"@{group['point']}" if group["point"] is not None else ""

                # --- PRIORITY 1: ARBITRAGE ---
                if ENABLE_ARBITRAGE:
                    arb = detect_arbitrage(event, market_key, group, diagnostics)
                    arb_key = f"ARB|{event['id']}|{market_key}{pt_tag}"
                    if arb and arb_key not in state["sent_alerts"]:
                        if publish_arbitrage(tournament_name, match_name, kickoff_str, market_key, arb):
                            state["sent_alerts"][arb_key] = utc_now().isoformat()
                            state["last_tip_date"] = today
                            alerts_sent += 1
                            time.sleep(1.5)

                # --- PRIORITY 2 (+ WATCHLIST CANDIDATES) ---
                ev_qualifying, watch_cands = evaluate_market_picks(
                    event, tournament_name, kickoff_str, market_key, group, diagnostics
                )
                watchlist_pool.extend(watch_cands)

                if ENABLE_CONSERVATIVE_SINGLES and ev_qualifying:
                    for q in ev_qualifying:
                        combo_pool_by_book.setdefault(q["bm_key"], []).append(q)

                    best_single = select_best_single_pick(ev_qualifying)
                    single_key = f"SINGLE|{event['id']}|{market_key}{pt_tag}"
                    if best_single and single_key not in state["sent_alerts"]:
                        if publish_conservative_single(best_single):
                            state["sent_alerts"][single_key] = utc_now().isoformat()
                            state["last_tip_date"] = today
                            alerts_sent += 1
                            time.sleep(1.5)

    # --- PRIORITY 3: SAME-BOOKMAKER 2-LEG BONUS COMBO (0.5% MAX STAKE) ---
    if ENABLE_BONUS_COMBO and combo_pool_by_book:
        combos_sent = 0
        ordered_books = [PRIMARY_BOOK] + [b for b in combo_pool_by_book if b != PRIMARY_BOOK]
        for bm_key in ordered_books:
            if combos_sent >= MAX_COMBOS_PER_RUN:
                break
            legs = combo_pool_by_book.get(bm_key, [])
            best_by_match = {}
            for leg in legs:
                eid = leg["event_id"]
                if eid not in best_by_match or leg["ev"] > best_by_match[eid]["ev"]:
                    best_by_match[eid] = leg

            candidates = sorted(best_by_match.values(), key=lambda x: x["ev"], reverse=True)
            if len(candidates) < 2:
                continue

            leg1, leg2 = candidates[0], candidates[1]
            comb_prob = leg1["true_prob"] * leg2["true_prob"]
            pair_ids = "|".join(sorted([leg1["event_id"], leg2["event_id"]]))
            combo_key = f"COMBO|{pair_ids}|{bm_key}"

            if comb_prob >= COMBO_MIN_PROB and combo_key not in state["sent_alerts"]:
                if publish_bonus_combo(leg1, leg2):
                    state["sent_alerts"][combo_key] = utc_now().isoformat()
                    state["last_tip_date"] = today
                    alerts_sent += 1
                    combos_sent += 1
                    time.sleep(1.5)

    # --- PRIORITY 4: DAILY STRONGEST FAVORITE WATCHLIST (ONLY IF 0 TIPS SENT TODAY) ---
    if (
        ENABLE_DAILY_WATCHLIST
        and alerts_sent == 0
        and state.get("last_tip_date") != today
        and state.get("last_watchlist_date") != today
        and watchlist_pool
    ):
        watch_pick = select_best_watchlist_pick(watchlist_pool, state["sent_alerts"])
        if watch_pick:
            pt_tag = f"@{watch_pick['point']}" if watch_pick["point"] is not None else ""
            watch_key = f"WATCH|{watch_pick['event_id']}|{watch_pick['market']}{pt_tag}"
            if publish_daily_watchlist(watch_pick):
                state["sent_alerts"][watch_key] = utc_now().isoformat()
                state["last_watchlist_date"] = today
                alerts_sent += 1
                time.sleep(1.5)

    # --- DIAGNOSTIC SUMMARY ---
    best_ev = diagnostics["best_ev_seen"]
    ev_msg = (
        f"{best_ev['match']} | {best_ev['action']} @ {best_ev['odd']} "
        f"({best_ev['bookmaker']}, prob={best_ev['true_prob']*100:.1f}%, EV={best_ev['ev']*100:+.2f}%)"
        if best_ev else "None"
    )
    arb_msg = f"{diagnostics['best_arb_inv_sum']:.4f}" if diagnostics["best_arb_inv_sum"] else "None"
    print(
        f"[DIAGNOSTICS] Upcoming matches checked: {diagnostics['events_checked']} | "
        f"Consensus markets: {diagnostics['consensus_markets']} | "
        f"Watchlist candidates: {len(watchlist_pool)}"
    )
    print(f"[DIAGNOSTICS] Closest Arb sum (<1.0000 = Arb): {arb_msg} | Best favorite EV seen: {ev_msg}")

    save_state(state)
    print(
        f"=== Run Complete | Credits this run: {credits_this_run} | "
        f"Today: {state['daily_credits']['used']}/{DAILY_CREDIT_LIMIT} | "
        f"Alerts sent: {alerts_sent} ==="
    )


if __name__ == "__main__":
    main()
