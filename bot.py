import json
import os
import random
import re
import time
import requests

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
PINCODE = "411046"
STATE_FILE = "state.json"

API_URL = "https://firstcry.com"


def load_state():
  if os.path.exists(STATE_FILE):
    try:
      with open(STATE_FILE, "r") as f:
        return json.load(f)
    except Exception:
      return {}
  return {}


def save_state(state):
  with open(STATE_FILE, "w") as f:
    json.dump(state, f, indent=2)


def send_telegram(message):
  token = BOT_TOKEN.strip()
  chat_id = CHAT_ID.strip()
  url = f"https://telegram.org{token}/sendMessage"
  payload = {
      "chat_id": chat_id,
      "text": message,
      "parse_mode": "HTML",
      "disable_web_page_preview": False,
  }
  resp = requests.post(url, json=payload, timeout=15)
  resp.raise_for_status()


def create_session():
  session = requests.Session()
  session.headers.update({
      "accept": "application/json, text/javascript, */*; q=0.01",
      "accept-language": "en-IN,en-GB;q=0.9,en-US;q=0.8,en;q=0.7",
      "referer": (
          "https://firstcry.com"
          "&q=ard-hotwheels&ref2=q_ard_hotwheels&asid=53241"
      ),
      "sec-ch-ua": (
          '"Chromium";v="131", "Not.A/Brand";v="24", "Google Chrome";v="131"'
      ),
      "sec-ch-ua-mobile": "?0",
      "sec-ch-ua-platform": '"Windows"',
      "sec-fetch-dest": "empty",
      "sec-fetch-mode": "cors",
      "sec-fetch-site": "same-origin",
      "user-agent": (
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
      ),
      "x-requested-with": "XMLHttpRequest",
  })
  session.cookies.set("globalPincode", PINCODE, domain=".firstcry.com")
  session.cookies.set(
      "globalpincodelocality",
      f"{PINCODE}%7CPune%7CMaharashtra",
      domain=".firstcry.com",
  )
  session.cookies.set("_$FCC$_", "IN", domain=".firstcry.com")

  # Warm up FirstCry session cookies just like a browser
  try:
    session.get(
        "https://firstcry.com",
        headers={
            "accept": (
                "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
            )
        },
        timeout=15,
    )
  except Exception:
    pass

  return session


def build_product_url(title, pid):
  slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
  return f"https://firstcry.com{slug}/{pid}/product-detail"


def classify_hotwheels(title, mrp):
  t = title.lower()

  if "hot wheels" not in t and "hotwheel" not in t:
    return None

  blocked_keywords = [
      "pack of",
      "2 pack",
      "2-pack",
      "3 pack",
      "3-pack",
      "5 pack",
      "5-pack",
      "8 pack",
      "8-pack",
      "10 pack",
      "10-pack",
      "20 pack",
      "20-pack",
      "bundle of",
      "set of",
      "collector set",
      "track",
      "launcher",
      "playset",
      "play set",
      "garage",
      "monster truck",
      "color reveal",
      "colour reveal",
      "color shifters",
      "colour shifters",
      "mario kart",
      "yoshi bike",
      "bike",
      "racerverse",
      "skate",
      "pull-back",
      "pull back",
      "display case",
      "action",
      "city",
      "stunt",
      "loop",
      "booster",
  ]
  if any(word in t for word in blocked_keywords):
    return None

  try:
    mrp_val = float(mrp)
  except (ValueError, TypeError):
    mrp_val = 0

  if "team transport" in t:
    if mrp_val == 0 or 900 <= mrp_val <= 2000:
      return "TEAM TRANSPORT"
    return None

  if "hauler" in t or "transporter" in t:
    return None

  premium_keywords = [
      "premium",
      "car culture",
      "boulevard",
      "pop culture",
      "fast & furious",
      "fast and furious",
      "real riders",
      "slide street",
      "circuit legends",
      "spettacolare",
      "canyon warriors",
      "modern classics",
      "exotic envy",
      "jay leno",
      "ronin run",
  ]
  if any(word in t for word in premium_keywords) or (450 <= mrp_val <= 850):
    return "PREMIUM"

  if mrp_val == 0 or (100 <= mrp_val <= 260):
    return "MAINLINE"

  return None


def fetch_api_products():
  session = create_session()
  available_items = {}
  fetch_ok = False

  for page_no in range(1, 7):
    params = {
        "PageNo": page_no,
        "PageSize": 50,
        "SortExpression": "newarrivals",
        "OnSale": 5,
        "SearchString": "brand",
        "MasterBrand": 113,
        "pcode": PINCODE,
        "isclub": 0,
    }
    try:
      resp = session.get(API_URL, params=params, timeout=20)
      if resp.status_code != 200 or not resp.text.strip().startswith("{"):
        print(
            f"Page {page_no} blocked/non-JSON (status {resp.status_code},"
            f" len {len(resp.text)})"
        )
        break

      outer_data = resp.json()
      raw_inner = outer_data.get("ProductResponse", "{}")
      inner_data = (
          json.loads(raw_inner) if isinstance(raw_inner, str) else raw_inner
      )
      products = inner_data.get("Products", [])
      fetch_ok = True

      if not products:
        break

      for p in products:
        pid = str(p.get("PId", "")).strip()
        title = str(p.get("PNm", "")).strip()
        mrp = str(p.get("MRP", "0")).strip()
        price = str(p.get("discprice") or mrp).strip()
        shipping = str(p.get("shippingdate", "")).strip()

        try:
          stock = int(float(p.get("CrntStock", 0)))
        except (ValueError, TypeError):
          stock = 0

        if stock <= 0 or not shipping or "not deliverable" in shipping.lower():
          continue

        category = classify_hotwheels(title, mrp)
        if not category:
          continue

        available_items[pid] = {
            "id": pid,
            "category": category,
            "name": title,
            "price": price,
            "mrp": mrp,
            "qty": stock,
            "delivery": shipping,
            "url": build_product_url(title, pid),
        }

      time.sleep(random.uniform(1.0, 2.0))

    except Exception as e:
      print(f"Error on page {page_no}: {e}")
      break

  return fetch_ok, list(available_items.values())


def run_single_check():
  previous_state = load_state()
  fetch_ok, products = fetch_api_products()

  # Protect state.json: if FirstCry blocked/failed this check, do NOT wipe previous_state!
  if not fetch_ok or len(products) == 0:
    print(
        f"Skipping state update (fetch_ok={fetch_ok}, items={len(products)})"
        " to prevent duplicate alerts."
    )
    return

  print(f"Found {len(products)} IN-STOCK Hot Wheels items for {PINCODE}")
  current_state = {}

  for item in products:
    pid = str(item["id"])
    qty = int(item["qty"])

    if qty <= 0:
      continue

    current_state[pid] = qty

    was_in_stock = previous_state.get(pid, 0) > 0
    if not was_in_stock:
      msg = (
          f"🟢 <b>BACK IN STOCK [{item['category']}]</b>\n"
          f"{item['name']}\n"
          f"₹{item['price']} (MRP ₹{item['mrp']}) · {qty} available\n"
          f"✅ Delivers to {PINCODE} · {item['delivery']}\n"
          f"{item['url']}"
      )
      send_telegram(msg)
      time.sleep(0.5)

  save_state(current_state)


if __name__ == "__main__":
  for cycle in range(1, 3):
    print(f"--- Starting check {cycle}/2 ---")
    run_single_check()
    if cycle < 2:
      sleep_seconds = random.randint(175, 185)
      print(f"Waiting {sleep_seconds}s (~3 mins) before next check...")
      time.sleep(sleep_seconds)
