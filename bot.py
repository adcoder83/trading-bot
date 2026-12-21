#!/usr/bin/env python3
"""Bot de PAPER TRADING de memecoins Solana (argent fictif uniquement).

python3 bot.py          -> un cycle (GitHub Actions)
python3 bot.py --loop   -> boucle continue (serveur permanent, recommandé)

Un cycle :
  1. charge docs/data/state.json
  2. gère les positions ouvertes (sorties)
  3. scanne les nouveaux tokens DexScreener et achète ceux qui passent les filtres
  4. sauvegarde state.json, equity.csv et trades.csv

Bibliothèque standard uniquement. Aucune clé, aucun secret, aucun argent réel.
"""

import csv
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

# ----------------------------------------------------------------------------
# Paramètres
# ----------------------------------------------------------------------------
INITIAL_CAPITAL = 1000.0      # capital fictif de départ ($)
TRADE_SIZE_USD = 50.0         # montant par trade ($)
MAX_POSITIONS = 5             # positions ouvertes max

# Filtres d'entrée
MIN_LIQUIDITY_USD = 20_000
MIN_VOLUME_H1_USD = 10_000
MIN_AGE_MIN = 30
MAX_AGE_H = 48
MIN_BUYS_H1 = 30
MIN_BUY_SELL_RATIO = 1.1
MAX_FDV_USD = 5_000_000

# Sorties
STOP_LOSS_PCT = -25.0
TAKE_PROFIT_PCT = 50.0
TRAILING_ACTIVATION_PCT = 30.0   # trailing actif une fois +30 % atteint
TRAILING_DROP_PCT = 20.0         # -20 % depuis le plus haut
MAX_HOLD_H = 6
EXIT_MIN_LIQUIDITY_USD = 5_000
MAX_MISSING_CYCLES = 3           # sortie si le token n'est plus renvoyé par l'API

# Frais + slippage simulés
BUY_COST_PCT = 3.0
SELL_COST_PCT = 3.0

# API DexScreener (publique, sans clé)
PROFILES_URL = "https://api.dexscreener.com/token-profiles/latest/v1"
TOKENS_URL = "https://api.dexscreener.com/tokens/v1/solana/{}"
BATCH_SIZE = 30
HTTP_TIMEOUT = 20

# Mode boucle (python3 bot.py --loop) : cadence proche du réel
CHECK_EVERY_S = 15               # contrôle des positions ouvertes (stop-loss, etc.)
SCAN_EVERY_S = 60                # scan des nouveaux tokens + point sur la courbe

# Fichiers
ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT, "docs", "data")
STATE_PATH = os.path.join(DATA_DIR, "state.json")
EQUITY_PATH = os.path.join(DATA_DIR, "equity.csv")
TRADES_PATH = os.path.join(DATA_DIR, "trades.csv")
EQUITY_HEADER = ["time", "equity", "cash", "positions"]
TRADES_HEADER = ["time", "symbol", "address", "entry", "exit",
                 "pnl_usd", "pnl_pct", "reason"]
MAX_SEEN = 2000                  # mémoire des tokens déjà tradés
ALLOW_REBUY = True               # True = comme memecoin_bot.py (peut racheter un token déjà vendu)


# ----------------------------------------------------------------------------
# Utilitaires
# ----------------------------------------------------------------------------
def now_ts():
    return time.time()


def iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(msg):
    print(f"[{iso(now_ts())}] {msg}", flush=True)


def fnum(x, default=0.0):
    try:
        if x is None:
            return default
        return float(x)
    except (TypeError, ValueError):
        return default


def http_get_json(url, retries=2):
    req = urllib.request.Request(url, headers={
        "User-Agent": "memecoin-paper-bot/1.0 (+paper trading, no real money)",
        "Accept": "application/json",
    })
    last_err = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            last_err = e
            time.sleep(10 * (attempt + 1) if e.code == 429 else 1.5 * (attempt + 1))
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as e:
            last_err = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"GET {url} a échoué : {last_err}")


# ----------------------------------------------------------------------------
# État et fichiers
# ----------------------------------------------------------------------------
def new_state():
    return {
        "initial_capital": INITIAL_CAPITAL,
        "cash": INITIAL_CAPITAL,
        "positions": {},
        "seen": [],
        "trades_count": 0,
        "wins": 0,
        "realized_pnl": 0.0,
        "started_at": iso(now_ts()),
        "last_run": None,
        "equity": INITIAL_CAPITAL,
    }


def load_state():
    if not os.path.exists(STATE_PATH):
        return new_state()
    with open(STATE_PATH, encoding="utf-8") as f:
        state = json.load(f)
    base = new_state()
    for k, v in base.items():
        state.setdefault(k, v)
    # Reprise d'un state.json de l'ancien memecoin_bot.py (clés entry/tokens/t/peak/last)
    for addr, p in list(state["positions"].items()):
        if "entry_price" not in p and "entry" in p:
            entry = fnum(p["entry"])
            ts = fnum(p.get("t"), now_ts())
            state["positions"][addr] = {
                "symbol": str(p.get("symbol", "?")), "name": "", "address": addr,
                "pair_address": "", "url": "", "entry_price": entry,
                "fill_price": entry, "qty": fnum(p.get("tokens")),
                "cost_usd": fnum(p.get("cost"), TRADE_SIZE_USD),
                "entry_ts": ts, "entry_time": iso(ts),
                "peak_price": fnum(p.get("peak"), entry),
                "last_price": fnum(p.get("last"), entry),
                "liquidity": 0.0, "missing": 0,
            }
    return state


def save_state(state):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
    os.replace(tmp, STATE_PATH)


def append_csv(path, header, row):
    os.makedirs(DATA_DIR, exist_ok=True)
    new_file = not os.path.exists(path) or os.path.getsize(path) == 0
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(header)
        w.writerow(row)


# ----------------------------------------------------------------------------
# Données DexScreener
# ----------------------------------------------------------------------------
def fetch_best_pairs(addresses):
    """Renvoie {adresse: paire la plus liquide} pour les adresses Solana données."""
    best = {}
    addrs = list(dict.fromkeys(a for a in addresses if a))
    for i in range(0, len(addrs), BATCH_SIZE):
        batch = addrs[i:i + BATCH_SIZE]
        wanted = set(batch)
        try:
            pairs = http_get_json(TOKENS_URL.format(",".join(batch)))
        except RuntimeError as e:
            log(f"Erreur API tokens : {e}")
            continue
        if isinstance(pairs, dict):
            pairs = pairs.get("pairs") or []
        for p in pairs or []:
            if not isinstance(p, dict) or p.get("chainId") != "solana":
                continue
            addr = (p.get("baseToken") or {}).get("address")
            if addr not in wanted:
                continue
            liq = fnum((p.get("liquidity") or {}).get("usd"))
            if addr not in best or liq > fnum((best[addr].get("liquidity") or {}).get("usd")):
                best[addr] = p
    return best


def pair_metrics(p):
    base = p.get("baseToken") or {}
    txns_h1 = (p.get("txns") or {}).get("h1") or {}
    created = p.get("pairCreatedAt")
    return {
        "symbol": str(base.get("symbol") or "?")[:32],
        "name": str(base.get("name") or "")[:64],
        "price": fnum(p.get("priceUsd")),
        "liquidity": fnum((p.get("liquidity") or {}).get("usd")),
        "volume_h1": fnum((p.get("volume") or {}).get("h1")),
        "buys_h1": int(fnum(txns_h1.get("buys"))),
        "sells_h1": int(fnum(txns_h1.get("sells"))),
        "fdv": fnum(p.get("fdv"), default=None) if p.get("fdv") is not None else None,
        "age_h": (now_ts() - fnum(created) / 1000) / 3600 if created else None,
        "url": str(p.get("url") or ""),
        "pair_address": str(p.get("pairAddress") or ""),
    }


def passes_filters(m):
    if m["price"] <= 0:
        return False, "prix nul"
    if m["liquidity"] < MIN_LIQUIDITY_USD:
        return False, "liquidité"
    if m["volume_h1"] < MIN_VOLUME_H1_USD:
        return False, "volume 1h"
    if m["age_h"] is None or not (MIN_AGE_MIN / 60 <= m["age_h"] <= MAX_AGE_H):
        return False, "âge"
    if m["buys_h1"] < MIN_BUYS_H1:
        return False, "achats 1h"
    ratio = m["buys_h1"] / m["sells_h1"] if m["sells_h1"] > 0 else float("inf")
    if ratio < MIN_BUY_SELL_RATIO:
        return False, "ratio achats/ventes"
    if m["fdv"] is None or m["fdv"] > MAX_FDV_USD:
        return False, "FDV"
    return True, "ok"


# ----------------------------------------------------------------------------
# Trading simulé
# ----------------------------------------------------------------------------
def close_position(state, addr, price, reason, ts):
    pos = state["positions"].pop(addr)
    proceeds = pos["qty"] * price * (1 - SELL_COST_PCT / 100)
    pnl = proceeds - pos["cost_usd"]
    pnl_pct = pnl / pos["cost_usd"] * 100 if pos["cost_usd"] else 0.0
    state["cash"] += proceeds
    state["realized_pnl"] += pnl
    state["trades_count"] += 1
    if pnl > 0:
        state["wins"] += 1
    append_csv(TRADES_PATH, TRADES_HEADER, [
        iso(ts), pos["symbol"], addr,
        f"{pos['entry_price']:.10g}", f"{price:.10g}",
        f"{pnl:.2f}", f"{pnl_pct:.2f}", reason,
    ])
    log(f"VENTE {pos['symbol']} @ {price:.8g} | {reason} | PnL {pnl:+.2f}$ ({pnl_pct:+.1f} %)")


def manage_positions(state, ts):
    positions = state["positions"]
    if not positions:
        return
    data = fetch_best_pairs(list(positions.keys()))
    for addr in list(positions.keys()):
        pos = positions[addr]
        p = data.get(addr)
        if p is None:
            pos["missing"] = pos.get("missing", 0) + 1
            held_h = (ts - pos["entry_ts"]) / 3600
            if pos["missing"] >= MAX_MISSING_CYCLES or held_h >= MAX_HOLD_H:
                close_position(state, addr, pos["last_price"], "no_data", ts)
            continue
        m = pair_metrics(p)
        pos["missing"] = 0
        price = m["price"] if m["price"] > 0 else pos["last_price"]
        pos["last_price"] = price
        pos["liquidity"] = m["liquidity"]
        pos["peak_price"] = max(pos.get("peak_price", price), price)

        change = (price / pos["entry_price"] - 1) * 100
        peak_change = (pos["peak_price"] / pos["entry_price"] - 1) * 100
        drop_from_peak = (price / pos["peak_price"] - 1) * 100
        held_h = (ts - pos["entry_ts"]) / 3600

        reason = None
        if m["liquidity"] < EXIT_MIN_LIQUIDITY_USD:
            reason = "low_liquidity"
        elif change <= STOP_LOSS_PCT:
            reason = "stop_loss"
        elif change >= TAKE_PROFIT_PCT:
            reason = "take_profit"
        elif peak_change >= TRAILING_ACTIVATION_PCT and drop_from_peak <= -TRAILING_DROP_PCT:
            reason = "trailing_stop"
        elif held_h >= MAX_HOLD_H:
            reason = "time_exit"
        if reason:
            close_position(state, addr, price, reason, ts)


def scan_and_buy(state, ts):
    slots = MAX_POSITIONS - len(state["positions"])
    if slots <= 0 or state["cash"] < TRADE_SIZE_USD:
        log("Pas de place ou pas assez de cash : pas de scan.")
        return
    try:
        profiles = http_get_json(PROFILES_URL)
    except RuntimeError as e:
        log(f"Erreur API profils : {e}")
        return
    if isinstance(profiles, dict):
        profiles = [profiles]
    seen = set(state["seen"])
    addrs = []
    for prof in profiles or []:
        if not isinstance(prof, dict) or prof.get("chainId") != "solana":
            continue
        a = prof.get("tokenAddress")
        if a and a not in state["positions"] and (ALLOW_REBUY or a not in seen):
            addrs.append(a)
    addrs = list(dict.fromkeys(addrs))
    log(f"{len(addrs)} nouveaux tokens Solana à analyser.")
    if not addrs:
        return

    data = fetch_best_pairs(addrs)
    candidates = []
    for addr, p in data.items():
        m = pair_metrics(p)
        ok, why = passes_filters(m)
        if ok:
            candidates.append((addr, m))
        else:
            log(f"  rejet {m['symbol']} : {why}")
    candidates.sort(key=lambda c: c[1]["volume_h1"], reverse=True)

    for addr, m in candidates:
        if slots <= 0 or state["cash"] < TRADE_SIZE_USD:
            break
        fill = m["price"] * (1 + BUY_COST_PCT / 100)   # prix payé avec frais + slippage
        qty = TRADE_SIZE_USD / fill
        state["cash"] -= TRADE_SIZE_USD
        state["positions"][addr] = {
            "symbol": m["symbol"],
            "name": m["name"],
            "address": addr,
            "pair_address": m["pair_address"],
            "url": m["url"],
            "entry_price": m["price"],      # prix de marché à l'entrée (seuils de sortie)
            "fill_price": fill,
            "qty": qty,
            "cost_usd": TRADE_SIZE_USD,
            "entry_ts": ts,
            "entry_time": iso(ts),
            "peak_price": m["price"],
            "last_price": m["price"],
            "liquidity": m["liquidity"],
            "missing": 0,
        }
        state["seen"].append(addr)
        slots -= 1
        log(f"ACHAT {m['symbol']} @ {m['price']:.8g} | liq {m['liquidity']:.0f}$ "
            f"| vol1h {m['volume_h1']:.0f}$ | FDV {m['fdv']:.0f}$")
    state["seen"] = state["seen"][-MAX_SEEN:]


def portfolio_value(state):
    pos_value = sum(p["qty"] * p["last_price"] for p in state["positions"].values())
    return state["cash"] + pos_value


# ----------------------------------------------------------------------------
# Cycle unique (GitHub Actions) et boucle continue (serveur)
# ----------------------------------------------------------------------------
def finish_tick(state, ts, write_equity):
    equity = portfolio_value(state)
    state["equity"] = round(equity, 2)
    state["last_run"] = iso(ts)
    state["cash"] = round(state["cash"], 6)
    save_state(state)
    if write_equity:
        append_csv(EQUITY_PATH, EQUITY_HEADER,
                   [iso(ts), f"{equity:.2f}", f"{state['cash']:.2f}", len(state["positions"])])
    return equity


def run_once():
    ts = now_ts()
    state = load_state()
    log(f"Début du cycle | cash {state['cash']:.2f}$ | {len(state['positions'])} position(s)")
    manage_positions(state, ts)
    scan_and_buy(state, ts)
    equity = finish_tick(state, ts, write_equity=True)
    log(f"Fin du cycle | valeur {equity:.2f}$ | cash {state['cash']:.2f}$ "
        f"| {len(state['positions'])} position(s)")
    return 0


def acquire_lock():
    """Empêche deux bots de tourner en même temps sur les mêmes fichiers."""
    import fcntl
    os.makedirs(DATA_DIR, exist_ok=True)
    f = open(os.path.join(DATA_DIR, ".lock"), "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("Un autre bot tourne déjà sur ce dossier : arrêt.")
        sys.exit(1)
    return f


def run_loop(duration_s=0):
    """Boucle continue : positions vérifiées toutes les CHECK_EVERY_S secondes,
    scan des nouveaux tokens et point de courbe toutes les SCAN_EVERY_S secondes."""
    import signal
    lock = acquire_lock()  # noqa: F841 (gardé ouvert pendant toute la boucle)
    stop = {"flag": False}

    def _stop(signum, frame):
        stop["flag"] = True
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    state = load_state()
    t0 = now_ts()
    next_scan = 0.0
    log(f"Boucle démarrée | contrôle {CHECK_EVERY_S}s, scan {SCAN_EVERY_S}s "
        f"| cash {state['cash']:.2f}$ | {len(state['positions'])} position(s)")
    while not stop["flag"]:
        ts = now_ts()
        try:
            manage_positions(state, ts)
            is_scan = ts >= next_scan
            if is_scan:
                scan_and_buy(state, ts)
                next_scan = ts + SCAN_EVERY_S
            equity = finish_tick(state, ts, write_equity=is_scan)
            if is_scan:
                log(f"valeur {equity:.2f}$ | cash {state['cash']:.2f}$ "
                    f"| {len(state['positions'])} position(s)")
        except Exception as e:  # le bot ne doit jamais mourir sur une erreur ponctuelle
            log(f"Erreur inattendue : {e!r}")
        if duration_s and now_ts() - t0 >= duration_s:
            break
        end = ts + CHECK_EVERY_S
        while not stop["flag"] and now_ts() < end:
            time.sleep(0.5)
    save_state(state)
    log("Boucle arrêtée, état sauvegardé.")
    return 0


def main(argv):
    if "--loop" in argv:
        duration = 0
        if "--duration" in argv:
            duration = int(argv[argv.index("--duration") + 1])
        return run_loop(duration)
    return run_once()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
