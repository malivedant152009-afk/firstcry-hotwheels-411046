import json
import os
import random
import re
import time
from bs4 import BeautifulSoup
import requests

BOT_TOKEN = os.environ["9076427630:AAFCMhTtDeXtE8GVcafq79q6WGGLyTcHp08"]
CHAT_ID = os.environ["8820650668"]
PINCODE = "411046"
STATE_FILE = "state.json"

SEARCH_URLS = [
    "https://firstcry.com",
    "https://firstcry.com",
    "https://firstcry.com",
    "https://firstcry.com",
]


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
  url = f"https://telegram.org{BOT_TOKEN}/sendMessage"
  payload = {
      "chat_id": CHAT_ID,
      "text": message,
      "parse_mode": "HTML",
      "disable_web_page_preview": False,
  }
  resp = requests.post(url, json=payload, timeout=15)
  resp.raise_for_status()


def create_session():
  session = requests.Session()
  session.headers.update({
      "User-Agent": (
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
      ),
      "Accept-Language": "en-IN,en;q=0.9",
      "Referer": "https://firstcry.com",
  })
  for cookie_name in ["pcode", "pincode", "fc_pcode"]:
    session.cookies.set(cookie_name, PINCODE, domain=".firstcry.com")
  return session


def classify_hotwheels(title, mrp):
  t = title.lower()

  # Must be Hot Wheels
  if "hot wheels" not in t and "hotwheels" not in t:
    return None

  # Exclude multi-packs, tracks, monster trucks, playsets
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
      "track",
      "launcher",
      "playset",
      "play set",
      "garage",
      "monster truck",
      "color reveal",
      "colour reveal",
      "mario kart",
      "racerverse",
      "skate",
      "pull-back",
      "pull back",
      "display case",
      "action drivers",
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

  # 1. Team Transport (~₹1,399 - ₹1,499)
  if "team transport" in t:
    if mrp_val == 0 or 900 <= mrp_val <= 2000:
      return "TEAM TRANSPORT"
    return None

  # Block generic non-Team-Transport haulers/transporters
  if "hauler" in t or "transporter" in t:
    return None

  # 2. Premium series (~₹549)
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

  # 3. Mainline (~₹179)
  if mrp_val == 0 or (100 <= mrp_val <= 260):
    return "MAINLINE"

  return None


def verify_pincode_stock(session, product_url, pid):
  try:
    resp = session.get(product_url, timeout=15)
    if resp.status_code != 200:
      return False, 0, ""

    page_text = resp.text.lower()

    # Block out-of-stock or non-deliverable items for 411046
    blocked_phrases = [
        "out of stock",
        "currently unavailable",
        "notify me",
        "sold out",
        f"not deliverable to {PINCODE}",
        "not serviceable",
        "cannot be delivered",
    ]
    if any(phrase in page_text for phrase in blocked_phrases):
      return False, 0, ""

    if "add to cart" not in page_text and "buy now" not in page_text:
      return False, 0, ""

    qty_match = re.search(
        r"(\d+)\s*(?:left|available|in stock)", page_text
    )
    qty = int(qty_match.group(1)) if qty_match else 1
    if qty <= 0:
      return False, 0, ""

    soup = BeautifulSoup(resp.text, "html.parser")
    full_text = soup.get_text(" ", strip=True)
    del_match = re.search(
        r"(Get it by [A-Za-z]+,\s*[A-Za-z]+\s*\d+)", full_text, re.I
    )
    delivery = del_match.group(1) if del_match else f"Deliverable to {PINCODE}"

    return True, qty, delivery

  except Exception as e:
    print(f"Error verifying product {pid}: {e}")
    return False, 0, ""


def fetch_available_cars():
  session = create_session()
  available_items = {}

  for url in SEARCH_URLS:
    try:
      resp = session.get(url, timeout=20)
      if resp.status_code != 200:
        continue

      soup = BeautifulSoup(resp.text, "html.parser")
      cards = soup.select("[data-pid], .list_block")

      for card in cards:
        card_text = card.get_text(" ", strip=True).lower()

        if (
            "out of stock" in card_text
            or "notify me" in card_text
            or "sold out" in card_text
        ):
          continue

        pid = card.get("data-pid")
        link_tag = card.select_one("a[href*='firstcry.com']") or card.select_one(
            "a"
        )
        if not link_tag:
          continue

        href = link_tag.get("href", "")
        if href.startswith("/"):
          href = "https://firstcry.com" + href
        clean_url = href.split("?")[0]

        if not pid:
          m = re.search(r"/(\d+)(?:/product-detail|$)", clean_url)
          pid = m.group(1) if m else None
        if not pid or pid in available_items:
          continue

        title = (
            link_tag.get("title") or link_tag.get_text(strip=True) or ""
        ).strip()
        if not title:
          continue

        prices = re.findall(r"₹\s*(\d+(?:\.\d+)?)", card.get_text(" "))
        price = prices[0] if len(prices) >= 1 else "179"
        mrp = prices[1] if len(prices) >= 2 else price

        category = classify_hotwheels(title, mrp)
        if not category:
          continue

        is_available, qty, delivery = verify_pincode_stock(
            session, clean_url, pid
        )
        if not is_available or qty <= 0:
          continue

        available_items[pid] = {
            "id": pid,
            "category": category,
            "name": title,
            "price": price,
            "mrp": mrp,
            "qty": qty,
            "delivery": delivery,
            "url": clean_url,
        }

    except Exception as e:
      print(f"Error scanning {url}: {e}")

  return list(available_items.values())


def run_single_check():
  previous_state = load_state()
  current_state = {}
  products = fetch_available_cars()

  print(f"Found {len(products)} IN-STOCK Hot Wheels items for {PINCODE}")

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

  save_state(current_state)


if __name__ == "__main__":
  # Runs 2 checks spaced ~3 minutes apart inside each 6-minute GitHub Actions cycle
  for cycle in range(1, 3):
    print(f"--- Starting check {cycle}/2 ---")
    run_single_check()
    if cycle < 2:
      sleep_seconds = random.randint(175, 185)
      print(f"Waiting {sleep_seconds}s (~3 mins) before next check...")
      time.sleep(sleep_seconds)
