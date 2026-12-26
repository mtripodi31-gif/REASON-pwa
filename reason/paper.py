"""Deterministic Alpaca PAPER execution worker.

Owner cards take precedence over optional deterministic momentum on the paper
account. Live-money hosts and credentials are intentionally unsupported.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .engine import parse
from . import momentum

log = logging.getLogger("reason.paper")
PRIMARY = ("TQQQ", "SQQQ", "UPRO", "SPXU", "UDOW", "SDOW")
BENCHMARKS = ("SPY", "DIA", "QQQ")
# ``done_for_day`` is deliberately not final: Alpaca documents that it can
# become executable again on the next trading day.
FINAL_ORDER_STATES = {"filled", "canceled", "expired", "rejected", "replaced", "calculated"}
PROTOCOL_VERSION = "reason.paper-protocol.v1"


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _price(value: float) -> str:
    places = 2 if value >= 1 else 4
    return f"{round(value, places):.{places}f}"


@dataclass(frozen=True)
class WorkerSettings:
    project: str
    account_id: str
    key: str
    secret: str
    feed: str = "iex"
    execution_enabled: bool = False

    @classmethod
    def env(cls) -> "WorkerSettings":
        project = os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip()
        account = os.environ.get("REASON_ACCOUNT_ID", "").strip()
        if not project or not account:
            raise RuntimeError("GOOGLE_CLOUD_PROJECT and REASON_ACCOUNT_ID are required")
        key = os.environ.get("ALPACA_PAPER_KEY", "").strip()
        secret = os.environ.get("ALPACA_PAPER_SECRET", "").strip()
        if not key or not secret:
            from google.cloud import secretmanager

            client = secretmanager.SecretManagerServiceClient()
            def read(name: str) -> str:
                path = f"projects/{project}/secrets/{name}/versions/latest"
                return client.access_secret_version(request={"name": path}).payload.data.decode().strip()
            key, secret = read("alpaca-paper-key"), read("alpaca-paper-secret")
        return cls(project, account, key, secret,
            os.environ.get("REASON_MARKET_DATA_FEED", "iex").strip() or "iex",
            os.environ.get("REASON_EXECUTION_ENABLED", "false").lower() == "true")


class PaperError(Exception):
    pass


class SubmissionUnknown(PaperError):
    pass


class LeaseLost(PaperError):
    pass


class AlpacaPaper:
    TRADING = "https://paper-api.alpaca.markets"
    DATA = "https://data.alpaca.markets"

    def __init__(self, settings: WorkerSettings):
        self.settings = settings
        self.headers = {
            "APCA-API-KEY-ID": settings.key,
            "APCA-API-SECRET-KEY": settings.secret,
            "Content-Type": "application/json",
        }

    def _request(self, host: str, method: str, path: str, body=None, timeout=12):
        if host not in (self.TRADING, self.DATA) or not path.startswith("/"):
            raise ValueError("Broker destination not permitted")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(host + path, data=data, headers=self.headers, method=method)
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        try:
            with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read()).get("message", "request rejected")
            except Exception:
                detail = "request rejected"
            raise PaperError(f"Alpaca paper HTTP {exc.code}: {detail}") from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise TimeoutError("Alpaca paper request timed out or lost connectivity") from exc

    def snapshot(self):
        account = self._request(self.TRADING, "GET", "/v2/account")
        if account.get("id") != self.settings.account_id:
            raise PaperError("Paper account ID mismatch")
        positions = self._request(self.TRADING, "GET", "/v2/positions")
        orders = self._request(self.TRADING, "GET", "/v2/orders?status=open&limit=500&nested=true")
        return account, positions, orders

    def clock(self):
        return self._request(self.TRADING, "GET", "/v2/clock")

    def asset(self, symbol):
        return self._request(self.TRADING, "GET", "/v2/assets/" + urllib.parse.quote(symbol, safe=""))

    def recent_orders(self):
        return self._request(self.TRADING, "GET", "/v2/orders?status=all&limit=100&nested=true&direction=desc")

    def account_activities(self, *, page_token=None, after=None, page_size=100):
        """Return one ascending page of fill activities.

        Alpaca's activity ID is the pagination token.  The worker owns the
        multi-page loop so it can advance its durable watermark only after a
        complete, bounded read.
        """
        params = {"direction": "asc", "page_size": str(min(max(int(page_size), 1), 100))}
        if page_token:
            params["page_token"] = page_token
        if after:
            params["after"] = after
        return self._request(
            self.TRADING,
            "GET",
            "/v2/account/activities/FILL?" + urllib.parse.urlencode(params),
        )

    def snapshots(self, symbols):
        symbols = list(dict.fromkeys(symbols))[:30]
        if not symbols:
            return {}
        query = urllib.parse.urlencode({"symbols": ",".join(symbols), "feed": self.settings.feed})
        result = self._request(self.DATA, "GET", "/v2/stocks/snapshots?" + query)
        return result.get("snapshots", result)

    def bars(self, symbols, *, timeframe="5Min", start, end, limit=1000, adjustment="all", max_pages=10):
        """Fetch bounded historical OHLCV with explicit feed/adjustment provenance."""
        symbols = list(dict.fromkeys(symbols))[:30]
        if not symbols:
            return {"bars": {}, "feed": self.settings.feed, "adjustment": adjustment}
        collected = {symbol: [] for symbol in symbols}
        token = None
        for _ in range(max_pages):
            params = {"symbols": ",".join(symbols), "timeframe": timeframe, "start": start, "end": end,
                      "limit": str(min(int(limit), 10000)), "adjustment": adjustment, "feed": self.settings.feed,
                      "sort": "asc"}
            if token:
                params["page_token"] = token
            result = self._request(self.DATA, "GET", "/v2/stocks/bars?" + urllib.parse.urlencode(params))
            for symbol, values in (result.get("bars") or {}).items():
                collected.setdefault(symbol, []).extend(values or [])
            token = result.get("next_page_token")
            if not token:
                break
        if token:
            raise PaperError("Historical bar pagination exceeded configured bound")
        return {"bars": collected, "feed": self.settings.feed, "adjustment": adjustment,
                "provider": "alpaca", "consolidated": False, "timeframe": timeframe}

    def calendar(self, start, end):
        query = urllib.parse.urlencode({"start": start, "end": end})
        return self._request(self.TRADING, "GET", "/v2/calendar?" + query)

    def by_client_id(self, client_id):
        query = urllib.parse.urlencode({"client_order_id": client_id})
        try:
            return self._request(self.TRADING, "GET", "/v2/orders:by_client_order_id?" + query)
        except PaperError as exc:
            if "HTTP 404" in str(exc):
                return None
            raise

    def order_by_id(self, order_id):
        try:
            return self._request(
                self.TRADING,
                "GET",
                "/v2/orders/" + urllib.parse.quote(str(order_id), safe="") + "?nested=true",
            )
        except PaperError as exc:
            if "HTTP 404" in str(exc):
                return None
            raise

    def submit(self, payload):
        if not self.settings.execution_enabled:
            raise PaperError("Paper execution is disabled in worker configuration")
        client_id = payload["client_order_id"]
        existing = self.by_client_id(client_id)
        if existing:
            return existing
        try:
            return self._request(self.TRADING, "POST", "/v2/orders", payload, timeout=15)
        except TimeoutError:
            # A timeout is not proof that Alpaca rejected the order. Reconcile by
            # deterministic client ID before allowing any later retry.
            time.sleep(1)
            existing = self.by_client_id(client_id)
            if existing:
                return existing
            raise SubmissionUnknown(f"Unknown submission result for {client_id}") from None

    def cancel(self, order_id):
        if not self.settings.execution_enabled:
            raise PaperError("Paper execution is disabled in worker configuration")
        return self._request(self.TRADING, "DELETE", f"/v2/orders/{order_id}")


def market_evidence(broker: AlpacaPaper, symbols):
    snapshots = broker.snapshots(symbols)
    evidence = []
    retrieved = stamp()
    for symbol in sorted(snapshots):
        item = snapshots[symbol] or {}
        trade, quote = item.get("latestTrade") or {}, item.get("latestQuote") or {}
        minute, daily, previous = item.get("minuteBar") or {}, item.get("dailyBar") or {}, item.get("prevDailyBar") or {}
        times = [value for value in (trade.get("t"), quote.get("t"), minute.get("t")) if value]
        observed = max(times) if times else None
        record = {
            "kind": "alpaca_stock_snapshot", "provider": "alpaca", "feed": broker.settings.feed,
            "consolidated": False, "retrieved_at": retrieved,
            "symbol": symbol, "observed_at": observed, "latest_trade": trade,
            "latest_quote": quote, "minute_bar": minute, "daily_bar": daily,
            "previous_daily_bar": previous,
            "limitations": [f"{broker.settings.feed.upper()} feed is not consolidated US market data"],
        }
        seed = json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)
        record["id"] = "alpaca:" + broker.settings.feed + ":" + symbol + ":" + hashlib.sha256(seed.encode()).hexdigest()[:16]
        evidence.append(record)
    return evidence


def latest_price(item, max_age_seconds=None, now=None):
    """Return a current executable reference, rejecting stale/crossed quotes."""
    now = now or datetime.now(timezone.utc)
    quote = item.get("latest_quote", {})
    bid, ask = quote.get("bp"), quote.get("ap")
    if bid is not None and ask is not None:
        bid, ask = float(bid), float(ask)
        if bid <= 0 or ask <= 0 or ask < bid:
            raise PaperError(f"Invalid or crossed quote for {item.get('symbol', 'symbol')}")
    candidates = (("latest_trade", "p"), ("latest_quote", "ap"), ("minute_bar", "c"))
    for section, key in candidates:
        source = item.get(section, {})
        value, observed = source.get(key), source.get("t")
        if value is None or float(value) <= 0:
            continue
        if max_age_seconds is not None:
            if not observed:
                continue
            try:
                seen = datetime.fromisoformat(str(observed).replace("Z", "+00:00"))
                age = (now - seen.astimezone(timezone.utc)).total_seconds() if seen.tzinfo is not None else max_age_seconds + 1
                if seen.tzinfo is None or age > max_age_seconds or age < -30:
                    continue
            except ValueError:
                continue
        return float(value)
    raise PaperError(f"No usable price for {item.get('symbol', 'symbol')}")


def client_order_id(card_id, symbol, side, role):
    digest = hashlib.sha256(f"{card_id}|{symbol}|{side}|{role}".encode()).hexdigest()[:24]
    return f"reason-{digest}"


class ExecutionWorker:
    """Polls durable state and reconciles one paper plan at a time."""

    def __init__(self, store, broker: AlpacaPaper, owner=None):
        self.store, self.broker = store, broker
        self.owner = owner or uuid.uuid4().hex
        self.lease_generation = None

    def _fence(self):
        if hasattr(self.store,"renew_lease"):
            if self.lease_generation is None or not self.store.renew_lease(self.owner,self.lease_generation,45):
                raise LeaseLost("Worker lease generation was lost before broker write")

    def event(self, kind, message, **details):
        eid = uuid.uuid4().hex
        record = {"id": eid, "at": stamp(), "kind": kind, "message": message, **details}
        self.store.put("events", eid, record)
        return record

    def _record_error(self, message, uncertain=False, **details):
        eid = uuid.uuid4().hex
        record = {"id": eid, "at": stamp(), "component": "paper-worker", "message": message,
                  "order_uncertain": uncertain, **details}
        self.store.put("errors", eid, record)
        if uncertain:
            if hasattr(self.store,"pause_entries"):
                self.store.pause_entries("Order submission uncertain")
            else:
                control = self.store.get("system", "control") or {}
                control.update(entries_paused=True, pause_reason="Order submission uncertain", at=stamp())
                self.store.put("system", "control", control)
        return record

    @staticmethod
    def _walk_orders(orders):
        """Yield top-level and nested orders with inherited REASON ownership."""
        def walk(order, parent=None, owned=False):
            cid = str(order.get("client_order_id") or "")
            is_owned = owned or cid.startswith("reason-")
            yield order, parent, is_owned
            for leg in order.get("legs") or []:
                yield from walk(leg, order, is_owned)
        for order in orders or []:
            yield from walk(order)

    def _activity_pages(self, cursor):
        """Read a bounded activity batch without advancing durable state."""
        page_size, max_pages = 100, 20
        token = cursor.get("last_activity_id")
        after = None if token else cursor.get("bootstrap_after")
        pages = []
        for _ in range(max_pages):
            page = self.broker.account_activities(
                page_token=token, after=after, page_size=page_size
            ) or []
            pages.extend(page)
            if len(page) < page_size:
                return pages
            next_token = str(page[-1].get("id") or "")
            if not next_token or next_token == token:
                raise PaperError("Execution activity pagination did not advance")
            token, after = next_token, None
        raise PaperError("Execution activity pagination exceeded configured bound")

    def _record_activity_fills(self, recent_orders):
        cursor = self.store.get("system", "execution_cursor") or {}
        if not cursor:
            cursor = {
                "bootstrap_after": (datetime.now(timezone.utc) - timedelta(days=7)).isoformat(),
                "last_activity_id": None,
            }
        activities = self._activity_pages(cursor)
        owned_orders = {}
        for order, _parent, owned in self._walk_orders(recent_orders):
            if owned and order.get("id"):
                owned_orders[str(order["id"])] = order
        last_id = cursor.get("last_activity_id")
        for activity in activities:
            activity_id = str(activity.get("id") or "")
            if not activity_id:
                raise PaperError("Execution activity missing pagination ID")
            last_id = activity_id
            broker_order_id = str(activity.get("order_id") or "")
            order = owned_orders.get(broker_order_id)
            if not order and broker_order_id and hasattr(self.broker, "order_by_id"):
                order = self.broker.order_by_id(broker_order_id)
                if order and str(order.get("client_order_id") or "").startswith("reason-"):
                    owned_orders[broker_order_id] = order
                else:
                    order = None
            if not order:
                continue
            cid = str(order.get("client_order_id") or "")
            fill_id = hashlib.sha256(("activity|" + activity_id).encode()).hexdigest()[:32]
            leaves = float(activity.get("leaves_qty") or 0)
            record = {
                "id": fill_id,
                "activity_id": activity_id,
                "at": activity.get("transaction_time") or stamp(),
                "symbol": activity.get("symbol") or order.get("symbol"),
                "side": activity.get("side") or order.get("side"),
                "qty": activity.get("qty"),
                "cumulative_qty": activity.get("cum_qty"),
                "remaining_qty": activity.get("leaves_qty"),
                "price": activity.get("price"),
                "client_order_id": cid,
                "broker_order_id": activity.get("order_id"),
                "partial": leaves > 0,
                "broker_status": "partially_filled" if leaves > 0 else "filled",
            }
            if self.store.create("fills", fill_id, record):
                label = "partially filled" if record["partial"] else "filled"
                self.event(
                    "partial_fill" if record["partial"] else "fill",
                    f"{str(record['side']).upper()} {record['qty']} {record['symbol']} {label}",
                    broker_order_id=record["broker_order_id"],
                    activity_id=activity_id,
                )
            intent = self.store.get("order_intents", cid) if cid else None
            if intent:
                cumulative = float(activity.get("cum_qty") or 0)
                intent.update(
                    filled_qty=max(float(intent.get("filled_qty") or 0), cumulative),
                    remaining_qty=leaves,
                    last_activity_id=activity_id,
                    updated_at=stamp(),
                )
                self.store.put("order_intents", cid, intent)
        # Advance only after every page and write completed. Reprocessing after a
        # crash is harmless because fill documents use the immutable activity ID.
        if last_id:
            self.store.put("system", "execution_cursor", {
                "last_activity_id": last_id,
                "bootstrap_after": cursor.get("bootstrap_after"),
                "updated_at": stamp(),
            })

    def _reconcile_order_intents(self, recent_orders):
        for order, _parent, owned in self._walk_orders(recent_orders):
            cid = str(order.get("client_order_id") or "")
            if not owned or not cid:
                continue
            intent = self.store.get("order_intents", cid)
            if not intent:
                continue
            qty = float(order.get("qty") or intent.get("qty") or 0)
            filled = float(order.get("filled_qty") or 0)
            status = str(order.get("status") or "")
            intent.update(
                broker_order_id=order.get("id") or intent.get("broker_order_id"),
                broker_status=status,
                filled_qty=max(float(intent.get("filled_qty") or 0), filled),
                remaining_qty=max(0.0, qty - filled),
                terminal_partial=status in FINAL_ORDER_STATES and 0 < filled < qty,
                updated_at=stamp(),
            )
            self.store.put("order_intents", cid, intent)
            if status in FINAL_ORDER_STATES and hasattr(self.store, "release_cash_reservation"):
                self.store.release_cash_reservation(cid)

    def _reconcile_fills(self):
        if not hasattr(self.broker,"recent_orders"):return []
        recent = self.broker.recent_orders() or []
        self._reconcile_order_intents(recent)
        if hasattr(self.broker, "account_activities"):
            self._record_activity_fills(recent)
            return recent
        def walk(order,owned=False):
            cid=str(order.get("client_order_id") or "");owned=owned or cid.startswith("reason-")
            if owned and order.get("status") in ("partially_filled","filled") and float(order.get("filled_qty") or 0)>0:
                fill_id=hashlib.sha256(f"{order.get('id') or cid}|{order.get('filled_qty')}|{order.get('filled_avg_price')}".encode()).hexdigest()[:32]
                record={"id":fill_id,"at":order.get("filled_at") or stamp(),"symbol":order.get("symbol"),
                    "side":order.get("side"),"qty":order.get("filled_qty") or order.get("qty"),
                    "price":order.get("filled_avg_price"),"client_order_id":cid,"broker_order_id":order.get("id"),
                    "partial":order.get("status")=="partially_filled","broker_status":order.get("status")}
                if self.store.create("fills",fill_id,record):
                    label="partially filled" if record["partial"] else "filled"
                    self.event("partial_fill" if record["partial"] else "fill",f"{str(record['side']).upper()} {record['qty']} {record['symbol']} {label}",broker_order_id=record['broker_order_id'])
            for leg in order.get("legs") or []:walk(leg,owned)
        for order in recent:
            walk(order)
            if order.get("status") in FINAL_ORDER_STATES and hasattr(self.store,"release_cash_reservation"):
                self.store.release_cash_reservation(str(order.get("client_order_id") or ""))
        return recent

    @staticmethod
    def _exit_prices(order):
        take = stop = None
        for leg in order.get("legs") or []:
            role = leg.get("group_role")
            order_type = leg.get("type") or leg.get("order_type")
            if role == "take_profit" or (order_type == "limit" and leg.get("limit_price") is not None):
                take = leg.get("limit_price")
            if role == "stop_loss" or order_type in ("stop", "stop_limit"):
                stop = leg.get("stop_price")
        return take, stop

    def _pause_for_protection(self, reason):
        if hasattr(self.store, "pause_entries"):
            self.store.pause_entries(reason)
        else:
            control = self.store.get("system", "control") or {}
            control.update(entries_paused=True, pause_reason=reason, at=stamp())
            self.store.put("system", "control", control)

    def _reconcile_partial_entry_protection(self, positions, open_orders, recent_orders=None):
        """Cancel partial brackets and migrate the filled shares to an OCO.

        Alpaca holds bracket exits until the entry is completely filled. A
        partial entry therefore cannot be treated as protected. The migration
        is durable and requires cancel acknowledgement before the OCO write.
        """
        state = self.store.get("system", "protection_migrations") or {"items": {}}
        items = dict(state.get("items") or {})
        open_by_cid = {str(o.get("client_order_id") or ""): o for o in open_orders or []}
        position_qty = {p.get("symbol"): max(0.0, float(p.get("qty") or 0)) for p in positions or []}

        candidates = {}
        for order in list(open_orders or []) + list(recent_orders or []):
            cid = str(order.get("client_order_id") or "")
            if not cid.startswith("reason-") or self._order_role(order) != "entry":
                continue
            candidates.setdefault(cid, order)
        for cid, order in candidates.items():
            filled, total = float(order.get("filled_qty") or 0), float(order.get("qty") or 0)
            status = str(order.get("status") or "")
            if status != "partially_filled" and status not in FINAL_ORDER_STATES:
                continue
            if cid in items and items[cid].get("state")=="cancel_requested" and filled>=total>0:
                self._pause_for_protection("Entry filled during cancel. Verify original bracket.")
                return {"status":"protection-blocked","symbol":order.get("symbol")}
            if not (0 < filled < total):
                continue
            migration = items.get(cid)
            if not migration:
                take, stop = self._exit_prices(order)
                if take is None or stop is None:
                    message = f"Partial {order.get('symbol')} entry has no verifiable bracket exit prices"
                    self._pause_for_protection(message)
                    self._record_error(message, broker_order_id=order.get("id"))
                    return {"status": "protection-blocked", "symbol": order.get("symbol")}
                migration = {
                    "entry_client_order_id": cid,
                    "entry_order_id": order.get("id"),
                    "card_id": (self.store.get("order_intents", cid) or {}).get("card_id", "recovery"),
                    "symbol": order.get("symbol"),
                    "qty": filled,
                    "take": str(take),
                    "stop": str(stop),
                    "state": "cancel_acknowledged" if status in FINAL_ORDER_STATES else "cancel_requested",
                    "created_at": stamp(),
                }
                items[cid] = migration
                self.store.put("system", "protection_migrations", {"items": items, "updated_at": stamp()})
                self._pause_for_protection(f"Protecting partial {order.get('symbol')} fill")
            if migration["state"]=="cancel_requested" and filled > migration["qty"]:
                migration["qty"]=filled
                self.store.put("system","protection_migrations",{"items":items,"updated_at":stamp()})
            if status in FINAL_ORDER_STATES:
                continue
            if migration.get("state") == "cancel_requested":
                # Safe after a crash between durable migration creation and the
                # broker acknowledgement: cancel is idempotently retried while
                # the partial parent remains open.
                self._fence()
                self.broker.cancel(order["id"])
                self.event("partial_entry_cancel", f"Canceled remaining {order.get('symbol')} entry before OCO migration", order_id=order["id"])
                return {"status": "protection-canceling", "symbol": order.get("symbol")}

        for cid, migration in items.items():
            if migration.get("state") == "closed":
                continue
            if migration.get("state") == "complete":
                symbol = migration["symbol"]
                if position_qty.get(symbol, 0.0) <= 0:
                    migration.update(state="closed",closed_at=stamp())
                    self.store.put("system","protection_migrations",{"items":items,"updated_at":stamp()})
                    continue
                protective_cid = migration.get("protective_client_order_id")
                if protective_cid and protective_cid in open_by_cid:
                    continue
                message = f"Protective OCO for partial {symbol} position is no longer visible"
                migration.update(state="protection_lost", updated_at=stamp(), error=message)
                self.store.put("system", "protection_migrations", {"items": items, "updated_at": stamp()})
                self._pause_for_protection(message)
                self._record_error(message, client_order_id=protective_cid)
                return {"status": "protection-blocked", "symbol": symbol}
            if migration.get("state") == "protection_lost":
                return {"status": "protection-blocked", "symbol": migration["symbol"]}
            symbol = migration["symbol"]
            if cid in open_by_cid:
                return {"status": "protection-canceling", "symbol": symbol}
            qty = min(float(migration.get("qty") or 0), position_qty.get(symbol, 0.0))
            if qty <= 0:
                migration.update(state="complete", completed_at=stamp(), reason="position already flat")
                self.store.put("system", "protection_migrations", {"items": items, "updated_at": stamp()})
                continue
            recovery_cid = migration.get("protective_client_order_id") or client_order_id(
                "protect-" + cid, symbol, "sell", "protective"
            )
            visible = open_by_cid.get(recovery_cid)
            if visible:
                migration.update(state="complete", completed_at=stamp(), protective_order_id=visible.get("id"))
                self.store.put("system", "protection_migrations", {"items": items, "updated_at": stamp()})
                self.event("protection_restored", f"Verified OCO protection for {qty:g} {symbol}", order_id=visible.get("id"))
                continue
            payload = {
                "symbol": symbol,
                "qty": str(int(qty) if qty.is_integer() else qty),
                "side": "sell",
                "type": "limit",
                "limit_price": _price(float(migration["take"])),
                "time_in_force": "gtc",
                "extended_hours": False,
                "client_order_id": recovery_cid,
                "position_intent": "sell_to_close",
                "order_class": "oco",
                "take_profit": {"limit_price": _price(float(migration["take"]))},
                "stop_loss": {"stop_price": _price(float(migration["stop"]))},
            }
            migration.update(state="submitting", protective_client_order_id=recovery_cid, updated_at=stamp())
            self.store.put("system", "protection_migrations", {"items": items, "updated_at": stamp()})
            order = self._submit(payload, migration.get("card_id", "recovery"), "protective")
            if order:
                migration.update(state="submitted", protective_order_id=order.get("id"), updated_at=stamp())
                self.store.put("system", "protection_migrations", {"items": items, "updated_at": stamp()})
                return {"status": "protection-submitted", "symbol": symbol}
            return {"status": "protection-blocked", "symbol": symbol}
        return None

    def _order_role(self,order):
        cid=str(order.get("client_order_id") or "")
        intent=self.store.get("order_intents",cid) if cid else None
        if intent and intent.get("role"):return intent["role"]
        if order.get("order_class")=="oco" or order.get("type") in ("stop","stop_limit","trailing_stop"):
            return "protective"
        # Compatibility for entry parents created before role persistence.
        return "entry" if cid.startswith("reason-") else "external"

    def _cancel_reason_orders(self, orders, symbol=None, entries_only=False):
        for order in orders:
            cid = str(order.get("client_order_id") or "")
            if not cid.startswith("reason-") or order.get("status") in FINAL_ORDER_STATES:
                continue
            if symbol and order.get("symbol") != symbol:
                continue
            if entries_only and self._order_role(order)!="entry":
                continue
            if entries_only and float(order.get("filled_qty") or 0):
                if hasattr(self.store,"pause_entries"):
                    self.store.pause_entries("Partial fill requires reconciliation")
                raise PaperError("Partial fill requires protective exit reconciliation")
            self._fence()
            self.broker.cancel(order["id"])
            self.event("cancel", f"Canceled REASON order for {order.get('symbol')}", order_id=order["id"])

    def _submit(self, payload, card_id, role, reserve_amount=0.0, available_cash=0.0):
        intent_id = payload["client_order_id"]
        intent = {"at": stamp(), "status": "submitting", "card_id": card_id, "role": role,
                  "symbol": payload["symbol"], "side": payload["side"], "qty": payload["qty"],
                  "client_order_id": intent_id,"lease_generation":self.lease_generation,
                  "reserved_notional":float(reserve_amount)}
        previous=self.store.get("order_intents",intent_id) or {}
        if previous:
            if previous.get("status")=="acknowledged":
                return {"id":previous.get("broker_order_id"),"status":previous.get("broker_status"),"client_order_id":intent_id}
            # A persisted uncertain/submitting intent is reconciled, never blindly
            # resubmitted across a worker restart.
            existing=self.broker.by_client_id(intent_id)
            if existing:
                previous.update(status="acknowledged",broker_order_id=existing.get("id"),broker_status=existing.get("status"),updated_at=stamp())
                self.store.put("order_intents",intent_id,previous)
                return existing
            if previous.get("status") in ("unknown","submitting"):
                if previous.get("status")=="submitting" and previous.get("lease_generation")!=self.lease_generation:
                    previous.update(status="unknown",error="Prior worker lost its lease before broker acknowledgement",updated_at=stamp())
                    self.store.put("order_intents",intent_id,previous)
                    self._record_error(previous["error"],uncertain=True,client_order_id=intent_id,card_id=card_id)
                return None
        self._fence()
        if reserve_amount and hasattr(self.store,"reserve_cash"):
            if not self.store.reserve_cash(self.owner,self.lease_generation,intent_id,reserve_amount,available_cash):
                self._record_error(f"Cash reservation failed for {intent_id}",client_order_id=intent_id,card_id=card_id)
                return None
        created=self.store.create("order_intents", intent_id, intent)
        if not created:
            return None
        # The reservation transaction and intent write can take time. Fence again
        # at the last possible point before the external side effect.
        self._fence()
        if role == "entry":
            control = self.store.get("system","control") or {}
            if control.get("entries_paused", True) or control.get("close_all") or control.get("generation",0) != self._generation:
                intent.update(status="superseded")
                self.store.put("order_intents", intent_id, intent)
                if hasattr(self.store, "release_cash_reservation"):
                    self.store.release_cash_reservation(intent_id)
                return None
        try:
            order = self.broker.submit(payload)
        except (SubmissionUnknown, TimeoutError, ConnectionError) as exc:
            intent.update(status="unknown", error=str(exc), updated_at=stamp())
            self.store.put("order_intents", intent_id, intent)
            self._record_error(str(exc), uncertain=True, client_order_id=intent_id, card_id=card_id)
            return None
        except PaperError as exc:
            intent.update(status="rejected", error=str(exc), updated_at=stamp())
            self.store.put("order_intents", intent_id, intent)
            self._record_error(str(exc), client_order_id=intent_id, card_id=card_id)
            if hasattr(self.store,"release_cash_reservation"):self.store.release_cash_reservation(intent_id)
            return None
        intent.update(status="acknowledged", broker_order_id=order.get("id"), broker_status=order.get("status"), updated_at=stamp())
        self.store.put("order_intents", intent_id, intent)
        self.event("order", f"{payload['side'].upper()} {payload['qty']} {payload['symbol']} submitted",
                   client_order_id=intent_id, broker_order_id=order.get("id"), card_id=card_id)
        return order

    def _close_all(self, account, positions, orders, control):
        self._cancel_reason_orders(orders)
        evidence = market_evidence(self.broker, [p["symbol"] for p in positions])
        by_symbol = {e["symbol"]: e for e in evidence}
        for position in positions:
            symbol, qty = position["symbol"], float(position["qty"])
            if qty == 0:
                continue
            item = by_symbol.get(symbol)
            if not item:
                self._record_error(f"Close all waiting: no price for {symbol}")
                continue
            ref = latest_price(item, 120)
            side = "sell" if qty > 0 else "buy"
            limit = ref * (0.995 if side == "sell" else 1.005)
            cid = client_order_id("close-all-" + str(control.get("generation", 0)), symbol, side, "close")
            payload = {"symbol": symbol, "qty": str(abs(qty)), "side": side, "type": "limit",
                       "limit_price": _price(limit), "time_in_force": "day", "extended_hours": False,
                       "client_order_id": cid, "position_intent": "sell_to_close" if qty > 0 else "buy_to_close"}
            self._submit(payload, "close-all", "close")
        self.event("control", "Close-all reconciliation submitted")

    def _save_card(self, active):
        if hasattr(self.store, "update_current"):
            self.store.update_current(active)
        else:
            self.store.put("system","active_card",active)

    def _fallback(self, account, positions, orders, control, now):
        if control.get("entries_paused", True) or not self.broker.settings.execution_enabled:
            return {"status": "paused"}
        if positions or orders:
            return {"status": "hold"}
        if now.timestamp() >= getattr(self, "_next_signal", 0):
            self._signal = None
            self._next_signal = now.timestamp() + 300
            self._signal = momentum.signal(self.broker, now)
        if not self._signal:
            return {"status": "missing-data"}
        day, symbol, returns = self._signal
        if day != now.astimezone(momentum.ZoneInfo("America/New_York")).date().isoformat():
            return {"status": "stale"}
        if not symbol:
            return {"status": "cash"}
        cid = client_order_id("math-"+day, symbol, "buy", "entry")
        if self.store.get("order_intents", cid):
            return {"status": "already-attempted"}
        asset = self.broker.asset(symbol)
        if asset.get("class") != "us_equity" or asset.get("status") != "active" or not asset.get("tradable"):
            return {"status": "ineligible"}
        item, = market_evidence(self.broker, [symbol])
        quote = item["latest_quote"]
        ask = latest_price({"latest_quote":quote}, 30)
        bid = float(quote["bp"])
        if not math.isfinite(ask+bid) or ask/bid > 1.003:
            return {"status": "illiquid"}
        limit = float(_price(ask * 1.002))
        cash = float(account["cash"])
        qty = math.floor(min(cash, momentum.WEIGHT * float(account["equity"])) / limit)
        if qty < 1:
            return {"status": "cash"}
        payload = dict(symbol=symbol, qty=str(qty), side="buy", type="limit",
                       limit_price=_price(limit), time_in_force="gtc", extended_hours=False,
                       client_order_id=cid, position_intent="buy_to_open", order_class="bracket",
                       stop_loss={"stop_price":_price(ask * momentum.STOP)},
                       take_profit={"limit_price":_price(ask * momentum.TAKE)})
        self.event("math", "20-session momentum", symbol=symbol, returns=returns)
        result = self._submit(payload, "math-"+day, "entry", qty*limit, cash)
        return {"status": "math-submitted" if result else "blocked"}

    def tick(self):
        if hasattr(self.store, "claim_lease"):
            lease=self.store.claim_lease(self.owner,45)
            if not lease:return {"status":"standby"}
            self.lease_generation=int(lease.get("generation",0)) if isinstance(lease,dict) else 0
        heartbeat = {"at": stamp(), "owner": self.owner, "status": "running",
                     "execution_enabled": self.broker.settings.execution_enabled,
                     "lease_generation":self.lease_generation,"protocol_version":PROTOCOL_VERSION,
                     "build_sha":os.environ.get("REASON_BUILD_SHA","unknown")}
        self.store.put("system", "worker", heartbeat)
        control = self.store.get("system", "control") or {"entries_paused": True, "close_all": False, "generation": 0}
        try:
            account, positions, orders = self.broker.snapshot()
            market_open=bool(self.broker.clock().get("is_open")) if hasattr(self.broker,"clock") else True
            heartbeat.update(momentum_enabled=os.environ.get("REASON_MOMENTUM")=="1",market_open=market_open,at=stamp())
            self.store.put("system","worker",heartbeat)
            if hasattr(self.store,"release_cash_reservation"):
                for order in orders:
                    cid=str(order.get("client_order_id") or "")
                    if cid.startswith("reason-"):self.store.release_cash_reservation(cid)
            self.store.put("system", "paper_snapshot", {
                "at": stamp(), "account": account, "positions": positions, "orders": orders,
                "revision": "", "changing_during_read": False, "pre_submission": True})
            recent_orders = self._reconcile_fills()
            if account.get("id") != self.broker.settings.account_id:
                raise PaperError("Bound paper account changed")
            if control.get("close_all"):
                if not positions and not any(str(o.get("client_order_id") or "").startswith("reason-") for o in orders):
                    control.update(close_all=False, entries_paused=True, liquidation_state="complete", at=stamp())
                    self.store.put("system", "control", control)
                    self.event("control", "Close-all verified flat")
                    return {"status": "close-all-complete"}
                self._close_all(account, positions, orders, control)
                control.update(close_all=True, entries_paused=True, liquidation_state="verifying-flat", at=stamp())
                self.store.put("system", "control", control)
                return {"status": "close-all-pending"}
            protection = self._reconcile_partial_entry_protection(positions, orders, recent_orders)
            if protection:
                return protection
            active = self.store.get("system", "active_card")
            self._generation = control.get("generation", 0)
            enabled = os.environ.get("REASON_MOMENTUM") == "1"
            if not active or active.get("status") == "expired":
                for order in orders:
                    cid = order.get("client_order_id") or ""
                    if not cid.startswith("reason-") or self._order_role(order) != "entry":
                        continue
                    intent = self.store.get("order_intents", cid) or {}
                    if str(intent.get("card_id","")).startswith("math-") and (
                        not enabled or control.get("entries_paused", True) or not market_open or
                        intent["card_id"] != "math-"+datetime.now(momentum.ZoneInfo("America/New_York")).date().isoformat()):
                        if float(order.get("filled_qty") or 0):
                            raise PaperError("Partial entry requires protective exit reconciliation")
                        self._fence()
                        self.broker.cancel(order["id"])
                if enabled and market_open:
                    return self._fallback(account, positions, orders, control, datetime.now(timezone.utc))
                return {"status": "idle"}
            card = active["card"]
            current = datetime.now(timezone.utc)
            expired = current >= parse(card["expires_at"])
            if expired:
                self._cancel_reason_orders(orders, entries_only=True)
                active.update(status="expired", updated_at=stamp())
                self._save_card(active)
                self.event("expiry", f"Trade Card {card['card_id']} expired; exits remain at Alpaca", card_id=card["card_id"])
                return {"status": "expired"}
            if control.get("entries_paused",True):
                self._cancel_reason_orders(orders, entries_only=True)
            desired_entry_ids={client_order_id(card["card_id"],d["symbol"],"buy","entry") for d in card["decisions"]}
            obsolete_all=[o for o in orders if self._order_role(o)=="entry"
                      and str(o.get("client_order_id") or "").startswith("reason-")
                      and str(o.get("client_order_id")) not in desired_entry_ids
                      and o.get("status") not in FINAL_ORDER_STATES]
            partial_obsolete=[o for o in obsolete_all if float(o.get("filled_qty") or 0)>0]
            if partial_obsolete:
                message="Replacement blocked: obsolete entry is partially filled; reconcile position and protective exits"
                if hasattr(self.store,"pause_entries"):self.store.pause_entries(message)
                else:
                    blocked_control=self.store.get("system","control") or {}
                    blocked_control.update(entries_paused=True,pause_reason=message,at=stamp())
                    self.store.put("system","control",blocked_control)
                active.update(status="replacement_blocked",updated_at=stamp(),
                    results=[{"symbol":o.get("symbol"),"status":"partial-fill-reconciliation-required","order_id":o.get("id")} for o in partial_obsolete])
                self._save_card(active);self._record_error(message)
                return {"status":"replacement-blocked","results":active["results"]}
            obsolete=[o for o in obsolete_all if float(o.get("filled_qty") or 0)==0]
            if obsolete:
                for order in obsolete:
                    self._fence();self.broker.cancel(order["id"])
                    self.event("replacement_cancel",f"Canceled obsolete entry for {order.get('symbol')}",order_id=order["id"],card_id=card["card_id"])
                active.update(status="replacement_canceling",updated_at=stamp(),
                    results=[{"symbol":o.get("symbol"),"status":"waiting-for-cancel","order_id":o.get("id")} for o in obsolete])
                self._save_card(active)
                return {"status":"replacement-canceling","results":active["results"]}
            position_map = {p["symbol"]: int(float(p["qty"])) for p in positions}
            evidence = market_evidence(self.broker, [d["symbol"] for d in card["decisions"]])
            prices = {e["symbol"]: e for e in evidence}
            equity = float(account["equity"])
            available_cash = float(account.get("cash") or 0)
            for pending in orders:
                if pending.get("side") == "buy" and pending.get("status") not in FINAL_ORDER_STATES:
                    remaining = max(0, float(pending.get("qty") or 0) - float(pending.get("filled_qty") or 0))
                    limit_price = pending.get("limit_price")
                    if limit_price is None:
                        available_cash = 0
                        break
                    available_cash -= remaining * float(limit_price)
            reservation_capacity=max(0,available_cash)
            open_reason = {o.get("symbol") for o in orders if str(o.get("client_order_id") or "").startswith("reason-")
                           and self._order_role(o) in ("entry","close")}
            results = []
            for decision in card["decisions"]:
                symbol = decision["symbol"]
                item = prices.get(symbol)
                if not item:
                    results.append({"symbol": symbol, "status": "blocked", "reason": "missing price"})
                    continue
                try:
                    ref = latest_price(item, 120)
                    quote = item["latest_quote"]
                    ask = latest_price({"latest_quote":quote}, 60)
                    bid = float(quote.get("bp") or 0)
                    if not 0 < bid <= ask <= bid * 1.005:
                        raise PaperError("Missing or wide quote")
                except PaperError as exc:
                    results.append({"symbol": symbol, "status": "blocked", "reason": str(exc)})
                    continue
                current_qty = position_map.get(symbol, 0)
                target_qty = math.floor(equity * float(decision["target_weight"]) / ref)
                if current_qty < 0 and target_qty > 0:
                    results.append({"symbol": symbol, "status": "blocked", "reason": "close inherited short before opening long"})
                    continue
                delta = target_qty - current_qty
                if delta == 0:
                    results.append({"symbol": symbol, "status": "at-target"})
                    continue
                risk_reducing = (current_qty > 0 and target_qty < current_qty) or (current_qty < 0 and target_qty == 0)
                if control.get("entries_paused") and not risk_reducing:
                    results.append({"symbol": symbol, "status": "paused"})
                    continue
                if not market_open:
                    results.append({"symbol": symbol, "status": "waiting-for-regular-market"})
                    continue
                entry = decision["entry"]
                triggered = entry["kind"] == "immediate" or (entry["kind"] == "above" and ref >= float(entry["price"])) or (entry["kind"] == "below" and ref <= float(entry["price"]))
                if not triggered:
                    results.append({"symbol": symbol, "status": "waiting", "price": ref})
                    continue
                if symbol in open_reason:
                    results.append({"symbol": symbol, "status": "working-order"})
                    continue
                if not risk_reducing and hasattr(self.broker,"asset"):
                    asset=self.broker.asset(symbol)
                    if asset.get("class")!="us_equity" or asset.get("status")!="active" or not asset.get("tradable"):
                        results.append({"symbol":symbol,"status":"blocked","reason":"asset is not an active tradable US equity"})
                        continue
                side = "buy" if delta > 0 else "sell"
                quote = item["latest_quote"]
                raw_limit = quote.get("ap") if side == "buy" else quote.get("bp")
                limit = float(raw_limit or ref) * (1.003 if side == "buy" else .997)
                role = "close" if risk_reducing else "entry"
                cid = client_order_id(card["card_id"], symbol, side, role)
                payload = {"symbol": symbol, "qty": str(abs(delta)), "side": side, "type": "limit",
                           "limit_price": _price(limit), "time_in_force": "day", "extended_hours": False,
                           "client_order_id": cid,
                           "position_intent": ("buy_to_close" if current_qty < 0 else "buy_to_open") if side == "buy" else "sell_to_close"}
                if not risk_reducing and side == "buy":
                    required = abs(delta) * limit
                    if required > max(0, available_cash) + 1e-8:
                        results.append({"symbol": symbol, "status": "blocked", "reason": "insufficient unreserved broker cash"})
                        continue
                    exits = decision.get("exits")
                    if not exits or not float(exits["stop"]) < bid <= ask < float(exits["take"]):
                        results.append({"symbol":symbol,"status":"blocked","reason":"outside bracket"})
                        continue
                    payload.update(time_in_force="gtc", order_class="bracket", take_profit={"limit_price": _price(float(exits["take"]))},
                                   stop_loss={"stop_price": _price(float(exits["stop"]))})
                order = self._submit(payload,card["card_id"],role,
                    reserve_amount=required if not risk_reducing and side=="buy" else 0.0,
                    available_cash=reservation_capacity)
                if order and side == "buy":
                    available_cash -= abs(delta) * limit
                results.append({"symbol": symbol, "status": "submitted" if order else "failed", "client_order_id": cid})
            active.update(status="active", last_evaluated_at=stamp(), results=results)
            self._save_card(active)
            self.store.put("system", "paper_snapshot", {
                "at": stamp(), "account": account, "positions": positions, "orders": orders,
                "revision": active.get("revision", ""), "changing_during_read": False})
            return {"status": "evaluated", "results": results}
        except Exception as exc:
            self._record_error(str(exc))
            heartbeat.update(status="error", message=str(exc), at=stamp())
            self.store.put("system", "worker", heartbeat)
            return {"status": "error"}


def run_forever(interval=10):
    from .cloud import FirestoreStore
    settings = WorkerSettings.env()
    if not settings.execution_enabled:
        raise RuntimeError("REASON_EXECUTION_ENABLED must be true for the paper worker")
    worker = ExecutionWorker(FirestoreStore(settings.project), AlpacaPaper(settings))
    log.warning("REASON paper worker started for bound account; no AI calls are made")
    while True:
        worker.tick()
        time.sleep(interval)


if __name__ == "__main__":
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    run_forever()
