"""
Synthetic data generator for CafeHub, a FICTIONAL corporate-cafeteria
food-ordering app. All names, numbers and behaviours are simulated.

How the simulation works (one pass per calendar day):

1. Build the static world: clients -> cafeterias -> vendors -> menu items,
   and ~15k users who sign up in waves as new clients are onboarded.
2. For every day, decide which users open the app. Each active user gets one
   or more sessions in meal slots (breakfast / lunch / snacks / dinner).
3. Each session walks down the funnel
       app_open -> menu_view -> add_to_cart -> checkout_start -> order_placed
   with step probabilities that depend on the context (rush hour, platform,
   experiment variant, app version, payment method ...).
4. Sessions that reach checkout create an order row (completed / cancelled /
   payment_failed). Every step also writes an event row.
5. At the end of the day each user may churn (stop using the app). The churn
   risk depends on acquisition channel, first-order wait time and how fast the
   user placed their first order. This is what creates the retention patterns.

Planted patterns (the analysis notebooks must DISCOVER these):
  * lunch rush (12:45-13:30): add_to_cart conversion drops, wait time ~2x
  * web converts worse than the apps at checkout -> order_placed
  * retention: first wait > 20 min hurts; cafeteria_qr / referral beat
    hr_onboarding_email; first order within 3 days of signup helps a lot
  * A/B test exp_preorder_lunch (6 Apr - 3 May): +conversion with novelty
    decay, lower lunch wait, flat AOV, slightly higher cancellations
  * incident: iOS 4.2.0 (18 May) breaks UPI payments; 4.2.1 fixes it (25 May)
    red herring: one small vendor offboarded the same week
  * dirty data: a few duplicated events, missing ratings

Run:  python -m src.generate_data
"""
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from src import config

rng = np.random.default_rng(config.SEED)

# ---------------------------------------------------------------------------
# 1. Static world
# ---------------------------------------------------------------------------
N_DAYS = (config.END_DATE - config.START_DATE).days + 1

CLIENTS = pd.DataFrame([
    # id, fictional name, industry, city, employees, onboarded, has_dinner
    (1, "Nimbus Softworks",     "IT Services",   "Bengaluru", 4200, "2026-01-05", True),
    (2, "Orbitra Analytics",    "Analytics",     "Bengaluru", 2100, "2026-01-05", False),
    (3, "Deccan FinServe",      "BFSI",          "Hyderabad", 2600, "2026-01-12", False),
    (4, "Sahyadri Motors",      "Manufacturing", "Pune",      3100, "2026-01-19", True),
    (5, "Pinkcity Retail Tech", "E-commerce",    "Jaipur",    1500, "2026-02-02", False),
    (6, "Aravali Health",       "Healthcare",    "Gurugram",  1800, "2026-02-23", False),
    (7, "Cobalt Consulting",    "Consulting",    "Gurugram",  1400, "2026-03-23", False),
    (8, "Kaveri Cloudworks",    "IT Services",   "Pune",      2000, "2026-04-27", False),
], columns=["client_id", "client_name", "industry", "city", "employee_count",
            "onboarded_date", "has_dinner"])
CLIENTS["onboarded_date"] = pd.to_datetime(CLIENTS["onboarded_date"]).dt.date

# 12 cafeterias: the two biggest clients have 2 each, client 4 has 2
CAFE_CLIENT = [1, 1, 2, 3, 4, 4, 5, 6, 7, 8, 1, 3]
CAFETERIAS = pd.DataFrame({
    "cafeteria_id": np.arange(1, 13),
    "client_id": CAFE_CLIENT,
})
CAFETERIAS["city"] = CAFETERIAS["client_id"].map(CLIENTS.set_index("client_id")["city"])
CAFETERIAS["floor_capacity"] = rng.choice([250, 300, 400, 500, 600], size=12)
CAFETERIAS["num_vendors"] = 5

CUISINES = ["North Indian", "South Indian", "Chinese", "Healthy Bowls", "Beverages", "Snacks"]
# price range (INR) and typical prep time (minutes) by cuisine
CUISINE_PRICE = {"North Indian": (120, 300), "South Indian": (60, 180), "Chinese": (100, 250),
                 "Healthy Bowls": (180, 350), "Beverages": (40, 120), "Snacks": (40, 150)}
CUISINE_PREP = {"North Indian": 10, "South Indian": 8, "Chinese": 9,
                "Healthy Bowls": 7, "Beverages": 4, "Snacks": 5}
ITEM_WORDS = {
    "North Indian": ["Paneer Butter Masala", "Dal Makhani", "Rajma Chawal", "Chole Kulche", "Veg Thali",
                     "Chicken Curry Rice", "Aloo Paratha", "Butter Chicken Bowl", "Kadhi Chawal", "Egg Curry"],
    "South Indian": ["Masala Dosa", "Idli Sambar", "Medu Vada", "Curd Rice", "Lemon Rice",
                     "Rava Dosa", "Uttapam", "Pongal", "Bisi Bele Bath", "Mini Meals"],
    "Chinese": ["Veg Hakka Noodles", "Chilli Paneer", "Fried Rice", "Manchurian Gravy", "Schezwan Noodles",
                "Chilli Chicken", "Veg Momos", "Chicken Momos", "Spring Rolls", "Triple Rice"],
    "Healthy Bowls": ["Quinoa Bowl", "Grilled Chicken Salad", "Paneer Tikka Bowl", "Millet Khichdi", "Sprouts Salad",
                      "Burrito Bowl", "Greek Salad", "Tofu Stir Fry", "Oats Upma", "Fruit Bowl"],
    "Beverages": ["Filter Coffee", "Masala Chai", "Cold Coffee", "Fresh Lime Soda", "Buttermilk",
                  "Mango Lassi", "Green Tea", "Hot Chocolate", "Watermelon Juice", "Iced Tea"],
    "Snacks": ["Samosa", "Vada Pav", "Veg Sandwich", "Pav Bhaji", "Bhel Puri",
               "Paneer Puff", "Kachori", "Dhokla", "Poha", "Corn Chaat"],
}
NON_VEG_WORDS = ("Chicken", "Egg")

vendor_rows, item_rows = [], []
vid, iid = 0, 0
for cafe_id in CAFETERIAS["cafeteria_id"]:
    # every cafeteria gets 5 distinct cuisines
    cuisines = rng.choice(CUISINES, size=5, replace=False)
    for k, cuisine in enumerate(cuisines):
        vid += 1
        vendor_rows.append((vid, cafe_id, f"{cuisine} Counter {chr(65 + k)}{cafe_id}", cuisine,
                            CUISINE_PREP[cuisine] + int(rng.integers(-1, 3))))
        lo, hi = CUISINE_PRICE[cuisine]
        for name in ITEM_WORDS[cuisine]:
            iid += 1
            price = round(float(rng.uniform(lo, hi)) / 5) * 5   # round to Rs 5
            category = "Beverage" if cuisine == "Beverages" else ("Snack" if cuisine == "Snacks" else "Meal")
            item_rows.append((iid, vid, name, category, price,
                              not any(w in name for w in NON_VEG_WORDS)))

VENDORS = pd.DataFrame(vendor_rows, columns=["vendor_id", "cafeteria_id", "vendor_name",
                                             "cuisine", "avg_prep_time_min"])
VENDORS["is_active"] = True
VENDORS["offboarded_date"] = pd.NaT
MENU = pd.DataFrame(item_rows, columns=["item_id", "vendor_id", "item_name", "category",
                                        "price_inr", "is_veg"])

# Red herring: the beverage/snack vendor (small, low-ticket) at cafeteria 3
# is offboarded in the incident week.
_small = VENDORS[(VENDORS.cafeteria_id == 3) & VENDORS.cuisine.isin(["Beverages", "Snacks"])]
if _small.empty:
    _small = VENDORS[VENDORS.cafeteria_id == 3]
OFFBOARD_VENDOR = int(_small.vendor_id.iloc[0])
VENDORS.loc[VENDORS.vendor_id == OFFBOARD_VENDOR, ["is_active", "offboarded_date"]] = [
    False, pd.Timestamp(config.VENDOR_OFFBOARD_DATE)]

# vendor popularity weights inside each cafeteria (some counters are busier)
VENDORS["popularity"] = rng.gamma(4, 1, len(VENDORS))
VENDORS.loc[VENDORS.vendor_id == OFFBOARD_VENDOR, "popularity"] = 0.9   # a small vendor
VENDOR_PRICE_MEAN = MENU.groupby("vendor_id")["price_inr"].mean()

# ---------------------------------------------------------------------------
# 2. Users (staggered signups as clients onboard)
# ---------------------------------------------------------------------------
adoption = CLIENTS["employee_count"] / CLIENTS["employee_count"].sum()
users_per_client = np.round(adoption * config.TARGET_USERS).astype(int).values

u_client, u_signup = [], []
for (cid, onboard), n in zip(CLIENTS[["client_id", "onboarded_date"]].values, users_per_client):
    start_off = (onboard - config.START_DATE).days
    # 70% sign up in an onboarding wave (exponential, mean 14 days),
    # 30% trickle in uniformly afterwards (new joiners, word of mouth)
    wave = rng.random(n) < 0.70
    days = np.where(wave, rng.exponential(14, n), rng.uniform(0, N_DAYS - start_off, n))
    days = start_off + days
    keep = days < N_DAYS
    u_client.append(np.full(keep.sum(), cid))
    u_signup.append(days[keep])

u_client = np.concatenate(u_client)
signup_day_float = np.concatenate(u_signup)
N_USERS = len(u_client)
order_idx = np.argsort(signup_day_float, kind="stable")     # user_id grows with signup time
u_client = u_client[order_idx]
signup_day = np.floor(signup_day_float[order_idx]).astype(int)

# signup time of day: 07:00 - 12:00 (people sign up in the morning at work)
signup_minute = rng.integers(7 * 60, 12 * 60, N_USERS)

# cafeteria: pick one of the client's cafeterias
cafes_by_client = CAFETERIAS.groupby("client_id")["cafeteria_id"].apply(list).to_dict()
u_cafe = np.array([rng.choice(cafes_by_client[c]) for c in u_client])

u_platform = rng.choice(["android", "ios", "web"], N_USERS, p=[0.47, 0.38, 0.15])
u_channel = rng.choice(["hr_onboarding_email", "cafeteria_qr", "referral", "organic"],
                       N_USERS, p=[0.40, 0.28, 0.17, 0.15])
u_dept = rng.choice(["Engineering", "Sales", "Operations", "HR", "Finance", "Product", "Support"],
                    N_USERS, p=[0.34, 0.12, 0.16, 0.06, 0.09, 0.08, 0.15])
u_pay = rng.choice(["upi", "wallet", "meal_card", "card"], N_USERS, p=[0.55, 0.13, 0.22, 0.10])
u_has_dinner = CLIENTS.set_index("client_id").loc[u_client, "has_dinner"].values

# latent engagement: drives how often a user shows up (unobserved in the data)
z = rng.normal(0, 1, N_USERS)
p_first = np.clip(0.40 * np.exp(0.50 * z), 0.05, 0.95)   # daily open prob before first order
p_active = np.clip(0.40 * np.exp(0.35 * z), 0.05, 0.95)  # daily open prob after first order

# app update lag (days) for the iOS releases
lag_bad = rng.geometric(0.45, N_USERS) - 1
lag_fix = rng.geometric(0.45, N_USERS) - 1
lag_android = rng.geometric(0.15, N_USERS) - 1

# experiment variant decided up-front (only used if the user is exposed)
exp_variant = np.where(rng.random(N_USERS) < 0.5, "control", "treatment")

# churn hazard multipliers by acquisition channel
CHANNEL_HAZARD = {"hr_onboarding_email": 1.35, "organic": 1.0, "cafeteria_qr": 0.72, "referral": 0.70}
ch_haz = np.vectorize(CHANNEL_HAZARD.get)(u_channel)

# ---------------------------------------------------------------------------
# 3. Daily simulation
# ---------------------------------------------------------------------------
SLOTS = ["breakfast", "lunch", "snacks", "dinner"]
SLOT_PROB = {"breakfast": 0.20, "lunch": 0.85, "snacks": 0.26, "dinner": 0.25}
SLOT_WINDOW = {"breakfast": (8 * 60, 10 * 60 + 30), "lunch": (12 * 60, 14 * 60 + 30),
               "snacks": (16 * 60, 18 * 60), "dinner": (19 * 60 + 30, 21 * 60 + 30)}
SLOT_WAIT_MULT = {"breakfast": 0.85, "lunch": 1.10, "snacks": 0.80, "dinner": 0.90}

# user state
churned = np.zeros(N_USERS, bool)
first_order_day = np.full(N_USERS, -1)
first_wait = np.full(N_USERS, np.nan)
assigned_ts = np.full(N_USERS, None, dtype=object)

D_BAD = (config.IOS_BAD_RELEASE - config.START_DATE).days
D_FIX = (config.IOS_FIX_RELEASE - config.START_DATE).days
D_ANDROID = 56   # android 4.1.3 rolls out from 2 Mar
D_EXP0 = (config.EXPERIMENT_START - config.START_DATE).days
D_EXP1 = (config.EXPERIMENT_END - config.START_DATE).days
D_OFFBOARD = (config.VENDOR_OFFBOARD_DATE - config.START_DATE).days

vendors_by_cafe = {c: g for c, g in VENDORS.groupby("cafeteria_id")}

ev_chunks, ord_chunks = [], []
session_counter = 0


def app_version(platform, users, d):
    """Return the app version string for each session."""
    v = np.empty(len(users), dtype=object)
    is_and, is_ios, is_web = platform == "android", platform == "ios", platform == "web"
    v[is_web] = "web"
    v[is_and] = np.where(d >= D_ANDROID + lag_android[users[is_and]], "4.1.3", "4.0.5")
    ios_u = users[is_ios]
    iv = np.full(len(ios_u), "4.1.0", dtype=object)
    iv[d >= D_BAD + lag_bad[ios_u]] = "4.2.0"
    iv[d >= D_FIX + lag_fix[ios_u]] = "4.2.1"
    v[is_ios] = iv
    return v


for d in range(N_DAYS):
    day = config.START_DATE + timedelta(days=d)
    weekday = day.weekday() < 5
    day_mult = 0.10 if day in config.HOLIDAYS else (1.0 if weekday else 0.12)
    in_exp = D_EXP0 <= d <= D_EXP1
    exp_week = (d - D_EXP0) // 7 if in_exp else -1

    # ---- who opens the app today? ------------------------------------------
    alive = (signup_day <= d) & ~churned
    has_ordered = first_order_day >= 0
    p_open = np.where(has_ordered, p_active, p_first) * day_mult
    active_users = np.flatnonzero(alive & (rng.random(N_USERS) < p_open))
    if len(active_users) == 0:
        continue

    # ---- sessions per slot ---------------------------------------------------
    s_user, s_slot = [], []
    for slot in SLOTS:
        p = SLOT_PROB[slot]
        ok = active_users if slot != "dinner" else active_users[u_has_dinner[active_users]]
        pick = ok[rng.random(len(ok)) < p]
        s_user.append(pick)
        s_slot.append(np.full(len(pick), slot, dtype=object))
    s_user = np.concatenate(s_user)
    s_slot = np.concatenate(s_slot)
    # users who were "active" but drew no slot get one lunch session
    missing = np.setdiff1d(active_users, s_user)
    s_user = np.concatenate([s_user, missing])
    s_slot = np.concatenate([s_slot, np.full(len(missing), "lunch", dtype=object)])
    n = len(s_user)

    # ---- session start time (minutes after midnight) -------------------------
    minute = np.zeros(n)
    for slot in SLOTS:
        m = s_slot == slot
        lo, hi = SLOT_WINDOW[slot]
        if slot == "lunch":
            # 45% of lunch sessions fall inside the 45-minute rush
            rush = rng.random(m.sum()) < 0.45
            t_rush = rng.uniform(config.LUNCH_RUSH_START_MIN, config.LUNCH_RUSH_END_MIN, m.sum())
            # outside the rush: 12:00-12:45 or 13:30-14:30 (105 min total)
            t_off = rng.uniform(0, 105, m.sum())
            t_off = np.where(t_off < 45, lo + t_off, config.LUNCH_RUSH_END_MIN + (t_off - 45))
            minute[m] = np.where(rush, t_rush, t_off)
        else:
            minute[m] = rng.uniform(lo, hi, m.sum())
    minute += rng.random(n) / 60  # seconds jitter

    # drop sessions that would happen before the user signed up today
    ok = ~((signup_day[s_user] == d) & (minute < signup_minute[s_user]))
    s_user, s_slot, minute = s_user[ok], s_slot[ok], minute[ok]
    n = len(s_user)

    is_rush = (s_slot == "lunch") & (minute >= config.LUNCH_RUSH_START_MIN) & (minute < config.LUNCH_RUSH_END_MIN)
    plat = u_platform[s_user]
    ver = app_version(plat, s_user, d)
    pay = u_pay[s_user]
    cafe = u_cafe[s_user]
    t0 = np.array([datetime(day.year, day.month, day.day) + timedelta(minutes=float(x)) for x in minute])

    session_ids = np.arange(session_counter + 1, session_counter + n + 1)
    session_counter += n

    # ---- experiment exposure --------------------------------------------------
    variant = np.full(n, None, dtype=object)
    if in_exp:
        eligible = signup_day[s_user] < D_EXP0
        variant[eligible] = exp_variant[s_user[eligible]]
        # first exposure = assignment time
        for u, t in zip(s_user[eligible], t0[eligible]):
            if assigned_ts[u] is None or t < assigned_ts[u]:
                assigned_ts[u] = t
    treat_lunch = (variant == "treatment") & (s_slot == "lunch")

    # ---- vendor choice --------------------------------------------------------
    vendor = np.zeros(n, int)
    lost_vendor = np.zeros(n, bool)
    for c in np.unique(cafe):
        m = cafe == c
        g = vendors_by_cafe[c]
        w = g["popularity"].values / g["popularity"].sum()
        vendor[m] = rng.choice(g["vendor_id"].values, m.sum(), p=w)
    if d >= D_OFFBOARD:
        # sessions that wanted the offboarded vendor pick another counter;
        # a share of them do not find a substitute (small, real loss)
        m = vendor == OFFBOARD_VENDOR
        lost_vendor[m] = True
        g = vendors_by_cafe[int(VENDORS.loc[VENDORS.vendor_id == OFFBOARD_VENDOR, "cafeteria_id"].iloc[0])]
        g = g[g.vendor_id != OFFBOARD_VENDOR]
        vendor[m] = rng.choice(g["vendor_id"].values, m.sum(), p=g["popularity"].values / g["popularity"].sum())

    # ---- funnel ----------------------------------------------------------------
    p_menu = np.full(n, 0.92)
    p_cart = np.full(n, 0.68)
    p_cart[s_slot == "breakfast"] = 0.70
    p_cart[is_rush] = 0.42                   # PLANTED: high displayed waits in rush
    if in_exp:
        novelty = [0.065, 0.045, 0.035, 0.035][exp_week]
        p_cart[treat_lunch] += novelty       # PLANTED: pre-order lifts lunch conversion
    p_cart[lost_vendor] *= 0.75              # PLANTED (red herring): vendor gone
    p_checkout = np.full(n, 0.85)
    p_success = np.where(plat == "web", 0.87, 0.93)   # PLANTED: web gap
    p_fail = np.full(n, 0.03)
    bad = (plat == "ios") & (ver == "4.2.0") & (pay == "upi")   # PLANTED: incident
    p_success[bad] = 0.12
    p_fail[bad] = 0.83

    r = rng.random((n, 4))
    reach_menu = r[:, 0] < p_menu
    reach_cart = reach_menu & (r[:, 1] < p_cart)
    reach_co = reach_cart & (r[:, 2] < p_checkout)
    placed = reach_co & (r[:, 3] < p_success)
    pay_failed = reach_co & ~placed & (r[:, 3] < p_success + p_fail)

    # pre-order choice (treatment lunch sessions that reached the cart)
    preorder = treat_lunch & reach_cart & (rng.random(n) < np.where(is_rush, 0.55, 0.40))

    # ---- event timestamps -------------------------------------------------------
    sec = lambda lo, hi: pd.to_timedelta(rng.uniform(lo, hi, n), unit="s").to_numpy()
    t0n = t0.astype("datetime64[ns]")
    t_menu = t0n + sec(3, 20)
    t_cart = t_menu + sec(30, 240)
    t_pre = t_cart + sec(10, 60)
    t_co = np.where(preorder, t_pre, t_cart) + sec(20, 120)
    t_end = t_co + sec(10, 60)

    meta = dict(platform=plat, app_version=ver, meal_slot=s_slot)
    steps = [("app_open", np.ones(n, bool), t0n), ("menu_view", reach_menu, t_menu),
             ("add_to_cart", reach_cart, t_cart), ("preorder_slot_selected", preorder, t_pre),
             ("checkout_start", reach_co, t_co), ("order_placed", placed, t_end),
             ("payment_failed", pay_failed, t_end)]
    for name, mask, ts in steps:
        ev_chunks.append(pd.DataFrame({
            "user_id": s_user[mask] + 1, "session_id": session_ids[mask], "event_ts": ts[mask],
            "event_name": name, **{k: v[mask] for k, v in meta.items()}}))

    # ---- orders (successful + payment failed attempts) --------------------------
    om = placed | pay_failed
    k = om.sum()
    if k:
        o_user, o_vendor, o_slot = s_user[om], vendor[om], s_slot[om]
        o_pre, o_rush, o_placed = preorder[om], is_rush[om], placed[om]
        items_count = rng.choice([1, 2, 3], k, p=[0.55, 0.33, 0.12])
        prep = VENDORS.set_index("vendor_id").loc[o_vendor, "avg_prep_time_min"].values
        slot_mult = np.vectorize(SLOT_WAIT_MULT.get)(o_slot)
        wait = prep * slot_mult * rng.lognormal(0, 0.30, k)
        wait = np.where(o_rush, wait * 2.1, wait)                 # PLANTED: rush wait ~2x
        wait = np.where(o_pre, rng.lognormal(np.log(4.5), 0.35, k), wait)   # pre-order: ready on arrival
        cancel = rng.random(k) < np.where(o_pre, 0.075, 0.03)     # PLANTED: pre-orders cancel more
        status = np.where(~o_placed, "payment_failed", np.where(cancel, "cancelled", "completed"))
        completed = status == "completed"
        rated = completed & (rng.random(k) < 0.55)
        rating = np.clip(np.round(4.5 - 0.07 * (wait - 10) + rng.normal(0, 0.75, k)), 1, 5)
        ord_chunks.append(pd.DataFrame({
            "user_id": o_user + 1, "vendor_id": o_vendor, "cafeteria_id": cafe[om],
            "placed_ts": t_end[om], "meal_slot": o_slot,
            "order_type": np.where(o_pre, "pre_order", "order_now"),
            "items_count": items_count, "payment_method": pay[om], "status": status,
            "wait_time_min": np.where(completed, np.round(wait, 1), np.nan),
            "rating": np.where(rated, rating, np.nan),
        }))

        # record first completed order (for the retention mechanics)
        comp_users = o_user[completed]
        comp_wait = wait[completed]
        new = first_order_day[comp_users] < 0
        # if a user completes 2 orders on their first day, keep the earliest one
        seen = set()
        for u, w in zip(comp_users[new], comp_wait[new]):
            if u not in seen:
                seen.add(u)
                first_order_day[u] = d
                first_wait[u] = w

    # ---- churn at the end of the day ------------------------------------------
    alive = (signup_day <= d) & ~churned
    ordered = first_order_day >= 0
    tenure = d - first_order_day          # days since the first completed order
    days_to_first = first_order_day - signup_day
    wait_f = np.where(first_wait > 20, 1.75, np.where(first_wait > 10, 1.12, 1.0))
    act_f = np.where(days_to_first <= 3, 0.55, np.where(days_to_first <= 7, 1.30, 1.60))   # PLANTED: aha moment
    hazard = 0.017 * ch_haz * wait_f * act_f * np.exp(-0.35 * z) * np.where(tenure < 14, 1.6, 1.0)
    hazard = np.where(ordered, hazard, 0.035)   # never-ordered users give up faster
    churned |= alive & (rng.random(N_USERS) < hazard)

    if d % 14 == 0:
        print(f"  simulated {day}  ({len(s_user):,} sessions today)")

# ---------------------------------------------------------------------------
# 4. Assemble tables
# ---------------------------------------------------------------------------
print("Assembling tables ...")
events = pd.concat(ev_chunks, ignore_index=True)
events = events.sort_values(["event_ts", "session_id"], kind="stable").reset_index(drop=True)

# DIRTY DATA: duplicate ~0.25% of events (same content, new event_id),
# as if the client SDK retried a request.
dup = events.sample(frac=0.0025, random_state=config.SEED)
events = pd.concat([events, dup]).sort_values(["event_ts", "session_id"], kind="stable").reset_index(drop=True)
events.insert(0, "event_id", np.arange(1, len(events) + 1))

orders = pd.concat(ord_chunks, ignore_index=True).sort_values("placed_ts", kind="stable").reset_index(drop=True)
orders.insert(0, "order_id", np.arange(1, len(orders) + 1))

# order items: pick items from the order's vendor menu
items_by_vendor = MENU.groupby("vendor_id")[["item_id", "price_inr"]].apply(lambda g: g.values).to_dict()
oi_order = np.repeat(orders["order_id"].values, orders["items_count"].values)
oi_vendor = np.repeat(orders["vendor_id"].values, orders["items_count"].values)
oi_item = np.zeros(len(oi_order), int)
oi_price = np.zeros(len(oi_order))
for v in np.unique(oi_vendor):
    m = oi_vendor == v
    arr = items_by_vendor[v]
    pick = rng.integers(0, len(arr), m.sum())
    oi_item[m] = arr[pick, 0]
    oi_price[m] = arr[pick, 1]
oi_qty = rng.choice([1, 2], len(oi_order), p=[0.9, 0.1])
order_items = pd.DataFrame({"order_item_id": np.arange(1, len(oi_order) + 1), "order_id": oi_order,
                            "item_id": oi_item, "qty": oi_qty, "unit_price": oi_price})

gross = (order_items["qty"] * order_items["unit_price"]).groupby(order_items["order_id"]).sum()
orders["gross_amount"] = orders["order_id"].map(gross).round(2)
has_disc = rng.random(len(orders)) < 0.25
orders["discount_amount"] = np.where(has_disc, np.round(orders["gross_amount"] * rng.uniform(0.10, 0.20, len(orders))), 0.0)
orders["net_amount"] = (orders["gross_amount"] - orders["discount_amount"]).round(2)
orders = orders[["order_id", "user_id", "vendor_id", "cafeteria_id", "placed_ts", "meal_slot", "order_type",
                 "items_count", "gross_amount", "discount_amount", "net_amount", "payment_method", "status",
                 "wait_time_min", "rating"]]
orders["rating"] = orders["rating"].astype("Int64")   # 1-5 stars, blank when not rated

users = pd.DataFrame({
    "user_id": np.arange(1, N_USERS + 1),
    "client_id": u_client,
    "cafeteria_id": u_cafe,
    "signup_ts": [datetime.combine(config.START_DATE, datetime.min.time()) + timedelta(days=int(dd), minutes=int(mm))
                  for dd, mm in zip(signup_day, signup_minute)],
    "platform": u_platform,
    "acquisition_channel": u_channel,
    "department": u_dept,
})

exposed = np.flatnonzero(assigned_ts != None)  # noqa: E711
assignments = pd.DataFrame({
    "user_id": exposed + 1,
    "experiment_id": config.EXPERIMENT_ID,
    "variant": exp_variant[exposed],
    "assigned_ts": list(assigned_ts[exposed]),
}).sort_values("assigned_ts").reset_index(drop=True)

clients = CLIENTS.drop(columns=["has_dinner"])
vendors = VENDORS.drop(columns=["popularity"])

# ---------------------------------------------------------------------------
# 5. Save
# ---------------------------------------------------------------------------
config.DATA_RAW.mkdir(parents=True, exist_ok=True)
tables = {"clients": clients, "cafeterias": CAFETERIAS, "vendors": vendors, "menu_items": MENU,
          "users": users, "events": events, "orders": orders, "order_items": order_items,
          "experiment_assignments": assignments}
for name, df in tables.items():
    big = name in ("events", "orders", "order_items")
    path = config.DATA_RAW / (f"{name}.csv.gz" if big else f"{name}.csv")
    df.to_csv(path, index=False, compression="gzip" if big else None)
    print(f"  {name:<24}{len(df):>12,} rows  ->  {path.name}")
print("Done.")
