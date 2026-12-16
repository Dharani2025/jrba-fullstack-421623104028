"""Single source of truth for opening hours and prices. The browser never computes prices."""
OPEN_HOUR, CLOSE_HOUR = 6, 22      # open 6 AM to 10 PM; last slot starts at 21:00
PEAK_START = 18                    # 6 PM onwards is "evening" (peak) price
MAX_HOURS_PER_BOOKING = 4

def hour_rate(court, hour):
    return court["peak_price"] if hour >= PEAK_START else court["offpeak_price"]

def make_quote(court, hours):
    lines = [{"hour": h, "label": hour_label(h), "peak": h >= PEAK_START,
              "price": hour_rate(court, h)} for h in sorted(hours)]
    return {"court_id": court["id"], "court": court["name"], "lines": lines,
            "total": sum(l["price"] for l in lines)}

def hour_label(h):
    f = lambda x: f"{(x - 1) % 12 + 1} {'AM' if x < 12 else 'PM'}"
    return f"{f(h)} - {f(h + 1)}"
