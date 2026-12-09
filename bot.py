import json
import os
import random
import re
import time
from playwright.sync_api import sync_playwright
import requests

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
PINCODE = "411046"
STATE_FILE = "state.json"

PAGE_URL = "https://firstcry.com"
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


def fetch_products_via_browser():
  available_items = {}
  fetch_ok = False

  with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=True,
        args=["--disable-blink-features=AutomationControlled", "--no-sandbox"],
    )
    context = browser.new_context(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        viewport={"width": 1366, "height": 768},
        locale="en-IN",
    )

    # Set Pune 411046 cookies before loading FirstCry
    context.add_cookies([
        {
            "name": "globalPincode",
            "value": PINCODE,
            "domain": ".firstcry.com",
            "path": "/",
        },
        {
            "name": "globalpincodelocality",
            "value": f"{PINCODE}%7CPune%7CMaharashtra",
            "domain": ".firstcry.com",
            "path": "/",
        },
        {
            "name": "_$FCC$_",
            "value": "IN",
            "domain": ".firstcry.com",
            "path": "/",
        },
    ])

    page = context.new_page()
    page.add_init_script(
        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    )

    try:
      # Load the real FirstCry page so Akamai JavaScript challenge completes
      page.goto(PAGE_URL, wait_until="domcontentloaded", timeout=45000)
      page.wait_for_timeout(5000)

      # Fetch pages 1 to 6 from inside the real browser session
      for page_no in range(1, 7):
        api_url = (
            f"{API_URL}?PageNo={page_no}&PageSize=50&SortExpression=newarrivals"
            f"&OnSale=5&SearchString=brand&MasterBrand=113&pcode={PINCODE}&isclub=0"
        )

        raw_text = page.evaluate(
            """async (url) => {
                        const res = await fetch(url, {
                            headers: {
                                'accept': 'application/json, text/javascript, */*; q=0.01',
                                'x-requested-with': 'XMLHttpRequest'
                            }
                        });
                        return await res.text();
                    }""",
            api_url,
        )

        if not raw_text or not raw_text.strip().startswith("{"):
          print(
              f"Page {page_no} non-JSON response (len"
              f" {len(raw_text) if raw_text else 0})"
          )
          break

        outer_data = json.loads(raw_text)
        raw_inner = outer_data.get("ProductResponse", "{}")
        inner_data = (
            json.loads(raw_inner) if isinstance(raw_inner, str) else raw_inner
        )
        products = inner_data.get("Products", [])
        fetch_ok = True

        if not products:
          break

        for item in products:
          pid = str(item.get("PId", "")).strip()
          title = str(item.get("PNm", "")).strip()
          mrp = str(item.get("MRP", "0")).strip()
          price = str(item.get("discprice") or mrp).strip()
          shipping = str(item.get("shippingdate", "")).strip()

          try:
            stock = int(float(item.get("CrntStock", 0)))
          except (ValueError, TypeError):
            stock = 0

          if (
              stock <= 0
              or not shipping
              or "not deliverable" in shipping.lower()
          ):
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

        page.wait_for_timeout(1200)

    except Exception as e:
      print(f"Browser fetch error: {e}")
    finally:
      browser.close()

  return fetch_ok, list(available_items.values())


def run_single_check():
  previous_state = load_state()
  fetch_ok, products = fetch_products_via_browser()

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
