import csv
import difflib
import html
import json
import math
import os
import re
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
import requests

# ==========================================================
# VALUESCAN PRO — 3-IN-1 QUANTITATIVE ENGINE
# 1. Sharp Money (Steam) + Real-Time NBA Injury Radar
# 2. Polymarket vs Bookmakers (Strict Full-Game Moneyline)
# 3. Statistical Model (Football Poisson & NBA Net Rating) + CLV Grading
# 4. Daily 08:00 UTC Briefing + Daily 20:00 UTC Positive Motivation
# ==========================================================

ODDS_API_KEY = os.getenv("ODDS_API_KEY", "").strip()
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "@ValueScan_Pro").strip()

# --- DISPLAY & BANKROLL ---
CURRENCY_SYMBOL = "$"
EXAMPLE_BUDGET = 100.0
BASE_UNIT_PCT = 1.0            # 1 unit = 1% of bankroll

# --- FEATURE SWITCHES ---
ENABLE_ARBITRAGE = True
ENABLE_SHARP_STEAM = True
ENABLE_CONSERVATIVE_EV = True
ENABLE_POLYMARKET_SCAN = True
ENABLE_STAT_MODEL = True
ENABLE_INJURY_RADAR = True
ENABLE_AUTO_GRADING = True
ENABLE_DAILY_BRIEFING = True       # 08:00 UTC (once per day)
ENABLE_EVENING_MOTIVATION = True   # 20:00 UTC (once per day)

# --- THRESHOLDS: ARBITRAGE & +EV ---
MIN_ARB_PROFIT = 0.005         # +0.5% minimum locked profit
MAX_ARB_PROFIT = 0.12          # +12.0% cap (filters pricing errors)

MIN_TRUE_PROB_2WAY = 0.44      # NBA / Tennis / Over-Under
MIN_TRUE_PROB_3WAY = 0.40      # Football 1X2 (draw absorbs ~25-30%)
MIN_ODD = 1.30                 # Minimum decimal odds
MAX_ODD = 2.55                 # Maximum decimal odds
MIN_EV = 0.004                 # +0.4% minimum edge vs sharp/consensus
MAX_EV = 0.12                  # +12.0% outlier cap
KELLY_FRACTION = 0.125         # 1/8 Kelly
MAX_STAKE_PCT = 1.5            # Hard cap: 1.5% max per pick

# --- THRESHOLDS: SHARP STEAM (LINE MOVEMENT) ---
SHARP_STEAM_MIN_PROB_JUMP = 0.030  # +3.0% implied prob jump on sharp book between scans
SHARP_STEAM_MIN_LAG_EV = -0.005    # Soft book must still offer near/above new fair value

# --- THRESHOLDS: POLYMARKET CROSS-MARKET ---
POLY_MIN_LIQUIDITY = 5000.0        # Ignore illiquid markets (< $5,000 liquidity)
POLY_MIN_EDGE = 0.025              # +2.5% minimum edge vs sharp fair value
POLY_MAX_EDGE = 0.15               # Cap to avoid mismatched/stale markets
POLY_MAX_PROB_DIVERGENCE = 0.12    # Sanity guard: reject >12% gap vs sharp prob (catches sub-markets)

# --- THRESHOLDS: STATISTICAL MODEL (BOTTOM-UP) ---
MODEL_MIN_EDGE = 0.030         # Model prob must beat bookmaker implied prob by >= +3.0%
MODEL_MIN_PROB_2WAY = 0.50     # NBA / Over-Under
MODEL_MIN_PROB_3WAY = 0.42     # Football 1X2
MODEL_MIN_ODD = 1.45
MODEL_MAX_ODD = 2.45
MODEL_MAX_SHARP_GAP = 0.12     # Sanity guard: don't diverge >12% from sharp market

# --- MARKET CONSENSUS GUARDRAILS ---
MIN_BOOKMAKERS_CONSENSUS = 3
MAX_OUTLIER_RATIO = 1.15

# --- BOOKMAKERS (MAX 10 TO KEEP COST AT 1 CREDIT/CALL) ---
SHARP_BOOK = "pinnacle"
APPROVED_BOOKMAKERS = [
    "pinnacle",
    "onexbet",
    "marathonbet",
    "coolbet",
    "unibet_eu",
    "betonlineag",
    "everygame",
    "sport888",
    "williamhill",
    "betsson",
]
BOOKMAKERS_PARAM = ",".join(APPROVED_BOOKMAKERS)

# --- SPORTS WHITELIST + ESPN LEAGUE MAPPING ---
SPORT_CONFIG = {
    "soccer_uefa_champs_league": {
        "title": "UEFA Champions League",
        "espn_sport": "soccer",
        "espn_league": "uefa.champions",
        "markets": ["h2h", "totals"],
        "prio": 0,
    },
    "soccer_epl": {
        "title": "English Premier League",
        "espn_sport": "soccer",
        "espn_league": "eng.1",
        "markets": ["h2h", "totals"],
        "prio": 0,
    },
    "soccer_spain_la_liga": {
        "title": "Spanish La Liga",
        "espn_sport": "soccer",
        "espn_league": "esp.1",
        "markets": ["h2h", "totals"],
        "prio": 0,
    },
    "soccer_italy_serie_a": {
        "title": "Italian Serie A",
        "espn_sport": "soccer",
        "espn_league": "ita.1",
        "markets": ["h2h", "totals"],
        "prio": 0,
    },
    "soccer_germany_bundesliga": {
        "title": "German Bundesliga",
        "espn_sport": "soccer",
        "espn_league": "ger.1",
        "markets": ["h2h", "totals"],
        "prio": 0,
    },
    "soccer_france_ligue_one": {
        "title": "French Ligue 1",
        "espn_sport": "soccer",
        "espn_league": "fra.1",
        "markets": ["h2h", "totals"],
        "prio": 0,
    },
    "basketball_nba": {
        "title": "NBA Basketball",
        "espn_sport": "basketball",
        "espn_league": "nba",
        "markets": ["h2h", "totals"],
        "prio": 0,
    },
    "soccer_uefa_europa_league": {
        "title": "UEFA Europa League",
        "espn_sport": "soccer",
        "espn_league": "uefa.europa",
        "markets": ["h2h", "totals"],
        "prio": 1,
    },
    "soccer_netherlands_eredivisie": {
        "title": "Dutch Eredivisie",
        "espn_sport": "soccer",
        "espn_league": "ned.1",
        "markets": ["h2h"],
        "prio": 1,
    },
    "soccer_portugal_primeira_liga": {
        "title": "Portuguese Primeira Liga",
        "espn_sport": "soccer",
        "espn_league": "por.1",
        "markets": ["h2h"],
        "prio": 1,
    },
    "soccer_turkey_super_league": {
        "title": "Turkish Süper Lig",
        "espn_sport": "soccer",
        "espn_league": "tur.1",
        "markets": ["h2h"],
        "prio": 2,
    },
}

# --- QUOTA PACING & SCHEDULE HOURS ---
DAILY_CREDIT_LIMIT = 15
MAX_CREDITS_PER_RUN = 5            # Guarantees Football + NBA on every paid scan
ODDS_SCAN_COOLDOWN_MINUTES = 420   # 7h cooldown on scheduled runs (bypassed on manual run)
MIN_MONTHLY_RESERVE = 10
MAX_HOURS_AHEAD_FOOTBALL = 72      # Catches midweek & weekend football fixtures
MAX_HOURS_AHEAD_OTHER = 36         # NBA & Tennis
DAILY_BRIEFING_HOUR_UTC = 8        # 08:00 UTC morning discipline briefing
EVENING_MOTIVATION_HOUR_UTC = 20   # 20:00 UTC evening positive motivation

STATE_FILE = "state.json"
CSV_FILE = "bet_history.csv"

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}

# --- 30 ROTATING DAILY DISCIPLINE BRIEFINGS (08:00 UTC) ---
DAILY_BRIEFINGS = [
    ("Beat the closing line, not just one game.",
     "Closing Line Value (CLV) measures whether you took better odds than the sharp market at kickoff. Consistent positive CLV is the strongest proof of a real long-term edge.",
     "Keep stakes strictly capped at 1%–1.5% of bankroll per alert."),
    ("Information speed creates real pricing gaps.",
     "When a key starter is ruled OUT late or sharp syndicates move Pinnacle lines, slower markets take minutes to react. Act calmly and always verify live odds first.",
     "Skip any alert if the live odds have already dropped below fair value."),
    ("Two-way markets reduce house drag.",
     "Basketball, Tennis, and Football Over/Under markets remove the draw, producing tighter margins and cleaner mathematical pricing than 1X2.",
     "Double-check the exact market (Match Winner vs. Over/Under) before confirming."),
    ("Variance is normal; discipline is mandatory.",
     "Even a mathematically strong 58% edge loses more than 4 times out of 10. Short losing streaks are inevitable—flat fractional sizing protects your capital.",
     "Never chase losses or increase stake sizes emotionally."),
    ("Cross-market inefficiencies reward patience.",
     "Prediction markets like Polymarket are priced by crowd liquidity rather than bookmaker algorithms, occasionally creating clean pricing divergences against global sharp lines.",
     "Verify order-book liquidity, exact full-game rules, and spreads before executing."),
    ("Track every pick transparently.",
     "Unverified win claims mean nothing. Every alert here is logged automatically and graded against official final scores to measure true unit ROI.",
     "Only wager disposable funds you can comfortably afford to lose."),
    ("No bet is better than a forced bet.",
     "Quiet windows mean the market is priced efficiently. Protecting capital on dead days is just as important as striking when clear gaps appear.",
     "Scale every $100 example proportionally to your real bankroll."),
    ("Small edges compound; ego destroys bankrolls.",
     "A disciplined mathematical edge repeated over months outperforms lucky lottery parlays every single year. Focus on steady process rather than chasing overnight jackpots.",
     "Stick strictly to 1%–1.5% max on any single match."),
    ("Play the price, never your favorite team.",
     "Even the heaviest favorite in football or basketball can slip on a tough night. We only act when the offered price pays more than the true mathematical risk.",
     "Keep your betting bankroll strictly separate from essential living expenses."),
    ("Verify live odds before clicking confirm.",
     "Market prices move fast. Always compare the live odds on your app against our target odds before placing any stake.",
     "Skip any prediction if the live price has dropped below fair value."),
    ("Protect your downside first.",
     "Professionals think in terms of risk before reward. Keeping drawdowns small ensures you always have capital ready when clear pricing gaps appear.",
     "Never exceed your daily risk cap regardless of how strong a pick looks."),
    ("Singles build wealth; long parlays build sportsbooks.",
     "Every extra leg in a traditional parlay multiplies the built-in house margin against you. That is why disciplined singles remain the backbone of ValueScan Pro.",
     "Avoid combining unrelated alerts into high-variance accumulators."),
    ("Respect the sharp global market.",
     "Rather than guessing from headlines or gut feelings, our engine anchors probabilities to sharp global market consensus and verified statistical models.",
     "Always double-check kickoff time and match lineup news before placing."),
    ("Patience pays more than activity.",
     "You do not get paid for how many bets you place in a week—you get paid for the quality of the prices you take.",
     "Close your app calmly when no clear value exists."),
    ("Arbitrage requires calm execution.",
     "A locked arbitrage margin is precise by design—one rushed typo or wrong market selection can turn a safe edge into unnecessary risk.",
     "Confirm both sides cover the exact same full-game rules before placing Leg 1."),
    ("Never bet money needed tomorrow.",
     "Emotional pressure ruins decision-making. The moment you need a bet to win to pay a bill, discipline vanishes.",
     "Set a fixed monthly ceiling and respect it without exception."),
    ("Focus on long-term expected value.",
     "A smart bet can still lose, and a terrible bet can get lucky and win. Judge your decisions by the math before kickoff, not just one final whistle.",
     "Evaluate performance over 100+ verified picks rather than one evening."),
    ("Watch out for obvious pricing glitches.",
     "If a sportsbook displays an absurdly huge odds gap, it may be a technical glitch that gets voided after kickoff.",
     "Our engine filters extreme outliers automatically, but always apply common sense."),
    ("Bankroll management is your seatbelt.",
     "Even the best analytical edge in the world leads to ruin if stakes are oversized. Fractional Kelly sizing exists to prevent catastrophic drawdowns.",
     "Never double your stake to recover from a losing day."),
    ("Shop for the best available price.",
     "Getting 2.05 instead of 1.95 on the exact same match makes a massive difference over a full season. Always take the best price available to you.",
     "Never accept downgraded odds that erase the mathematical edge."),
    ("Ignore social media hype.",
     "Loud 'guaranteed 100% lock' claims online are marketing traps. In real quantitative analytics, transparency and probability replace hype.",
     "No sports outcome is ever 100% guaranteed—size every position with humility."),
    ("Don't confuse a heavy favorite with a sure thing.",
     "A 1.35 favorite still loses roughly one out of every four matches. Backing heavy favorites at bad prices slowly drains accounts.",
     "Focus on probability versus price, not team reputation."),
    ("Stay calm during winning streaks too.",
     "Overconfidence after five straight wins causes more blown bankrolls than losing streaks. Increasing stakes too fast hands back weeks of careful work.",
     "Keep your unit size steady whether you are up or down."),
    ("Time your entries carefully.",
     "Pre-match pricing sharpens closer to kickoff as lineups and sharp volume enter the market. Watch our injury and steam alerts closely before tip-off.",
     "Never rush into thin, unverified lines."),
    ("Understand your real net payout.",
     "Hidden fees, spreads, or commissions silently eat away small edges. Always check your net return after platform fees before confirming.",
     "Factor in order-book depth on prediction markets before sizing up."),
    ("Consistency beats intensity.",
     "Checking alerts calmly with strict rules beats staring at live scores for twelve hours chasing action.",
     "Avoid emotional live in-play tilt betting when a pre-match pick falls behind."),
    ("Know when to pass.",
     "If a line moves against you while you are opening your app, simply pass and wait for the next opportunity.",
     "There is always another match tomorrow—never chase a dead price."),
    ("Read the exact market carefully.",
     "Full-game moneyline, 1X2 regulation time, and Over/Under totals have completely different settlement rules.",
     "Verify the exact market label before placing any wager."),
    ("Small steady gains add up.",
     "Growing a bankroll slowly without wild swings is quiet and methodical—that is exactly what disciplined quantitative strategy looks like.",
     "Protect your starting capital above everything else."),
    ("Long-term survival is the #1 rule.",
     "You cannot benefit from mathematical edges next month if you bust your bankroll today. Defense always comes before offense.",
     "Stick strictly to capped stakes, verified odds, and disposable capital only."),
]

# --- 30 ROTATING EVENING POSITIVE MOTIVATION MESSAGES (20:00 UTC) ---
EVENING_MOTIVATIONS = [
    ("You are building something bigger than today.",
     "Progress rarely looks loud in the moment. Every disciplined choice, every calm decision, and every lesson you absorbed today quietly compounds into the future you are creating. Be proud of showing up with focus—rest well tonight and come back even sharper tomorrow."),
    ("Protect your peace, fuel your ambition.",
     "No matter how heavy or busy today felt, you made it through 100% of your toughest moments. Take a deep breath tonight, let go of what you cannot control, and carry only gratitude and quiet confidence into tomorrow."),
    ("Consistency turns ordinary days into extraordinary results.",
     "Champions are not built on one lucky night—they are built on calm habits repeated when nobody is watching. Stay patient, stay positive, and trust the work you are putting in every single day."),
    ("Your mindset is your greatest unfair advantage.",
     "Anyone can feel confident when everything goes smoothly. True strength shows when you stay grounded, optimistic, and clear-headed through ups and downs. Keep your energy high—good seasons always reward steady minds."),
    ("Celebrate the small wins tonight.",
     "Even a 1% improvement in your habits, your patience, or your focus is a real victory. Give yourself credit for growing instead of rushing, and let tonight recharge your batteries completely."),
    ("A calm mind sees opportunities a stressed mind misses.",
     "Step back from the noise this evening. Clear thinking, good rest, and positive energy will always take you farther than panic or hurry. You are right on time for your own journey."),
    ("Setbacks are data, never defeat.",
     "Every single person you admire has faced red days, slow weeks, and moments of doubt. What separated them was refusing to lose their spirit. Smile tonight—your best chapters are still ahead of you."),
    ("Energy flows where your focus goes.",
     "Choose to feed your confidence, your curiosity, and your gratitude tonight. Surround your mind with positive thoughts, let go of today's friction, and wake up tomorrow ready to move with purpose."),
    ("Discipline is a form of self-respect.",
     "Every time you stick to your plan and honor your own standards, you prove to yourself that you can be trusted with bigger success. Hold your head high tonight—you are becoming stronger every day."),
    ("Slow growth is strong growth.",
     "Trees with the deepest roots never grow overnight. Do not compare your chapter one to someone else's chapter twenty. Keep watering your goals with patience, optimism, and steady effort."),
    ("Tonight is for recharging, not worrying.",
     "You do not have to solve the entire year before midnight. Do what you can with heart today, leave the rest for tomorrow's fresh energy, and give yourself permission to enjoy a peaceful evening."),
    ("Stay hungry, stay humble, stay hopeful.",
     "Great things happen when preparation meets a positive attitude. Keep learning, keep refining your craft, and never underestimate how quickly your life can elevate when you stay consistent."),
    ("Your future self is already thanking you.",
     "Every wise boundary you kept today, every impulsive mistake you avoided, and every skill you sharpened is a gift to your future self. Keep stacking clean days—the momentum is building."),
    ("Great energy attracts great outcomes.",
     "Walk into every evening knowing you have the resilience to handle challenges and the vision to build something meaningful. Keep your heart light and your standards high."),
    ("Tough days build unshakable confidence.",
     "Smooth seas never made a skilled captain. If today tested your patience, smile anyway—you just gained experience and emotional armor that will pay dividends for years to come."),
    ("Focus on what is in your hands.",
     "You cannot control every bounce of the ball or every twist of the day, but you always control your effort, your attitude, and your composure. Master those three and nothing can stop your growth."),
    ("Keep believing in the quiet work.",
     "Just because results are still ripening underground does not mean nothing is happening. Stay faithful to your process, stay positive, and give your hard work the time it deserves to bloom."),
    ("Peace of mind is real wealth.",
     "Success means so much more when you enjoy the journey without burning yourself out. Take a moment tonight to appreciate how far you have come, who supports you, and everything going right in your life."),
    ("One focused step beats ten frantic leaps.",
     "You do not need perfection tonight—just direction and good spirit. Keep moving forward with calm determination, and watch how effortlessly steady steps turn into real milestones."),
    ("Rise above the noise.",
     "The world is full of distractions, doubt, and short-term hype. By choosing clarity, patience, and positive energy every single evening, you already stand ahead of the crowd."),
    ("Believe in your ability to figure things out.",
     "Think of every problem you once worried about that you eventually overcame. You have always found a way forward, and you will keep finding even better ways ahead. Trust yourself tonight."),
    ("Good habits are quiet superpowers.",
     "You do not need bursts of motivation when you carry steady pride in how you show up. Rest well, stay optimistic, and let tomorrow be another brick in the solid foundation you are laying."),
    ("Gratitude multiplies positive energy.",
     "Before the night ends, name three things you are grateful for today—big or small. A grateful mind stays resilient, creative, and naturally drawn toward better decisions."),
    ("Never underestimate a fresh tomorrow.",
     "Every sunrise brings a clean slate, new opportunities, and another chance to execute at your best. Close today with grace and step into tomorrow with genuine excitement."),
    ("Strength looks like staying kind to yourself.",
     "Push yourself to grow, yes—but never tear yourself down for being human. Speak to yourself with encouragement tonight; confidence grows fastest in a supportive environment."),
    ("Clarity creates courage.",
     "When you know your goals and respect your limits, fear fades away. Keep your vision crystal clear, keep your heart optimistic, and keep walking boldly toward the life you want."),
    ("Momentum starts with a single positive choice.",
     "Even if today felt ordinary, choosing a calm mindset, a good night's sleep, and an optimistic outlook right now shifts your entire week upward. You have everything it takes."),
    ("Patience and positivity are an unbeatable pair.",
     "Anyone can rush; very few can stay both ambitious and peaceful at the same time. Master that balance and watch doors open that force could never unlock."),
    ("You are closer than you think.",
     "Breakthroughs often arrive right after the quietest stretch of effort. Keep your chin up, keep your standards clean, and never give up on the progress you have already earned."),
    ("Finish the day with pride and positive fire.",
     "Another day of learning, growing, and moving forward is in the books. Let tonight fill you with calm strength, fresh inspiration, and total confidence for everything coming next."),
]


# ==========================================================
# TIME, STATE & CSV PERSISTENCE
# ==========================================================
def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def today_utc_str() -> str:
    return utc_now().strftime("%Y-%m-%d")


def load_state() -> dict:
    default = {
        "sent_alerts": {},
        "last_scanned": {},
        "last_odds_scan_ts": "",
        "last_briefing_date": "",
        "last_motivation_date": "",
        "daily_credits": {"date": today_utc_str(), "used": 0},
        "sharp_history": {},
        "cached_events": {},
        "open_picks": {},
        "known_injuries": {},
        "injuries_initialized": False,
        "stats": {"wins": 0, "losses": 0, "pushes": 0, "units": 0.0, "clv_sum": 0.0, "clv_count": 0},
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


def prune_state(state: dict) -> None:
    now = utc_now()
    cutoff_7d = now - timedelta(days=7)
    cutoff_3d = now - timedelta(days=3)

    for key_name, cutoff in [("sent_alerts", cutoff_7d), ("sharp_history", cutoff_3d)]:
        cleaned = {}
        for k, val in state.get(key_name, {}).items():
            ts = val if isinstance(val, str) else val.get("ts", "")
            try:
                dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                if dt >= cutoff:
                    cleaned[k] = val
            except (ValueError, TypeError):
                continue
        state[key_name] = cleaned

    cleaned_cache = {}
    cutoff_24h = now - timedelta(hours=24)
    for eid, ev in state.get("cached_events", {}).items():
        try:
            dt = datetime.fromisoformat(ev.get("cached_at", "").replace("Z", "+00:00"))
            if dt >= cutoff_24h:
                cleaned_cache[eid] = ev
        except (ValueError, TypeError):
            continue
    state["cached_events"] = cleaned_cache


def save_state(state: dict) -> None:
    prune_state(state)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, sort_keys=True)


def append_csv_row(pick_id: str, alert_type: str, tournament: str, match: str,
                   kickoff: str, market: str, pick: str, odd: float,
                   edge_pct: float, stake_units: float) -> None:
    file_exists = os.path.exists(CSV_FILE)
    with open(CSV_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow([
                "pick_id", "logged_utc", "type", "tournament", "match", "kickoff_utc",
                "market", "pick", "odd", "edge_pct", "stake_units", "clv_pct", "result", "pnl_units"
            ])
        writer.writerow([
            pick_id,
            utc_now().strftime("%Y-%m-%d %H:%M"),
            alert_type,
            tournament,
            match,
            kickoff,
            market,
            pick,
            round(odd, 3),
            round(edge_pct * 100, 2),
            round(stake_units, 2),
            "",
            "PENDING",
            0.0,
        ])


def update_csv_result(pick_id: str, result: str, pnl_units: float, clv_pct) -> None:
    if not os.path.exists(CSV_FILE):
        return
    try:
        with open(CSV_FILE, "r", newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f))
        if not rows or "pick_id" not in rows[0]:
            return
        header = rows[0]
        id_idx = header.index("pick_id")
        res_idx = header.index("result")
        pnl_idx = header.index("pnl_units")
        clv_idx = header.index("clv_pct")

        updated = False
        for row in rows[1:]:
            if len(row) > id_idx and row[id_idx] == pick_id:
                row[res_idx] = result
                row[pnl_idx] = str(round(pnl_units, 2))
                if clv_pct is not None:
                    row[clv_idx] = str(round(clv_pct * 100, 2))
                updated = True
        if updated:
            with open(CSV_FILE, "w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerows(rows)
    except OSError as exc:
        print(f"[CSV UPDATE ERROR] {exc}")


# ==========================================================
# STRING NORMALIZATION & SMART TEAM ALIAS MATCHING
# ==========================================================
NOISE_TOKENS = {
    "fc", "cf", "sc", "ac", "afc", "bk", "fk", "sk", "sv", "vfl", "vfb",
    "as", "us", "ss", "rc", "ud", "cd", "sd", "ca", "ec", "se", "cr", "the", "de",
}

GENERIC_LAST_TOKENS = {
    "united", "city", "real", "athletic", "sporting", "madrid", "milan", "inter",
    "paris", "saint", "germain", "ham", "palace", "forest", "villa", "albion",
    "wanderers", "rovers", "hotspur", "county", "town", "state", "club", "team",
}

SPECIAL_ALIASES = {
    "manchester city": ["man city", "manchester city"],
    "manchester united": ["man united", "man utd", "manchester united"],
    "tottenham hotspur": ["tottenham", "spurs"],
    "wolverhampton wanderers": ["wolves", "wolverhampton"],
    "nottingham forest": ["nottingham forest", "forest"],
    "crystal palace": ["crystal palace"],
    "west ham united": ["west ham"],
    "aston villa": ["aston villa"],
    "newcastle united": ["newcastle"],
    "brighton and hove albion": ["brighton"],
    "paris saint germain": ["psg", "paris saint germain", "paris sg"],
    "atletico madrid": ["atletico madrid", "atletico"],
    "real madrid": ["real madrid"],
    "inter milan": ["inter milan", "inter"],
    "internazionale": ["inter milan", "inter"],
    "ac milan": ["ac milan"],
    "bayern munich": ["bayern munich", "bayern"],
    "borussia dortmund": ["dortmund", "borussia dortmund"],
    "portland trail blazers": ["trail blazers", "blazers"],
    "philadelphia 76ers": ["76ers", "sixers"],
    "los angeles lakers": ["lakers", "la lakers"],
    "los angeles clippers": ["clippers", "la clippers"],
    "oklahoma city thunder": ["thunder", "okc"],
    "golden state warriors": ["warriors"],
    "new york knicks": ["knicks"],
    "san antonio spurs": ["spurs"],
}


def normalize_team(name: str) -> str:
    clean = re.sub(r"[^a-z0-9\s]", " ", (name or "").lower())
    tokens = [t for t in clean.split() if t and t not in NOISE_TOKENS]
    return " ".join(tokens)


def get_team_aliases(team_name: str) -> list:
    norm = normalize_team(team_name)
    if not norm:
        return []
    aliases = [norm]
    if norm in SPECIAL_ALIASES:
        aliases.extend(SPECIAL_ALIASES[norm])
    tokens = norm.split()
    if len(tokens) >= 2 and len(tokens[-1]) >= 4 and tokens[-1] not in GENERIC_LAST_TOKENS:
        aliases.append(tokens[-1])
    if len(tokens) >= 2 and len(tokens[0]) >= 5 and tokens[0] not in {
        "north", "south", "west", "east", "new", "san", "los", "las", "real",
        "manchester", "inter", "atletico", "sporting", "athletic", "royal", "stade",
    }:
        aliases.append(tokens[0])
    return list(dict.fromkeys(aliases))


def text_mentions_team(text: str, team_name: str) -> bool:
    norm_text = f" {normalize_team(text)} "
    for alias in get_team_aliases(team_name):
        if re.search(rf"\b{re.escape(alias)}\b", norm_text):
            return True
    return False


def teams_match(name_a: str, name_b: str) -> bool:
    a = normalize_team(name_a)
    b = normalize_team(name_b)
    if not a or not b:
        return False
    if a == b:
        return True
    if ("united" in a and "city" in b) or ("city" in a and "united" in b):
        return False
    if ("atletico" in a and "real" in b) or ("real" in a and "atletico" in b):
        return False
    if ("lakers" in a and "clippers" in b) or ("clippers" in a and "lakers" in b):
        return False
    aliases_a = set(get_team_aliases(name_a))
    aliases_b = set(get_team_aliases(name_b))
    if aliases_a & aliases_b:
        return True
    if len(a) >= 5 and len(b) >= 5 and (a in b or b in a):
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.78


def parse_json_field(val):
    if isinstance(val, list):
        return val
    if isinstance(val, str):
        try:
            return json.loads(val)
        except json.JSONDecodeError:
            return []
    return []


# ==========================================================
# MATH ENGINE: POWER DE-VIG, KELLY, POISSON & NBA MODEL
# ==========================================================
def power_devig(odds_dict: dict) -> dict:
    implied = {k: 1.0 / v for k, v in odds_dict.items() if v > 1.0}
    if len(implied) < 2:
        return {}
    total = sum(implied.values())
    if total <= 1.0:
        return {k: q / total for k, q in implied.items()}

    def power_sum(exp: float) -> float:
        return sum(q ** exp for q in implied.values())

    low, high = 1.0, 10.0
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
    return round(max(pct, 0.25), 2)


def poisson_pmf(lam: float, k: int) -> float:
    if lam <= 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam) * (lam ** k) / math.factorial(k)


def poisson_football_probs(home_xg: float, away_xg: float, line: float = 2.5, max_goals: int = 8) -> dict:
    p_home = p_draw = p_away = p_over = p_under = 0.0
    for h in range(max_goals + 1):
        ph = poisson_pmf(home_xg, h)
        for a in range(max_goals + 1):
            p = ph * poisson_pmf(away_xg, a)
            if h > a:
                p_home += p
            elif h == a:
                p_draw += p
            else:
                p_away += p
            if h + a > line:
                p_over += p
            elif h + a < line:
                p_under += p
    tot = p_home + p_draw + p_away
    ou_tot = p_over + p_under
    if tot <= 0 or ou_tot <= 0:
        return {}
    return {
        "home": p_home / tot,
        "draw": p_draw / tot,
        "away": p_away / tot,
        "over": p_over / ou_tot,
        "under": p_under / ou_tot,
    }


def nba_net_rating_prob(home_diff: float, away_diff: float) -> tuple:
    expected_margin = (home_diff - away_diff) + 2.8
    p_home = 1.0 / (1.0 + math.exp(-expected_margin / 6.5))
    return p_home, 1.0 - p_home


# ==========================================================
# FORMATTING & TELEGRAM MESSAGING
# ==========================================================
def format_money(amount: float) -> str:
    return f"{CURRENCY_SYMBOL}{amount:,.0f}" if amount >= 1000 else f"{CURRENCY_SYMBOL}{amount:.2f}"


def max_hours_for_sport(sport_key: str) -> int:
    return MAX_HOURS_AHEAD_FOOTBALL if sport_key.startswith("soccer_") else MAX_HOURS_AHEAD_OTHER


def parse_kickoff(commence_time: str, max_hours: int = MAX_HOURS_AHEAD_OTHER):
    try:
        dt = datetime.fromisoformat(commence_time.replace("Z", "+00:00"))
        now = utc_now()
        if dt <= now or dt > now + timedelta(hours=max_hours):
            return None
        return dt.strftime("%b %d, %Y — %H:%M UTC")
    except (ValueError, TypeError):
        return None


def format_outcome_label(market_key: str, name: str, home_team: str, away_team: str, point=None) -> str:
    if market_key == "totals":
        pt_str = f"{point:g}" if point is not None else ""
        unit = "Points" if (point is not None and point >= 20) else "Goals"
        return f"{name} {pt_str} {unit}".strip()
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
        time.sleep(1.3)
        return True
    except requests.RequestException as exc:
        print(f"[TELEGRAM NETWORK ERROR] {exc}")
        return False


def maybe_send_daily_briefing(state: dict) -> int:
    """Publishes 1 unique discipline briefing per day at/after 08:00 UTC."""
    if not ENABLE_DAILY_BRIEFING:
        return 0
    now = utc_now()
    today = today_utc_str()
    if state.get("last_briefing_date") == today or now.hour < DAILY_BRIEFING_HOUR_UTC:
        return 0
    idx = (now.timetuple().tm_yday - 1) % len(DAILY_BRIEFINGS)
    principle, body, reminder = DAILY_BRIEFINGS[idx]
    text = (
        f"☀️ <b>DAILY DISCIPLINE BRIEFING — ValueScan Pro</b>\n\n"
        f"🧠 <b>Today's Principle:</b> <i>{html.escape(principle)}</i>\n\n"
        f"{html.escape(body)}\n\n"
        f"🛡️ <b>Risk Reminder:</b> {html.escape(reminder)}\n\n"
        f"<i>📡 Automated scanners are active across Football, NBA, Tennis &amp; Polymarket.</i>"
    )
    if send_telegram_message(text):
        state["last_briefing_date"] = today
        print(f"[BRIEFING] Published daily briefing #{idx + 1} for {today}.")
        return 1
    return 0


def maybe_send_evening_motivation(state: dict) -> int:
    """Publishes 1 unique positive-energy motivation message per day at/after 20:00 UTC."""
    if not ENABLE_EVENING_MOTIVATION:
        return 0
    now = utc_now()
    today = today_utc_str()
    if state.get("last_motivation_date") == today or now.hour < EVENING_MOTIVATION_HOUR_UTC:
        return 0
    idx = (now.timetuple().tm_yday - 1) % len(EVENING_MOTIVATIONS)
    headline, message = EVENING_MOTIVATIONS[idx]
    text = (
        f"🌙 <b>EVENING POSITIVE BOOST — ValueScan Pro</b>\n\n"
        f"✨ <b>{html.escape(headline)}</b>\n\n"
        f"{html.escape(message)}\n\n"
        f"<i>⚡ Wishing you a peaceful evening, sharp focus, and unstoppable positive energy!</i>"
    )
    if send_telegram_message(text):
        state["last_motivation_date"] = today
        print(f"[MOTIVATION] Published evening motivation #{idx + 1} for {today}.")
        return 1
    return 0


def register_open_pick(state: dict, pick_id: str, alert_type: str, sport_key: str,
                       tournament: str, home_team: str, away_team: str, kickoff_iso: str,
                       kickoff_str: str, market_key: str, selection: str, point,
                       odd: float, fair_odd: float, edge: float, stake_pct: float) -> None:
    stake_units = round(stake_pct / BASE_UNIT_PCT, 2)
    match_name = f"{home_team} vs {away_team}"
    state["open_picks"][pick_id] = {
        "pick_id": pick_id,
        "alert_type": alert_type,
        "sport_key": sport_key,
        "tournament": tournament,
        "home_team": home_team,
        "away_team": away_team,
        "match": match_name,
        "kickoff_iso": kickoff_iso,
        "kickoff_str": kickoff_str,
        "market": market_key,
        "selection": selection,
        "point": point,
        "odd": odd,
        "open_fair_odd": fair_odd,
        "closing_fair_odd": fair_odd,
        "stake_units": stake_units,
        "logged_at": utc_now().isoformat(),
    }
    market_label = "Over/Under" if market_key == "totals" else "Match Winner"
    append_csv_row(
        pick_id, alert_type, tournament, match_name, kickoff_str,
        market_label, f"{selection}@{odd}", odd, edge, stake_units,
    )


# ==========================================================
# MODULE 1B: ESPN NBA INJURY RADAR (0 ODDS API CREDITS)
# ==========================================================
def fetch_espn_nba_today_teams() -> dict:
    teams_playing = {}
    for offset in (0, 1):
        date_str = (utc_now() + timedelta(days=offset)).strftime("%Y%m%d")
        url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={date_str}"
        try:
            resp = requests.get(url, headers=HTTP_HEADERS, timeout=15)
            if resp.status_code != 200:
                continue
            for ev in resp.json().get("events", []):
                status_state = ev.get("status", {}).get("type", {}).get("state", "")
                if status_state == "post":
                    continue
                comp = ev.get("competitions", [{}])[0]
                competitors = comp.get("competitors", [])
                if len(competitors) != 2:
                    continue
                names = [c.get("team", {}).get("displayName", "") for c in competitors]
                match_label = f"{names[0]} vs {names[1]}"
                kickoff_iso = ev.get("date", "")
                for n in names:
                    teams_playing[normalize_team(n)] = {"team": n, "match": match_label, "date": kickoff_iso}
        except requests.RequestException:
            continue
    return teams_playing


def run_nba_injury_radar(state: dict) -> int:
    if not ENABLE_INJURY_RADAR:
        return 0
    url = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
    try:
        resp = requests.get(url, headers=HTTP_HEADERS, timeout=15)
        if resp.status_code != 200:
            print(f"[INJURY RADAR] ESPN HTTP {resp.status_code}")
            return 0
        payload = resp.json()
    except requests.RequestException as exc:
        print(f"[INJURY RADAR ERROR] {exc}")
        return 0

    playing_teams = fetch_espn_nba_today_teams()
    known = state.get("known_injuries", {})
    initialized = state.get("injuries_initialized", False)
    new_alerts = []

    for team_entry in payload.get("injuries", []):
        team_name = team_entry.get("displayName", "")
        norm_team = normalize_team(team_name)
        for inj in team_entry.get("injuries", []):
            athlete = inj.get("athlete", {})
            player_name = athlete.get("displayName", "")
            player_id = str(athlete.get("id") or f"{norm_team}_{player_name}")
            status = (inj.get("status") or "").strip()
            comment = (inj.get("shortComment") or inj.get("longComment") or "").strip()
            if not player_name or not status:
                continue

            prev_status = known.get(player_id)
            known[player_id] = status

            if not initialized:
                continue
            if status.lower() in ("out", "doubtful") and prev_status != status:
                if norm_team in playing_teams:
                    game_info = playing_teams[norm_team]
                    alert_key = f"INJ|{player_id}|{status}|{today_utc_str()}"
                    if alert_key not in state["sent_alerts"]:
                        new_alerts.append((alert_key, team_name, player_name, status, comment, game_info))

    state["known_injuries"] = known
    if not initialized:
        state["injuries_initialized"] = True
        print(f"[INJURY RADAR] Baseline initialized with {len(known)} NBA injury records ({len(playing_teams)} teams playing soon).")
        return 0

    sent = 0
    for alert_key, team_name, player_name, status, comment, game_info in new_alerts[:4]:
        badge = "🚨 OUT" if status.lower() == "out" else "⚠️ DOUBTFUL"
        text = (
            f"🏥 <b>NBA INJURY RADAR — {badge}</b>\n\n"
            f"🏀 <b>Team:</b> {html.escape(team_name)}\n"
            f"👤 <b>Player:</b> {html.escape(player_name)}\n"
            f"🏟️ <b>Upcoming Match:</b> {html.escape(game_info['match'])}\n"
            f"📋 <b>Update:</b> {html.escape(comment[:220] or status)}\n\n"
            f"<i>⚡ Check soft bookmakers &amp; Polymarket immediately for lagging team spreads, "
            f"totals, and teammate player props before lines fully adjust.</i>"
        )
        if send_telegram_message(text):
            state["sent_alerts"][alert_key] = utc_now().isoformat()
            sent += 1

    print(f"[INJURY RADAR] Checked NBA reports | New game-day alerts sent: {sent}")
    return sent


# ==========================================================
# MODULE 3A: FREE STATISTICAL DATA (ESPN STANDINGS -> POISSON / NBA)
# ==========================================================
def fetch_espn_football_ratings(espn_league: str) -> dict:
    url = f"https://site.api.espn.com/apis/v2/sports/soccer/{espn_league}/standings"
    try:
        resp = requests.get(url, headers=HTTP_HEADERS, timeout=15)
        if resp.status_code != 200:
            print(f"[STAT MODEL] ESPN soccer/{espn_league} standings HTTP {resp.status_code}")
            return {}
        data = resp.json()
    except requests.RequestException as exc:
        print(f"[STAT MODEL] ESPN soccer/{espn_league} error: {exc}")
        return {}

    teams = {}
    total_goals = 0.0
    total_games = 0.0

    for child in data.get("children", []):
        entries = child.get("standings", {}).get("entries", [])
        for entry in entries:
            team_name = entry.get("team", {}).get("displayName", "")
            stat_map = {s.get("name"): s.get("value") for s in entry.get("stats", []) if s.get("value") is not None}
            gp = float(stat_map.get("gamesPlayed", 0))
            gf = float(stat_map.get("pointsFor", stat_map.get("goalsFor", 0)))
            ga = float(stat_map.get("pointsAgainst", stat_map.get("goalsAgainst", 0)))
            if gp >= 3 and team_name:
                teams[team_name] = {"gp": gp, "gf_pg": gf / gp, "ga_pg": ga / gp}
                total_goals += gf
                total_games += gp

    if total_games <= 0 or not teams:
        return {}
    league_avg = max(total_goals / total_games, 0.8)
    print(f"[STAT MODEL] Loaded {len(teams)} teams for {espn_league} (avg {league_avg:.2f} goals/team).")
    return {"league_avg": league_avg, "teams": teams}


def fetch_espn_nba_ratings() -> dict:
    url = "https://site.api.espn.com/apis/v2/sports/basketball/nba/standings"
    try:
        resp = requests.get(url, headers=HTTP_HEADERS, timeout=15)
        if resp.status_code != 200:
            print(f"[STAT MODEL] ESPN NBA standings HTTP {resp.status_code}")
            return {}
        data = resp.json()
    except requests.RequestException as exc:
        print(f"[STAT MODEL] ESPN NBA error: {exc}")
        return {}

    teams = {}
    for child in data.get("children", []):
        for entry in child.get("standings", {}).get("entries", []):
            team_name = entry.get("team", {}).get("displayName", "")
            stat_map = {s.get("name"): s.get("value") for s in entry.get("stats", []) if s.get("value") is not None}
            wins = float(stat_map.get("wins", 0))
            losses = float(stat_map.get("losses", 0))
            gp = wins + losses
            if gp < 5 or not team_name:
                continue
            avg_pf = stat_map.get("avgPointsFor")
            avg_pa = stat_map.get("avgPointsAgainst")
            if avg_pf is not None and avg_pa is not None:
                diff = float(avg_pf) - float(avg_pa)
            else:
                pf = float(stat_map.get("pointsFor", 0))
                pa = float(stat_map.get("pointsAgainst", 0))
                diff = (pf - pa) / gp if (pf and pa) else ((wins / gp) - 0.5) * 18.0
            teams[team_name] = {"gp": gp, "diff": diff, "win_pct": wins / gp}

    print(f"[STAT MODEL] Loaded {len(teams)} NBA team ratings.")
    return teams


def lookup_team_stat(ratings_dict: dict, target_name: str):
    for k, v in ratings_dict.items():
        if teams_match(k, target_name):
            return v
    return None


def compute_model_probs(sport_key: str, home_team: str, away_team: str,
                        market_key: str, point, ratings_cache: dict) -> dict:
    cfg = SPORT_CONFIG.get(sport_key)
    if not cfg:
        return {}

    if sport_key == "basketball_nba" and market_key == "h2h":
        if "nba" not in ratings_cache:
            ratings_cache["nba"] = fetch_espn_nba_ratings()
        nba_teams = ratings_cache["nba"]
        h_stat = lookup_team_stat(nba_teams, home_team)
        a_stat = lookup_team_stat(nba_teams, away_team)
        if not h_stat or not a_stat:
            return {}
        p_home, p_away = nba_net_rating_prob(h_stat["diff"], a_stat["diff"])
        return {home_team: p_home, away_team: p_away}

    if cfg["espn_sport"] == "soccer":
        lg = cfg["espn_league"]
        if lg not in ratings_cache:
            ratings_cache[lg] = fetch_espn_football_ratings(lg)
        lg_data = ratings_cache[lg]
        if not lg_data:
            return {}
        h_stat = lookup_team_stat(lg_data["teams"], home_team)
        a_stat = lookup_team_stat(lg_data["teams"], away_team)
        if not h_stat or not a_stat:
            return {}
        avg = lg_data["league_avg"]
        home_xg = (h_stat["gf_pg"] / avg) * (a_stat["ga_pg"] / avg) * avg * 1.12
        away_xg = (a_stat["gf_pg"] / avg) * (h_stat["ga_pg"] / avg) * avg * 0.90
        goal_line = float(point) if (market_key == "totals" and point is not None) else 2.5
        p = poisson_football_probs(home_xg, away_xg, line=goal_line)
        if not p:
            return {}
        if market_key == "h2h":
            return {home_team: p["home"], "Draw": p["draw"], away_team: p["away"]}
        if market_key == "totals" and point is not None:
            return {"Over": p["over"], "Under": p["under"]}

    return {}


# ==========================================================
# THE ODDS API — QUOTA-PACED FETCH & CONSENSUS EXTRACTION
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
        if key in SPORT_CONFIG:
            active[key] = SPORT_CONFIG[key]["title"]
        elif key.startswith("tennis_atp_") or key.startswith("tennis_wta_"):
            active[key] = s.get("title", key)
    return active


def has_upcoming_events(sport_key: str) -> bool:
    url = f"https://api.the-odds-api.com/v4/sports/{sport_key}/events"
    max_h = max_hours_for_sport(sport_key)
    try:
        resp = requests.get(url, params={"apiKey": ODDS_API_KEY}, timeout=15)
        if resp.status_code != 200:
            return False
        return any(parse_kickoff(ev.get("commence_time", ""), max_h) is not None for ev in resp.json())
    except requests.RequestException:
        return False


def build_balanced_queue(active_sports: dict, state: dict) -> list:
    football_tasks = []
    other_tasks = []
    last_scanned = state.get("last_scanned", {})

    for sport_key, title in active_sports.items():
        if not has_upcoming_events(sport_key):
            continue
        cfg = SPORT_CONFIG.get(sport_key)
        prio = cfg["prio"] if cfg else 1
        markets = cfg["markets"] if cfg else ["h2h"]
        for mkt in markets:
            ts = last_scanned.get(f"{sport_key}|{mkt}", "1970-01-01T00:00:00+00:00")
            item = (ts, prio, sport_key, title, mkt)
            if sport_key.startswith("soccer_"):
                football_tasks.append(item)
            else:
                other_tasks.append(item)

    football_tasks.sort(key=lambda x: (x[0], x[1]))
    other_tasks.sort(key=lambda x: (x[0], x[1]))

    queue = []
    fi = oi = 0
    while fi < len(football_tasks) or oi < len(other_tasks):
        for _ in range(2):
            if fi < len(football_tasks):
                queue.append(football_tasks[fi])
                fi += 1
        if oi < len(other_tasks):
            queue.append(other_tasks[oi])
            oi += 1
    return queue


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
                grouped.setdefault(pt, {})[bm_key] = {"outcomes": outcome_map}

    results = []
    for pt, books_map in grouped.items():
        counts = [len(b["outcomes"]) for b in books_map.values()]
        if not counts:
            continue
        expected_len = max(set(counts), key=counts.count)
        clean_books = {bk: b for bk, b in books_map.items() if len(b["outcomes"]) == expected_len}
        if len(clean_books) >= MIN_BOOKMAKERS_CONSENSUS:
            results.append({"point": pt, "books": clean_books, "expected_len": expected_len})
    return results


def compute_medians(books_map: dict) -> dict:
    by_sel = {}
    for bdata in books_map.values():
        for name, price in bdata["outcomes"].items():
            by_sel.setdefault(name, []).append(price)
    return {name: statistics.median(vals) for name, vals in by_sel.items() if vals}


def update_clv_for_open_picks(state: dict, event_id: str, market_key: str, point, true_probs: dict) -> None:
    for pick in state.get("open_picks", {}).values():
        if pick["market"] == market_key and pick.get("point") == point:
            if event_id in pick["pick_id"] and pick["selection"] in true_probs:
                tp = true_probs[pick["selection"]]
                if tp > 0:
                    pick["closing_fair_odd"] = round(1.0 / tp, 3)


# ==========================================================
# MODULE 2: POLYMARKET VS BOOKMAKERS (STRICT FULL-GAME MONEYLINE)
# ==========================================================
POLY_EXCLUDED_KEYWORDS = (
    "champion", "championship", "finals", "mvp", "playoffs", "conference",
    "division", "relegated", "top 4", "award", "rookie", "coach", "draft",
    "series", "advance", "qualify", "ballon", "spread", "o/u", "over/under",
    "handicap", "1st half", "2nd half", "first half", "second half",
    "quarter", "clean sheet", "both teams", "btts", "total goals",
    "total points", "more than", "at least", "exact score", "half time",
    "halftime", "win by", "margin", "points", "rebounds", "assists",
    "threes", "double double", "triple double", "overtime", "odd/even",
    "corners", "cards", "first to score", "last to score", "correct score",
)

POLY_SUBMARKET_REGEX = re.compile(
    r"(\b[1-4]q\b|\b[1-2]h\b|\bq[1-4]\b|\bh[1-2]\b|[+-]\s*\d+(\.\d+)?|\bo/u\b|\bover\s+\d|\bunder\s+\d)",
    re.IGNORECASE,
)


def is_clean_full_game_polymarket(pm: dict) -> bool:
    """Rejects spreads, totals, 1H/2H, quarters, props, and futures markets."""
    smt = (pm.get("sports_market_type") or "").strip().lower()
    if smt and smt != "moneyline":
        return False

    full_text = f"{pm['title']} {pm['question']} {pm['group_title']} {pm['slug']}".lower()
    if any(bad in full_text for bad in POLY_EXCLUDED_KEYWORDS):
        return False
    if POLY_SUBMARKET_REGEX.search(full_text):
        return False
    return True


def fetch_polymarket_sports_markets() -> list:
    markets_out = []
    seen_ids = set()
    queries = [
        {"active": "true", "closed": "false", "limit": 100, "tag_slug": "soccer"},
        {"active": "true", "closed": "false", "limit": 100, "tag_slug": "nba"},
        {"active": "true", "closed": "false", "limit": 100, "tag_slug": "sports"},
    ]
    for params in queries:
        try:
            resp = requests.get(
                "https://gamma-api.polymarket.com/events",
                params=params,
                headers=HTTP_HEADERS,
                timeout=15,
            )
            if resp.status_code != 200:
                continue
            for ev in resp.json():
                ev_title = ev.get("title", "")
                for m in ev.get("markets", []):
                    mid = str(m.get("id", ""))
                    if not mid or mid in seen_ids or m.get("closed"):
                        continue
                    if m.get("acceptingOrders") is False:
                        continue
                    liq = float(m.get("liquidityNum") or m.get("liquidity") or 0)
                    if liq < POLY_MIN_LIQUIDITY:
                        continue
                    outcomes = parse_json_field(m.get("outcomes"))
                    prices = parse_json_field(m.get("outcomePrices"))
                    if len(outcomes) != len(prices) or len(outcomes) < 2:
                        continue
                    parsed = {}
                    for o_name, p_raw in zip(outcomes, prices):
                        try:
                            p_val = float(p_raw)
                            if 0.05 <= p_val <= 0.95:
                                parsed[str(o_name)] = p_val
                        except (ValueError, TypeError):
                            continue
                    if len(parsed) != len(outcomes):
                        continue
                    # Sanity check on price sum for a valid 2-outcome order book
                    if len(parsed) == 2 and not (0.94 <= sum(parsed.values()) <= 1.08):
                        continue

                    item = {
                        "id": mid,
                        "title": ev_title,
                        "question": m.get("question") or ev_title,
                        "group_title": m.get("groupItemTitle") or "",
                        "slug": m.get("slug") or "",
                        "sports_market_type": m.get("sportsMarketType") or "",
                        "liquidity": liq,
                        "prices": parsed,
                    }
                    if not is_clean_full_game_polymarket(item):
                        continue

                    seen_ids.add(mid)
                    markets_out.append(item)
        except requests.RequestException:
            continue
    return markets_out


def run_polymarket_scanner(state: dict) -> int:
    if not ENABLE_POLYMARKET_SCAN:
        return 0
    cached_events = state.get("cached_events", {})
    if not cached_events:
        print("[POLYMARKET] No cached bookmaker events available to compare yet.")
        return 0

    poly_markets = fetch_polymarket_sports_markets()
    matched_markets = 0
    best_poly_edge = None
    sent = 0

    for eid, ev in cached_events.items():
        home = ev["home_team"]
        away = ev["away_team"]
        sport_key = ev.get("sport_key", "")
        true_probs = ev.get("h2h_true_probs", {})
        best_book_odds = ev.get("h2h_best_odds", {})
        if not true_probs or not best_book_odds:
            continue
        kickoff_str = parse_kickoff(ev.get("commence_time", ""), max_hours_for_sport(sport_key))
        if not kickoff_str:
            continue

        is_two_way_sport = len(true_probs) == 2
        min_prob_req = MIN_TRUE_PROB_2WAY if is_two_way_sport else MIN_TRUE_PROB_3WAY

        # Collect valid full-game candidates, then keep ONLY the most liquid market per match/side
        best_two_way_pm = None
        best_yesno_by_side = {}

        for pm in poly_markets:
            if not (text_mentions_team(pm["title"], home) and text_mentions_team(pm["title"], away)):
                continue

            outcomes_lower = {k.strip().lower(): v for k, v in pm["prices"].items()}
            q_low = pm["question"].lower()

            # Case 1: Clean 2-way full-game Moneyline (e.g. ["Hornets", "Raptors"])
            if is_two_way_sport and len(pm["prices"]) == 2 and "yes" not in outcomes_lower:
                poly_team_probs = {}
                for outcome_label, poly_p in pm["prices"].items():
                    if teams_match(outcome_label, home):
                        poly_team_probs[home] = poly_p
                    elif teams_match(outcome_label, away):
                        poly_team_probs[away] = poly_p
                if len(poly_team_probs) == 2:
                    if best_two_way_pm is None or pm["liquidity"] > best_two_way_pm[0]["liquidity"]:
                        best_two_way_pm = (pm, poly_team_probs)

            # Case 2: Soccer Yes/No full-game win market ("Will Arsenal win ...?")
            elif not is_two_way_sport and "yes" in outcomes_lower and "win" in q_low and "draw" not in q_low:
                mentions_h = text_mentions_team(pm["question"], home)
                mentions_a = text_mentions_team(pm["question"], away)
                target_side = None
                if mentions_h and not mentions_a:
                    target_side = home
                elif mentions_a and not mentions_h:
                    target_side = away
                if target_side:
                    prev = best_yesno_by_side.get(target_side)
                    if prev is None or pm["liquidity"] > prev[0]["liquidity"]:
                        best_yesno_by_side[target_side] = (pm, {target_side: outcomes_lower["yes"]})

        selected_entries = []
        if best_two_way_pm:
            selected_entries.append(best_two_way_pm)
        else:
            selected_entries.extend(best_yesno_by_side.values())

        for pm, poly_team_probs in selected_entries:
            # Sanity guard: reject any market diverging >12% from sharp probability
            # (protects against unmatched sub-markets, live/postponed games, or wrong rules)
            divergent = False
            for side, poly_p in poly_team_probs.items():
                sp = true_probs.get(side)
                if sp and abs(poly_p - sp) > POLY_MAX_PROB_DIVERGENCE:
                    divergent = True
                    break
            if divergent:
                continue

            matched_markets += 1
            market_label = pm["question"]

            # 1) Cross-Market Arbitrage (only 1 best direction per match, clean 2-way full-game)
            if is_two_way_sport and len(poly_team_probs) == 2:
                best_arb_dir = None
                for side_a, side_b in [(home, away), (away, home)]:
                    if side_a not in poly_team_probs or side_b not in best_book_odds:
                        continue
                    poly_odd = round(1.0 / poly_team_probs[side_a], 3)
                    book_odd = best_book_odds[side_b]
                    inv_sum = (1.0 / poly_odd) + (1.0 / book_odd)
                    if inv_sum < 1.0:
                        profit_pct = (1.0 / inv_sum) - 1.0
                        if MIN_ARB_PROFIT <= profit_pct <= MAX_ARB_PROFIT:
                            if best_arb_dir is None or profit_pct > best_arb_dir["profit_pct"]:
                                best_arb_dir = {
                                    "side_a": side_a, "side_b": side_b,
                                    "poly_odd": poly_odd, "poly_p": poly_team_probs[side_a],
                                    "book_odd": book_odd, "inv_sum": inv_sum,
                                    "profit_pct": profit_pct,
                                }
                if best_arb_dir:
                    arb_key = f"POLYARB|{eid}"
                    if arb_key not in state["sent_alerts"]:
                        inv_sum = best_arb_dir["inv_sum"]
                        s1 = round(EXAMPLE_BUDGET * ((1.0 / best_arb_dir["poly_odd"]) / inv_sum), 2)
                        s2 = round(EXAMPLE_BUDGET * ((1.0 / best_arb_dir["book_odd"]) / inv_sum), 2)
                        profit_usd = round((EXAMPLE_BUDGET / inv_sum) - EXAMPLE_BUDGET, 2)
                        text = (
                            f"🌐 <b>POLYMARKET × BOOKMAKER ARBITRAGE (+{best_arb_dir['profit_pct']*100:.2f}%)</b>\n\n"
                            f"🏆 <b>Tournament:</b> {html.escape(ev['tournament'])}\n"
                            f"🏟️ <b>Match:</b> {html.escape(home)} vs {html.escape(away)}\n"
                            f"📂 <b>Polymarket Market:</b> {html.escape(market_label)}\n"
                            f"🕒 <b>Kickoff:</b> {html.escape(kickoff_str)}\n\n"
                            f"📌 <b>LEG 1 (Polymarket):</b> {html.escape(best_arb_dir['side_a'])} @ <code>{best_arb_dir['poly_odd']:.2f}</code> "
                            f"({best_arb_dir['poly_p']*100:.1f}¢) | 💵 <code>{format_money(s1)}</code>\n"
                            f"📌 <b>LEG 2 (Sportsbook):</b> {html.escape(best_arb_dir['side_b'])} @ <code>{best_arb_dir['book_odd']:.2f}</code> "
                            f"| 💵 <code>{format_money(s2)}</code>\n\n"
                            f"💰 <b>Est. Locked Profit (per {format_money(EXAMPLE_BUDGET)}):</b> <b>+{format_money(profit_usd)}</b>\n"
                            f"💧 <b>Polymarket Liquidity:</b> ${pm['liquidity']:,.0f}\n"
                            f"<i>⚠️ Confirm full-game Moneyline rules &amp; live order-book depth before executing.</i>"
                        )
                        if send_telegram_message(text):
                            state["sent_alerts"][arb_key] = utc_now().isoformat()
                            sent += 1

            # 2) Cross-Market +EV on Polymarket vs Sharp Fair Value
            for team_side, poly_p in poly_team_probs.items():
                sharp_p = true_probs.get(team_side)
                if not sharp_p:
                    continue
                poly_odd = round(1.0 / poly_p, 2)
                edge = (sharp_p * poly_odd) - 1.0
                if best_poly_edge is None or edge > best_poly_edge["edge"]:
                    best_poly_edge = {"match": f"{home} vs {away}", "side": team_side, "poly_p": poly_p, "sharp_p": sharp_p, "edge": edge}
                ev_key = f"POLYEV|{eid}|{team_side}"
                if (
                    POLY_MIN_EDGE <= edge <= POLY_MAX_EDGE
                    and sharp_p >= min_prob_req
                    and ev_key not in state["sent_alerts"]
                ):
                    stake_pct = fractional_kelly_pct(sharp_p, poly_odd, KELLY_FRACTION, MAX_STAKE_PCT)
                    ex_stake = round(EXAMPLE_BUDGET * (stake_pct / 100.0), 2)
                    text = (
                        f"💎 <b>POLYMARKET VALUE GAP (+{edge*100:.2f}% EV)</b>\n\n"
                        f"🏆 <b>Tournament:</b> {html.escape(ev['tournament'])}\n"
                        f"🏟️ <b>Match:</b> {html.escape(home)} vs {html.escape(away)}\n"
                        f"📂 <b>Polymarket Market:</b> {html.escape(market_label)}\n"
                        f"🕒 <b>Kickoff:</b> {html.escape(kickoff_str)}\n\n"
                        f"🎯 <b>BUY ON POLYMARKET:</b> {html.escape(team_side)}\n"
                        f"📈 <b>Polymarket Price:</b> <code>{poly_p*100:.1f}¢</code> (Implied Odd: <code>{poly_odd:.2f}</code>)\n"
                        f"📊 <b>Sharp Fair Probability:</b> {sharp_p*100:.1f}% (Fair Odd: <code>{1/sharp_p:.2f}</code>)\n"
                        f"💧 <b>Liquidity:</b> ${pm['liquidity']:,.0f}\n"
                        f"💵 <b>Suggested Stake:</b> <code>{stake_pct}%</code> ({format_money(ex_stake)} / {format_money(EXAMPLE_BUDGET)})\n\n"
                        f"<i>ℹ️ Crowd pricing on Polymarket lags behind sharp global odds. Verify live order book before buying.</i>"
                    )
                    if send_telegram_message(text):
                        state["sent_alerts"][ev_key] = utc_now().isoformat()
                        register_open_pick(
                            state, ev_key, "POLYMARKET_EV", sport_key, ev["tournament"],
                            home, away, ev["commence_time"], kickoff_str, "h2h", team_side,
                            None, poly_odd, round(1.0 / sharp_p, 3), edge, stake_pct,
                        )
                        sent += 1

    best_p_str = (
        f"{best_poly_edge['match']} | {best_poly_edge['side']} "
        f"(poly={best_poly_edge['poly_p']*100:.1f}¢ vs sharp={best_poly_edge['sharp_p']*100:.1f}%, edge={best_poly_edge['edge']*100:+.2f}%)"
        if best_poly_edge else "None"
    )
    print(f"[POLYMARKET] Clean full-game markets: {len(poly_markets)} | Matched: {matched_markets} | Best Poly edge: {best_p_str} | Alerts: {sent}")
    return sent


# ==========================================================
# MODULE 1A + 3A: ODDS SCANNER (ARB + SHARP STEAM + +EV + STAT MODEL)
# ==========================================================
def run_odds_and_model_scan(state: dict) -> int:
    if state["daily_credits"]["used"] >= DAILY_CREDIT_LIMIT:
        print(f"[QUOTA] Daily limit reached ({state['daily_credits']['used']}/{DAILY_CREDIT_LIMIT}). Skipping paid odds scan.")
        return 0

    is_manual_run = os.getenv("GITHUB_EVENT_NAME", "") == "workflow_dispatch"
    last_ts = state.get("last_odds_scan_ts", "")
    if last_ts and not is_manual_run:
        try:
            last_dt = datetime.fromisoformat(last_ts.replace("Z", "+00:00"))
            elapsed_min = (utc_now() - last_dt).total_seconds() / 60.0
            if elapsed_min < ODDS_SCAN_COOLDOWN_MINUTES:
                print(
                    f"[PACING] Last odds scan {elapsed_min:.0f}m ago "
                    f"(cooldown {ODDS_SCAN_COOLDOWN_MINUTES}m). Running free modules only."
                )
                return 0
        except ValueError:
            pass

    active_sports = discover_active_sports()
    if not active_sports:
        print("[INFO] No active whitelisted sports.")
        return 0

    tasks = build_balanced_queue(active_sports, state)
    print(f"[QUEUE] {len(tasks)} active league/market tasks queued (Football + NBA/Tennis balanced).")

    credits_this_run = 0
    alerts_sent = 0
    ratings_cache = {}
    diagnostics = {"events": 0, "markets": 0, "best_ev": None, "best_arb": None, "best_model": None}

    for _, _, sport_key, tournament, market_key in tasks:
        if credits_this_run >= MAX_CREDITS_PER_RUN or state["daily_credits"]["used"] >= DAILY_CREDIT_LIMIT:
            break

        events, monthly_rem = fetch_odds(sport_key, market_key)
        credits_this_run += 1
        state["daily_credits"]["used"] += 1
        state["last_scanned"][f"{sport_key}|{market_key}"] = utc_now().isoformat()
        state["last_odds_scan_ts"] = utc_now().isoformat()

        if monthly_rem is not None and monthly_rem <= MIN_MONTHLY_RESERVE:
            print(f"[QUOTA GUARD] Monthly reserve reached ({monthly_rem} left).")
            break

        max_h = max_hours_for_sport(sport_key)

        for ev in events:
            kickoff_str = parse_kickoff(ev.get("commence_time", ""), max_h)
            if not kickoff_str:
                continue
            diagnostics["events"] += 1
            eid = ev["id"]
            home = ev["home_team"]
            away = ev["away_team"]
            match_name = f"{home} vs {away}"
            groups = extract_market_groups(ev, market_key)

            for group in groups:
                diagnostics["markets"] += 1
                books_map = group["books"]
                point = group["point"]
                pt_tag = f"@{point}" if point is not None else ""
                medians = compute_medians(books_map)

                if SHARP_BOOK in books_map:
                    true_probs = power_devig(books_map[SHARP_BOOK]["outcomes"])
                    is_sharp_ref = True
                else:
                    true_probs = power_devig(medians)
                    is_sharp_ref = False
                if not true_probs:
                    continue

                is_three_way = len(true_probs) >= 3
                ev_min_prob = MIN_TRUE_PROB_3WAY if is_three_way else MIN_TRUE_PROB_2WAY
                model_min_prob = MODEL_MIN_PROB_3WAY if is_three_way else MODEL_MIN_PROB_2WAY

                update_clv_for_open_picks(state, eid, market_key, point, true_probs)

                best_odds = {}
                for bm_key, bdata in books_map.items():
                    for sel, price in bdata["outcomes"].items():
                        if price > medians.get(sel, price) * MAX_OUTLIER_RATIO:
                            continue
                        if sel not in best_odds or price > best_odds[sel]["price"]:
                            best_odds[sel] = {"price": price, "bm_key": bm_key}

                if market_key == "h2h":
                    state["cached_events"][eid] = {
                        "sport_key": sport_key,
                        "tournament": tournament,
                        "home_team": home,
                        "away_team": away,
                        "commence_time": ev["commence_time"],
                        "h2h_true_probs": true_probs,
                        "h2h_best_odds": {k: v["price"] for k, v in best_odds.items()},
                        "cached_at": utc_now().isoformat(),
                    }

                # --- A) ARBITRAGE ---
                if ENABLE_ARBITRAGE and len(best_odds) == group["expected_len"]:
                    unique_books = {v["bm_key"] for v in best_odds.values()}
                    inv_sum = sum(1.0 / v["price"] for v in best_odds.values())
                    if diagnostics["best_arb"] is None or inv_sum < diagnostics["best_arb"]:
                        diagnostics["best_arb"] = inv_sum
                    if len(unique_books) >= 2 and inv_sum < 1.0:
                        profit_pct = (1.0 / inv_sum) - 1.0
                        arb_key = f"ARB|{eid}|{market_key}{pt_tag}"
                        if MIN_ARB_PROFIT <= profit_pct <= MAX_ARB_PROFIT and arb_key not in state["sent_alerts"]:
                            legs_txt = []
                            for idx, (sel, info) in enumerate(best_odds.items(), 1):
                                stk = round(EXAMPLE_BUDGET * ((1.0 / info["price"]) / inv_sum), 2)
                                lbl = format_outcome_label(market_key, sel, home, away, point)
                                legs_txt.append(f"📌 <b>BET {idx}: {html.escape(lbl)}</b>\n📈 Odds: <code>{info['price']}</code> | 💵 <code>{format_money(stk)}</code>")
                            profit_usd = round((EXAMPLE_BUDGET / inv_sum) - EXAMPLE_BUDGET, 2)
                            mkt_lbl = "Over/Under" if market_key == "totals" else "Match Winner"
                            text = (
                                f"🛡️ <b>ARBITRAGE ALERT (+{profit_pct*100:.2f}% LOCKED)</b>\n\n"
                                f"🏆 <b>Tournament:</b> {html.escape(tournament)}\n"
                                f"🏟️ <b>Match:</b> {html.escape(match_name)}\n"
                                f"📂 <b>Market:</b> {mkt_lbl}\n"
                                f"🕒 <b>Kickoff:</b> {html.escape(kickoff_str)}\n\n"
                                + "\n\n".join(legs_txt)
                                + f"\n\n💰 <b>Est. Profit (per {format_money(EXAMPLE_BUDGET)}):</b> <b>+{format_money(profit_usd)}</b>"
                            )
                            if send_telegram_message(text):
                                state["sent_alerts"][arb_key] = utc_now().isoformat()
                                alerts_sent += 1

                # --- B) SHARP MONEY / STEAM DETECTION ---
                for sel, cur_p in true_probs.items():
                    hist_key = f"{eid}|{market_key}{pt_tag}|{sel}"
                    prev = state["sharp_history"].get(hist_key)
                    if prev is None:
                        state["sharp_history"][hist_key] = {"open_prob": cur_p, "last_prob": cur_p, "ts": utc_now().isoformat()}
                    else:
                        prob_jump = cur_p - prev["open_prob"]
                        state["sharp_history"][hist_key]["last_prob"] = cur_p
                        state["sharp_history"][hist_key]["ts"] = utc_now().isoformat()

                        if (
                            ENABLE_SHARP_STEAM
                            and is_sharp_ref
                            and prob_jump >= SHARP_STEAM_MIN_PROB_JUMP
                            and sel in best_odds
                            and best_odds[sel]["bm_key"] != SHARP_BOOK
                        ):
                            lag_odd = best_odds[sel]["price"]
                            lag_ev = (cur_p * lag_odd) - 1.0
                            steam_key = f"STEAM|{eid}|{market_key}{pt_tag}|{sel}"
                            if (
                                MIN_ODD <= lag_odd <= MAX_ODD
                                and lag_ev >= SHARP_STEAM_MIN_LAG_EV
                                and steam_key not in state["sent_alerts"]
                            ):
                                fair_odd = round(1.0 / cur_p, 2)
                                old_fair = round(1.0 / prev["open_prob"], 2)
                                lbl = format_outcome_label(market_key, sel, home, away, point)
                                stake_pct = min(MAX_STAKE_PCT, 1.0)
                                ex_stake = round(EXAMPLE_BUDGET * (stake_pct / 100.0), 2)
                                text = (
                                    f"🔥 <b>SHARP MONEY STEAM ALERT</b>\n\n"
                                    f"🏆 <b>Tournament:</b> {html.escape(tournament)}\n"
                                    f"🏟️ <b>Match:</b> {html.escape(match_name)}\n"
                                    f"🕒 <b>Kickoff:</b> {html.escape(kickoff_str)}\n\n"
                                    f"🎯 <b>PICK: {html.escape(lbl)}</b>\n"
                                    f"📉 <b>Sharp Line Drop:</b> <code>{old_fair}</code> ➡️ <code>{fair_odd}</code> "
                                    f"(+{prob_jump*100:.1f}% prob)\n"
                                    f"📈 <b>Lagging Target Odds:</b> <code>{lag_odd}</code>\n"
                                    f"💵 <b>Suggested Stake:</b> <code>{stake_pct}%</code> ({format_money(ex_stake)} / {format_money(EXAMPLE_BUDGET)})\n\n"
                                    f"<i>⚡ Sharp global markets dropped sharply on this side while slower books are still lagging. "
                                    f"Play only at {fair_odd}+.</i>"
                                )
                                if send_telegram_message(text):
                                    state["sent_alerts"][steam_key] = utc_now().isoformat()
                                    register_open_pick(
                                        state, steam_key, "SHARP_STEAM", sport_key, tournament,
                                        home, away, ev["commence_time"], kickoff_str, market_key,
                                        sel, point, lag_odd, fair_odd, lag_ev, stake_pct,
                                    )
                                    alerts_sent += 1

                # --- C) CONSERVATIVE +EV SINGLE ---
                if ENABLE_CONSERVATIVE_EV:
                    best_ev_pick = None
                    for sel, info in best_odds.items():
                        if info["bm_key"] == SHARP_BOOK:
                            continue
                        tp = true_probs.get(sel)
                        odd = info["price"]
                        if not tp:
                            continue
                        ev_val = (tp * odd) - 1.0
                        if tp >= ev_min_prob and MIN_ODD <= odd <= MAX_ODD:
                            if diagnostics["best_ev"] is None or ev_val > diagnostics["best_ev"]["ev"]:
                                diagnostics["best_ev"] = {"match": match_name, "sel": sel, "odd": odd, "ev": ev_val}
                            if MIN_EV <= ev_val <= MAX_EV:
                                if best_ev_pick is None or ev_val > best_ev_pick["ev"]:
                                    best_ev_pick = {"sel": sel, "odd": odd, "tp": tp, "ev": ev_val}

                    if best_ev_pick:
                        ev_key = f"EV|{eid}|{market_key}{pt_tag}"
                        if ev_key not in state["sent_alerts"]:
                            sel = best_ev_pick["sel"]
                            odd = best_ev_pick["odd"]
                            tp = best_ev_pick["tp"]
                            ev_val = best_ev_pick["ev"]
                            fair_odd = round(1.0 / tp, 2)
                            min_play = min(odd, round(fair_odd * (1.0 + MIN_EV), 2))
                            stake_pct = fractional_kelly_pct(tp, odd, KELLY_FRACTION, MAX_STAKE_PCT)
                            ex_stake = round(EXAMPLE_BUDGET * (stake_pct / 100.0), 2)
                            lbl = format_outcome_label(market_key, sel, home, away, point)
                            text = (
                                f"🟢 <b>VALUE PREDICTION (+{ev_val*100:.2f}% EV)</b>\n\n"
                                f"🏆 <b>Tournament:</b> {html.escape(tournament)}\n"
                                f"🏟️ <b>Match:</b> {html.escape(match_name)}\n"
                                f"🕒 <b>Kickoff:</b> {html.escape(kickoff_str)}\n\n"
                                f"🎯 <b>PICK: {html.escape(lbl)}</b>\n"
                                f"📈 <b>Target Odds:</b> <code>{odd}</code> <i>(Playable from <code>{min_play}+</code>)</i>\n"
                                f"📊 <b>True Probability:</b> {tp*100:.1f}% (Fair: <code>{fair_odd}</code>)\n"
                                f"💵 <b>Suggested Stake:</b> <code>{stake_pct}%</code> ({format_money(ex_stake)} / {format_money(EXAMPLE_BUDGET)})\n\n"
                                f"<i>⚠️ Always verify live odds before placing. Never bet money you cannot afford to lose.</i>"
                            )
                            if send_telegram_message(text):
                                state["sent_alerts"][ev_key] = utc_now().isoformat()
                                register_open_pick(
                                    state, ev_key, "VALUE_EV", sport_key, tournament,
                                    home, away, ev["commence_time"], kickoff_str, market_key,
                                    sel, point, odd, fair_odd, ev_val, stake_pct,
                                )
                                alerts_sent += 1

                # --- D) BOTTOM-UP STATISTICAL MODEL (POISSON / NBA NET RATING) ---
                if ENABLE_STAT_MODEL:
                    model_probs = compute_model_probs(sport_key, home, away, market_key, point, ratings_cache)
                    if model_probs:
                        best_model_pick = None
                        for sel, m_prob in model_probs.items():
                            if sel not in best_odds or sel not in true_probs:
                                continue
                            odd = best_odds[sel]["price"]
                            sharp_p = true_probs[sel]
                            if abs(m_prob - sharp_p) > MODEL_MAX_SHARP_GAP:
                                continue
                            model_ev = (m_prob * odd) - 1.0
                            if m_prob >= model_min_prob and MODEL_MIN_ODD <= odd <= MODEL_MAX_ODD:
                                if diagnostics["best_model"] is None or model_ev > diagnostics["best_model"]["ev"]:
                                    diagnostics["best_model"] = {"match": match_name, "sel": sel, "odd": odd, "ev": model_ev}
                                if model_ev >= MODEL_MIN_EDGE:
                                    if best_model_pick is None or model_ev > best_model_pick["ev"]:
                                        best_model_pick = {
                                            "sel": sel, "odd": odd, "m_prob": m_prob,
                                            "sharp_p": sharp_p, "ev": model_ev,
                                        }

                        if best_model_pick:
                            mod_key = f"MODEL|{eid}|{market_key}{pt_tag}"
                            ev_key = f"EV|{eid}|{market_key}{pt_tag}"
                            if mod_key not in state["sent_alerts"] and ev_key not in state["sent_alerts"]:
                                sel = best_model_pick["sel"]
                                odd = best_model_pick["odd"]
                                m_prob = best_model_pick["m_prob"]
                                sharp_p = best_model_pick["sharp_p"]
                                m_ev = best_model_pick["ev"]
                                stake_pct = fractional_kelly_pct(m_prob, odd, KELLY_FRACTION * 0.75, 1.0)
                                ex_stake = round(EXAMPLE_BUDGET * (stake_pct / 100.0), 2)
                                lbl = format_outcome_label(market_key, sel, home, away, point)
                                model_name = "NBA Net-Rating Model" if sport_key == "basketball_nba" else "Football Poisson Goal Model"
                                text = (
                                    f"📐 <b>STAT MODEL PICK ({model_name})</b>\n\n"
                                    f"🏆 <b>Tournament:</b> {html.escape(tournament)}\n"
                                    f"🏟️ <b>Match:</b> {html.escape(match_name)}\n"
                                    f"🕒 <b>Kickoff:</b> {html.escape(kickoff_str)}\n\n"
                                    f"🎯 <b>PICK: {html.escape(lbl)}</b>\n"
                                    f"📈 <b>Target Odds:</b> <code>{odd}</code>\n"
                                    f"📊 <b>Model Win Prob:</b> {m_prob*100:.1f}% vs Market {sharp_p*100:.1f}%\n"
                                    f"✅ <b>Model Edge:</b> +{m_ev*100:.2f}%\n"
                                    f"💵 <b>Suggested Stake:</b> <code>{stake_pct}%</code> ({format_money(ex_stake)} / {format_money(EXAMPLE_BUDGET)})\n\n"
                                    f"<i>ℹ️ Bottom-up statistical edge aligned within sharp market guardrails. Graded automatically after FT.</i>"
                                )
                                if send_telegram_message(text):
                                    state["sent_alerts"][mod_key] = utc_now().isoformat()
                                    register_open_pick(
                                        state, mod_key, "STAT_MODEL", sport_key, tournament,
                                        home, away, ev["commence_time"], kickoff_str, market_key,
                                        sel, point, odd, round(1.0 / sharp_p, 3), m_ev, stake_pct,
                                    )
                                    alerts_sent += 1

    ev_dbg = diagnostics["best_ev"]
    ev_str = f"{ev_dbg['match']} | {ev_dbg['sel']}@{ev_dbg['odd']} ({ev_dbg['ev']*100:+.2f}%)" if ev_dbg else "None"
    mod_dbg = diagnostics["best_model"]
    mod_str = f"{mod_dbg['match']} | {mod_dbg['sel']}@{mod_dbg['odd']} ({mod_dbg['ev']*100:+.2f}%)" if mod_dbg else "None"
    arb_str = f"{diagnostics['best_arb']:.4f}" if diagnostics["best_arb"] else "None"
    print(f"[DIAGNOSTICS] Events: {diagnostics['events']} | Markets: {diagnostics['markets']} | Best Arb: {arb_str}")
    print(f"[DIAGNOSTICS] Best EV: {ev_str} | Best Stat Model: {mod_str}")
    print(f"[ODDS SCAN] Credits used this run: {credits_this_run} | Today: {state['daily_credits']['used']}/{DAILY_CREDIT_LIMIT}")
    return alerts_sent


# ==========================================================
# MODULE 3B: AUTOMATED RESULT GRADING & CLV RECAP (0 CREDITS)
# ==========================================================
def fetch_completed_scores_for_league(espn_sport: str, espn_league: str) -> list:
    completed = []
    for offset in (-2, -1, 0):
        date_str = (utc_now() + timedelta(days=offset)).strftime("%Y%m%d")
        url = f"https://site.api.espn.com/apis/site/v2/sports/{espn_sport}/{espn_league}/scoreboard?dates={date_str}"
        try:
            resp = requests.get(url, headers=HTTP_HEADERS, timeout=15)
            if resp.status_code != 200:
                continue
            for ev in resp.json().get("events", []):
                if not ev.get("status", {}).get("type", {}).get("completed"):
                    continue
                comp = ev.get("competitions", [{}])[0]
                competitors = comp.get("competitors", [])
                home_c = next((c for c in competitors if c.get("homeAway") == "home"), None)
                away_c = next((c for c in competitors if c.get("homeAway") == "away"), None)
                if not home_c or not away_c:
                    continue
                try:
                    h_score = int(float(home_c.get("score", 0)))
                    a_score = int(float(away_c.get("score", 0)))
                except (ValueError, TypeError):
                    continue
                completed.append({
                    "home": home_c.get("team", {}).get("displayName", ""),
                    "away": away_c.get("team", {}).get("displayName", ""),
                    "home_score": h_score,
                    "away_score": a_score,
                })
        except requests.RequestException:
            continue
    return completed


def grade_pick(pick: dict, h_score: int, a_score: int) -> str:
    mkt = pick["market"]
    sel = pick["selection"]
    pt = pick.get("point")

    if mkt == "totals" and pt is not None:
        tot = h_score + a_score
        if tot == pt:
            return "PUSH"
        if sel.lower() == "over":
            return "WIN" if tot > pt else "LOSS"
        if sel.lower() == "under":
            return "WIN" if tot < pt else "LOSS"

    if mkt == "h2h":
        if sel.lower() == "draw":
            return "WIN" if h_score == a_score else "LOSS"
        if teams_match(sel, pick["home_team"]):
            return "WIN" if h_score > a_score else "LOSS"
        if teams_match(sel, pick["away_team"]):
            return "WIN" if a_score > h_score else "LOSS"

    return "UNKNOWN"


def run_auto_grading(state: dict) -> int:
    if not ENABLE_AUTO_GRADING:
        return 0
    open_picks = state.get("open_picks", {})
    if not open_picks:
        return 0

    scores_cache = {}
    settled_msgs = []
    to_delete = []

    for pid, pick in list(open_picks.items()):
        try:
            k_dt = datetime.fromisoformat(pick["kickoff_iso"].replace("Z", "+00:00"))
            if utc_now() < k_dt + timedelta(hours=2):
                continue
            if utc_now() > k_dt + timedelta(days=5):
                to_delete.append(pid)
                continue
        except (ValueError, KeyError):
            continue

        cfg = SPORT_CONFIG.get(pick["sport_key"])
        if not cfg:
            continue
        cache_k = f"{cfg['espn_sport']}|{cfg['espn_league']}"
        if cache_k not in scores_cache:
            scores_cache[cache_k] = fetch_completed_scores_for_league(cfg["espn_sport"], cfg["espn_league"])

        matched_game = None
        for g in scores_cache[cache_k]:
            if teams_match(g["home"], pick["home_team"]) and teams_match(g["away"], pick["away_team"]):
                matched_game = g
                break
        if not matched_game:
            continue

        outcome = grade_pick(pick, matched_game["home_score"], matched_game["away_score"])
        if outcome == "UNKNOWN":
            continue

        stake_u = pick["stake_units"]
        if outcome == "WIN":
            pnl_u = round(stake_u * (pick["odd"] - 1.0), 2)
            state["stats"]["wins"] += 1
            icon = "✅"
        elif outcome == "LOSS":
            pnl_u = round(-stake_u, 2)
            state["stats"]["losses"] += 1
            icon = "❌"
        else:
            pnl_u = 0.0
            state["stats"]["pushes"] += 1
            icon = "➖"

        state["stats"]["units"] = round(state["stats"]["units"] + pnl_u, 2)
        closing_fair = pick.get("closing_fair_odd") or pick.get("open_fair_odd")
        clv_pct = ((pick["odd"] / closing_fair) - 1.0) if closing_fair and closing_fair > 0 else None
        if clv_pct is not None:
            state["stats"]["clv_sum"] += clv_pct
            state["stats"]["clv_count"] += 1

        update_csv_result(pid, outcome, pnl_u, clv_pct)
        to_delete.append(pid)

        score_str = f"{matched_game['home_score']}–{matched_game['away_score']}"
        clv_txt = f" | CLV: {clv_pct*100:+.2f}%" if clv_pct is not None else ""
        settled_msgs.append(
            f"{icon} <b>{html.escape(pick['match'])}</b> ({score_str})\n"
            f"   👉 {html.escape(pick['selection'])} @ <code>{pick['odd']}</code> → <b>{pnl_u:+.2f}u</b>{clv_txt}"
        )

    for pid in to_delete:
        open_picks.pop(pid, None)

    if not settled_msgs:
        return 0

    st = state["stats"]
    avg_clv = (st["clv_sum"] / st["clv_count"] * 100.0) if st["clv_count"] > 0 else 0.0
    text = (
        f"📊 <b>VERIFIED RESULTS &amp; CLV TRACKER</b>\n\n"
        + "\n\n".join(settled_msgs)
        + f"\n\n📈 <b>All-Time Verified Record:</b> {st['wins']}W – {st['losses']}L – {st['pushes']}P\n"
        f"💰 <b>Net Profit:</b> <b>{st['units']:+.2f} units</b> | <b>Avg CLV:</b> <code>{avg_clv:+.2f}%</code>\n"
        f"<i>🤖 Graded automatically against official final scores.</i>"
    )
    if send_telegram_message(text):
        print(f"[GRADING] Settled and published {len(settled_msgs)} pick(s).")
        return 1
    return 0


# ==========================================================
# MAIN ENTRYPOINT
# ==========================================================
def main() -> None:
    if not ODDS_API_KEY or not TELEGRAM_BOT_TOKEN:
        print("[FATAL] ODDS_API_KEY and TELEGRAM_BOT_TOKEN must be set as environment variables.")
        sys.exit(1)

    print(f"=== ValueScan Pro Run Started ({utc_now().strftime('%Y-%m-%d %H:%M UTC')}) ===")
    state = load_state()

    total_alerts = 0
    total_alerts += maybe_send_daily_briefing(state)      # 08:00 UTC (once/day)
    total_alerts += maybe_send_evening_motivation(state)  # 20:00 UTC (once/day)
    total_alerts += run_auto_grading(state)               # 0 Odds API credits
    total_alerts += run_nba_injury_radar(state)           # 0 Odds API credits
    total_alerts += run_odds_and_model_scan(state)        # Balanced Football + NBA (5 credits/scan)
    total_alerts += run_polymarket_scanner(state)         # 0 Odds API credits (Strict Moneyline)

    save_state(state)
    print(f"=== Run Complete | Total messages published: {total_alerts} ===")


if __name__ == "__main__":
    main()
