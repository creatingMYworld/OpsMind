"""Demo traffic for a local OpsMind (DATA_SOURCE=local). Fills every view.

    python scripts/demo_data.py [port]

1. Backfills 3 hours of normal CogniKart traffic (requests, checkouts,
   heartbeats, a few 404s) so charts, cost and history have data.
2. Keeps sending live traffic every 2 s. Every 10 minutes it runs a
   3-minute payments outage (5xx + slow responses cascading through
   orders and gateway) so Incidents, Insights, alerts and the
   Optimization Center have something real to show.

Synthetic data for local demos only; it never touches Google Cloud.
"""
import datetime as dt
import json
import random
import sys
import time
import urllib.request
import uuid

PORT = sys.argv[1] if len(sys.argv) > 1 else "8000"
URL = f"http://localhost:{PORT}/internal/ingest"
SVC = {"gateway": "cognikart-gateway", "catalog": "cognikart-catalog",
       "orders": "cognikart-orders", "payments": "cognikart-payments"}
OUTAGE_EVERY_S, OUTAGE_LEN_S = 600, 180


def iso(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat().replace("+00:00", "Z")


def req(t, svc, route, status, ms, trace, **extra):
    sev = "ERROR" if status >= 500 else "WARNING" if status >= 400 else "INFO"
    e = {"time": iso(t), "severity": sev, "service": SVC[svc], "event": "http.request.completed",
         "route": route, "httpStatus": status, "latencyMs": ms, "message": f"{route} {status}",
         "logging.googleapis.com/trace": trace, "requestId": uuid.uuid4().hex[:12]}
    e.update(extra)
    return e


def browse(t):
    tr = "projects/demo/traces/" + uuid.uuid4().hex
    st = 404 if random.random() < 0.04 else 200
    return [req(t, "catalog", "/products", st, random.randint(30, 140), tr,
                errorCode="NOT_FOUND" if st == 404 else None),
            req(t, "gateway", "/api/products", st, random.randint(50, 220), tr)]


def checkout(t, outage):
    tr = "projects/demo/traces/" + uuid.uuid4().hex
    cart = random.choice([799, 1299, 1899, 2499, 3499])
    out = [{"time": iso(t), "severity": "INFO", "service": SVC["orders"], "event": "checkout.started",
            "cartValueInr": cart, "logging.googleapis.com/trace": tr, "message": "checkout started"},
           req(t, "catalog", "/stock/reserve", 200, random.randint(20, 90), tr)]
    fail = outage and random.random() < 0.7
    if fail:
        tries = random.randint(2, 3)
        for _ in range(tries):
            out.append(req(t, "payments", "/payments/authorize", 503, random.randint(2500, 6000), tr,
                           errorCode="PAYMENT_PROVIDER_TIMEOUT", errorClass="UpstreamTimeout"))
        out.append(req(t, "orders", "/orders", 502, random.randint(6000, 9000), tr,
                       errorCode="DEPENDENCY_FAILED", dependency=SVC["payments"], retryCount=tries - 1))
        out.append(req(t, "gateway", "/api/orders", 502, random.randint(6000, 9500), tr,
                       errorCode="UPSTREAM_ERROR", dependency=SVC["orders"]))
        out.append({"time": iso(t), "severity": "ERROR", "service": SVC["orders"], "event": "checkout.failed",
                    "cartValueInr": cart, "failureReason": "payment_timeout",
                    "logging.googleapis.com/trace": tr, "message": "checkout failed"})
    else:
        out.append(req(t, "payments", "/payments/authorize", 200, random.randint(120, 400), tr))
        out.append(req(t, "orders", "/orders", 201, random.randint(200, 600), tr))
        out.append(req(t, "gateway", "/api/orders", 201, random.randint(250, 700), tr))
        out.append({"time": iso(t), "severity": "INFO", "service": SVC["orders"], "event": "checkout.confirmed",
                    "cartValueInr": cart, "logging.googleapis.com/trace": tr, "message": "checkout confirmed"})
    return out


def heartbeats(t, outage):
    return [{"time": iso(t), "severity": "INFO", "service": s, "event": "service.heartbeat",
             "cpuPct": round(random.uniform(35, 70) if outage and k == "payments" else random.uniform(4, 18), 1),
             "rssMb": random.randint(110, 160), "inflight": random.randint(1, 4),
             "instanceId": s + "-1", "message": "heartbeat"} for k, s in SVC.items()]


def second(t, outage):
    out = []
    for _ in range(random.choice([0, 1, 1, 2])):
        out += browse(t)
    if random.random() < 0.25:
        out += checkout(t, outage)
    return out


def send(entries):
    for i in range(0, len(entries), 2000):
        r = urllib.request.Request(URL, data=json.dumps({"entries": entries[i:i + 2000]}).encode(),
                                   headers={"content-type": "application/json"})
        urllib.request.urlopen(r, timeout=30).read()


def main():
    now = time.time()
    print(f"Backfilling 3 hours into {URL} ...")
    batch = []
    for s in range(3 * 3600, 0, -1):
        t = now - s
        batch += second(t, False)
        if s % 30 == 0:
            batch += heartbeats(t, False)
    send(batch)
    print(f"Sent {len(batch)} historical entries. Streaming live (Ctrl+C to stop).")
    start, last_hb = time.time(), 0.0
    while True:
        t = time.time()
        outage = 60 <= (t - start) % OUTAGE_EVERY_S < 60 + OUTAGE_LEN_S  # 1 min in, then every 10 min
        live = second(t, outage) + second(t - 1, outage)
        if t - last_hb >= 30:
            live += heartbeats(t, outage)
            last_hb = t
        send(live)
        print(("OUTAGE " if outage else "normal ") + f"{len(live)} entries", end="\r")
        time.sleep(2)


if __name__ == "__main__":
    main()
