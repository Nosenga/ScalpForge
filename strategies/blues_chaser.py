"""
Blues Chaser: keeps a basket of random-direction market orders, closes each one
as soon as it is target_profit in profit, and replaces it.

Orders go through utils.mt5_connector -> scalpforge.mt5_link, so the ScalpForge
risk guard applies to every order (DEMO accounts only, TRADING_ENABLED, kill
switch, MAX_LOT, MAX_POSITIONS, one position per symbol per tag, stop loss
required, daily loss and spread limits).

UNITS: target_profit_pips and risk_per_stop_pips are PRICE distances (the
original maths compared raw prices). On XAUUSD 0.5 = 50 cents of gold price,
100.0 = 100 dollars of gold price, i.e. about $100 per 0.01 lot.

Run from the ScalpForge folder:  .venv\\Scripts\\python.exe -m strategies.blues_chaser
"""

import random
import time

from utils import mt5_connector


class BluesChaserEngine:
    def __init__(self,
                 symbol="XAUUSD",
                 max_basket_size=5,
                 target_profit_pips=0.5,
                 risk_per_stop_pips=100.0,
                 volume=0.01,
                 tag="BluesChaser",
                 retry_seconds=5.0,
                 connector=mt5_connector,
                 logger=None,
                 broker_tp=True):

        self.symbol = symbol
        self.max_basket_size = max_basket_size
        self.target_profit = target_profit_pips    # price distance (see UNITS above)
        self.stop_distance = risk_per_stop_pips    # price distance, sent to MT5 as the real SL
        self.volume = volume                       # lots per order
        self.tag = tag                             # MT5 order comment, to find our positions again
        self.retry_seconds = retry_seconds         # pause after a refused order
        self.connector = connector
        self.logger = logger                       # logger(kind, message, **extra); None = print
        # broker_tp: the take-profit is placed on the MT5 order, so the broker closes the win at that
        # price (a limit fill: no exit slippage, no 0.25 s loop delay). False = close at market (old way).
        self.broker_tp = broker_tp
        self.basket = []                           # active trades, each with its MT5 ticket
        self._paused_until = 0.0
        self.adopt_open_positions()

    def log(self, message, kind="info", **extra):
        if self.logger is not None:                # ScalpForge dashboard activity log
            self.logger(kind, f"Blues Chaser: {message}", **extra)
        else:
            print(f"[SCALP_FORGE_V2] {message}")

    # ------------------------------------------------------------------ prices
    def get_market_price(self):
        """Live tick from MT5: {'bid': ..., 'ask': ..., 'time': ...}."""
        return self.connector.get_tick(self.symbol)

    @staticmethod
    def trade_pnl(trade, price):
        """Price distance in profit if closed now (BUY closes at bid, SELL at ask)."""
        if trade['direction'] == 'BUY':
            return price['bid'] - trade['entry_price']
        return trade['entry_price'] - price['ask']

    # --------------------------------------------------------------- positions
    def adopt_open_positions(self):
        """After a restart, take back our positions that are still open in MT5."""
        for p in self.connector.open_positions(self.symbol, self.tag):
            if not any(t['ticket'] == p['ticket'] for t in self.basket):
                self.basket.append(self._trade(p['ticket'], p['action'], p['entry'], p['lots'], p.get('sl')))
                self.log(f"ADOPTED {p['action']} | TICKET: {p['ticket']} @ {p['entry']}")

    def sync_with_broker(self):
        """Drop trades MT5 already closed (broker stop loss hit, or closed by hand)."""
        live = {p['ticket'] for p in self.connector.open_positions(self.symbol, self.tag)}
        for trade in self.basket[:]:
            if trade['ticket'] not in live:
                self.basket.remove(trade)
                self.log(f"GONE {trade['direction']} | TICKET: {trade['ticket']} | closed in MT5 "
                         f"({'take profit, ' if self.broker_tp else ''}stop loss or manual)")

    @staticmethod
    def _trade(ticket, direction, entry_price, volume, sl):
        return {'id': ticket, 'ticket': ticket, 'direction': direction, 'entry_price': entry_price,
                'volume': volume, 'sl': sl, 'status': 'OPEN', 'sl_hit': False}

    def open_position(self):
        """Random-direction market order. Returns the trade, or None if MT5 / the risk guard refused."""
        if time.monotonic() < self._paused_until:
            return None
        # "Shotgun Entry": Random direction to catch noise
        direction = 'BUY' if random.random() > 0.5 else 'SELL'

        res = self.connector.send_order(self.symbol, direction, self.volume,
                                        sl_distance=self.stop_distance,
                                        tp_distance=self.target_profit if self.broker_tp else None,
                                        comment=self.tag)
        if not res.get('success'):
            self.log(f"REFUSED {direction} | {res.get('reason')} | retry in {self.retry_seconds:.0f}s",
                     kind="refused", reason=res.get('reason'))
            self._paused_until = time.monotonic() + self.retry_seconds
            return None

        trade = self._trade(res['ticket'], direction, res['price'], res.get('lots', self.volume), res.get('sl'))
        self.basket.append(trade)
        self.log(f"OPENED {direction} {trade['volume']} {self.symbol} | TICKET: {trade['ticket']} "
                 f"@ {trade['entry_price']} | SL {trade['sl']}", kind="order", job=self.tag, ticket=trade['ticket'])
        return trade

    def close_position(self, trade, reason=""):
        """Close this trade's MT5 ticket. Returns True once it is closed."""
        ok = self.connector.close_position(trade['ticket'], comment=f"{self.tag} close")
        if not ok:
            still_open = any(p['ticket'] == trade['ticket']
                             for p in self.connector.open_positions(self.symbol, self.tag))
            if still_open:
                self.log(f"CLOSE FAILED {trade['direction']} | TICKET: {trade['ticket']} | will retry", kind="error")
                return False
            reason = f"{reason} (already closed in MT5)"
        if trade in self.basket:
            self.basket.remove(trade)
        self.log(f"CLOSED {trade['direction']} | TICKET: {trade['ticket']} | REASON: {reason}")
        return True

    # ------------------------------------------------------------------ logic
    def manage_basket(self, price):
        """price: tick dict from get_market_price()."""
        self.sync_with_broker()

        # --- STEP 1: THE "BLUES" CHECK (MICRO-PROFIT HARVEST) ---
        # With broker_tp, MT5 closes winners itself at the target; sync_with_broker() above has already
        # dropped them and STEP 3 replaces them. Closing at market here would only add slippage.
        for trade in ([] if self.broker_tp else self.basket[:]):
            if self.trade_pnl(trade, price) >= self.target_profit:
                if self.close_position(trade, reason="IN THE BLUES - GRABBED CASH"):
                    self.open_position()  # IMMEDIATE REPLENISHMENT
                return  # Skip further checks for this tick to prevent double processing

        # --- STEP 2: THE "ROT" CHECK (LOSS MITIGATION) ---
        # Backup only: the same stop is already on the order in MT5.
        for trade in self.basket[:]:
            if self.trade_pnl(trade, price) < -self.stop_distance:
                if self.close_position(trade, reason="STOP LOSS HIT - TAKING THE L"):
                    self.open_position()  # IMMEDIATE REPLENISHMENT

        # --- STEP 3: BASKET REPLENISHMENT ---
        # Stops at the first refusal (risk guard, closed market...) instead of looping forever.
        while len(self.basket) < self.max_basket_size:
            if self.open_position() is None:
                break


# --- MAIN EXECUTION LOOP ---
if __name__ == "__main__":
    # CONFIG: Adjust these for your pair/spread (price distances, see UNITS above)
    bot = BluesChaserEngine(
        symbol="XAUUSD",
        max_basket_size=5,
        target_profit_pips=0.5,   # Micro skim: $0.50 of gold price
        risk_per_stop_pips=100.0, # Wide stop: $100 of gold price (~$100 per 0.01 lot)
        volume=0.01,
    )

    print("--- SCALP FORGE V2: BLUES CHASER ACTIVE (Ctrl+C to stop; open trades keep their MT5 stop) ---")

    try:
        while True:
            try:
                bot.manage_basket(bot.get_market_price())
            except RuntimeError as e:  # MT5 not connected, no price, etc.
                bot.log(f"MT5 ERROR: {e}")
                time.sleep(5)
            time.sleep(0.1)
    except KeyboardInterrupt:
        print(f"Stopped. {len(bot.basket)} trade(s) left open in MT5 with their stop loss.")
