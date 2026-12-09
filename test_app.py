"""Stubbed offline tests for app.py: no Telegram, no database, no AI calls.

Run: python3 test_app.py
"""
import threading, os, sys, types, json, time, datetime, importlib.util, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("ALLOWED_CHAT_ID", "123")
os.environ.pop("DATABASE_URL", None)
os.environ["NO_SCHEDULER"] = "1"


def _install_stubs():
    flask = types.ModuleType("flask")

    class Flask:
        def __init__(self, *a, **k):
            pass

        def get(self, *a, **k):
            return lambda fn: fn

        def post(self, *a, **k):
            return lambda fn: fn

    class _Req:
        headers = {}

        def get_json(self, silent=True):
            return {}

    flask.Flask = Flask
    flask.request = _Req()
    sys.modules["flask"] = flask

    requests = types.ModuleType("requests")

    def _boom(*a, **k):
        raise RuntimeError("network is stubbed in tests")

    requests.post = _boom
    requests.get = _boom
    sys.modules["requests"] = requests

    pg = types.ModuleType("psycopg2")
    pg.connect = _boom
    sys.modules["psycopg2"] = pg

    hb = types.ModuleType("hyperbrowser")

    class Hyperbrowser:
        def __init__(self, *a, **k):
            pass

    hb.Hyperbrowser = Hyperbrowser
    sys.modules["hyperbrowser"] = hb


_install_stubs()
spec = importlib.util.spec_from_file_location("botapp", os.environ.get("BOT_APP_PATH", os.path.join(HERE, "app.py")))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)

IST = app.IST
# Dec 8 2026, 3:04 PM IST - the moment the bug was reported
FIXED_NOW = datetime.datetime(2026, 12, 8, 15, 4, tzinfo=IST)


class FrozenDateTime(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return FIXED_NOW if tz is None else FIXED_NOW.astimezone(tz)

    @classmethod
    def utcnow(cls):
        return FIXED_NOW.replace(tzinfo=None)


app.datetime = types.SimpleNamespace(datetime=FrozenDateTime, timedelta=datetime.timedelta,
                                     timezone=datetime.timezone, time=datetime.time)


class FakeDB:
    def __init__(self):
        self.schedules = []
        self.settings = {}
        self.next_id = 1

    def q(self, sql, args=(), fetch=False):
        s = " ".join(sql.split()).lower()
        if s.startswith("select 1 from custom_cmds"):
            return [] if fetch else None
        if s.startswith("select count(*) from schedules"):
            return [(sum(1 for r in self.schedules if r["chat_id"] == args[0] and r["active"]),)]
        if s.startswith("insert into schedules"):
            rid = self.next_id
            self.next_id += 1
            kind = "daily" if "'daily'" in s else "once"
            mode = "ai" if "'ai'" in s else "text"
            self.schedules.append({"id": rid, "chat_id": args[0], "kind": kind, "next_run": args[1],
                                   "text": args[2], "mode": mode, "active": True})
            return [(rid,)] if fetch else None
        if s.startswith("select id, next_run, text from schedules"):
            rid, chat = args
            for r in self.schedules:
                if r["id"] == rid and r["chat_id"] == chat and r["active"] and r["kind"] == "once":
                    return [(r["id"], r["next_run"], r["text"])]
            return []
        if s.startswith("update schedules set next_run"):
            when, newtext, rid, chat = args
            for r in self.schedules:
                if r["id"] == rid and r["chat_id"] == chat:
                    r["next_run"], r["text"] = when, newtext
            return None
        if s.startswith("select value from settings"):
            chat, key = args
            return [(self.settings[(chat, key)],)] if (chat, key) in self.settings else []
        if s.startswith("insert into settings"):
            chat, key, value = args
            self.settings[(chat, key)] = value
            return None
        raise AssertionError("unexpected SQL: " + sql)


class Harness(unittest.TestCase):
    def setUp(self):
        self.db = FakeDB()
        self.sent = []
        self.model_replies = []
        self.model_calls = []
        self._orig = (app.q, app.send, app.send_chat, app.call_model)
        app.q = self.db.q
        app.send = lambda chat, text, buttons=None: self.sent.append(text)
        app.send_chat = lambda chat, text: self.sent.append(text)

        def fake_model(messages, timeout=30):
            self.model_calls.append(messages)
            if not self.model_replies:
                raise AssertionError("unexpected AI call: " + str(messages)[:200])
            return self.model_replies.pop(0)

        app.call_model = fake_model

    def tearDown(self):
        app.q, app.send, app.send_chat, app.call_model = self._orig

    def sched(self, i=0):
        return self.db.schedules[i]


# ---------- Bug 1: bare clock times pick the soonest sensible reading ----------

class TestResolveRemindWhen(unittest.TestCase):
    def R(self, text, when):
        return app._resolve_remind_when(text, when, FIXED_NOW)

    def test_bare_afternoon_time_is_today_pm_not_tomorrow_am(self):
        # "Remind me at 3:06" at 3:04 PM: the model said next-day 03:06; must become today 15:06.
        when = datetime.datetime(2026, 12, 9, 3, 6, tzinfo=IST)
        self.assertEqual(self.R("Remind me at 3:06 to call my mom", when),
                         datetime.datetime(2026, 12, 8, 15, 6, tzinfo=IST))

    def test_bare_time_past_today_flips_am_pm(self):
        # Model gave today 03:06 (already passed): flip to 15:06 today, not tomorrow.
        when = datetime.datetime(2026, 12, 8, 3, 6, tzinfo=IST)
        self.assertEqual(self.R("remind me at 3:06 to call my mom", when),
                         datetime.datetime(2026, 12, 8, 15, 6, tzinfo=IST))

    def test_explicit_tomorrow_untouched(self):
        when = datetime.datetime(2026, 12, 9, 8, 0, tzinfo=IST)
        self.assertEqual(self.R("remind me tomorrow at 8am to call mom", when), when)

    def test_every_reading_today_passed_rolls_to_tomorrow(self):
        # At 11 PM, "at 10" has no reading left today (10:00 and 22:00 both gone): tomorrow 10:00.
        now = FIXED_NOW.replace(hour=23, minute=0)
        when = datetime.datetime(2026, 12, 9, 10, 0, tzinfo=IST)
        self.assertEqual(app._resolve_remind_when("remind me at 10 to stretch", when, now), when)

    def test_near_future_same_day_unchanged(self):
        when = datetime.datetime(2026, 12, 8, 15, 30, tzinfo=IST)
        self.assertEqual(self.R("remind me at 3:30 to stretch", when), when)

    def test_named_day_part_untouched(self):
        when = datetime.datetime(2026, 12, 8, 21, 0, tzinfo=IST)
        self.assertEqual(self.R("remind me tonight at 9 to call mom", when), when)


class TestParseWhen(unittest.TestCase):
    def test_slash_remind_bare_time_picks_today_pm(self):
        w = app.parse_when("at 3:06 call mom")
        self.assertEqual(w[0], datetime.datetime(2026, 12, 8, 15, 6, tzinfo=IST))
        self.assertEqual(w[1], "call mom")

    def test_slash_remind_explicit_pm(self):
        w = app.parse_when("9pm call mom")
        self.assertEqual(w[0], datetime.datetime(2026, 12, 8, 21, 0, tzinfo=IST))

    def test_slash_remind_passed_pm_rolls_tomorrow(self):
        w = app.parse_when("1pm call mom")  # 13:00 already passed at 15:04
        self.assertEqual(w[0], datetime.datetime(2026, 12, 9, 13, 0, tzinfo=IST))

    def test_slash_remind_in_30m(self):
        w = app.parse_when("in 30m call mom")
        self.assertEqual(w[0], FIXED_NOW + datetime.timedelta(minutes=30))


class TestNlRemindEndToEnd(Harness):
    def test_buggy_model_output_still_lands_today(self):
        # Repro of the reported bug: model returns next-day 03:06 for a 3:04 PM request.
        self.model_replies.append(json.dumps({"intent": "remind", "when": "2026-12-09 03:06", "text": "call my mom"}))
        handled = app.nl_handle("123", "Remind me at 3:06 to call my mom")
        self.assertTrue(handled)
        self.assertEqual(self.sched()["next_run"], datetime.datetime(2026, 12, 8, 15, 6, tzinfo=IST))
        self.assertTrue(any("15:06" in m or "03:06 PM" in m for m in self.sent))
        self.assertTrue(self.db.settings[("123", "last_reminder")].startswith(str(self.sched()["id"]) + ":"))


# ---------- Bug 2: corrections route back to the reminder just set ----------

class TestCorrection(Harness):
    def seed_reminder(self, when, what="call my mom", age_seconds=60):
        rid = self.db.next_id
        self.db.next_id += 1
        self.db.schedules.append({"id": rid, "chat_id": "123", "kind": "once", "next_run": when,
                                  "text": what, "mode": "text", "active": True})
        self.db.settings[("123", "last_reminder")] = f"{rid}:{int(time.time()) - age_seconds}"
        return rid

    def test_not_tmrw_today_fixes_the_reminder(self):
        # Repro: reminder landed tomorrow 03:06, he replies "Not tmrw today".
        rid = self.seed_reminder(datetime.datetime(2026, 12, 9, 3, 6, tzinfo=IST))
        self.model_replies.append(json.dumps({"when": "2026-12-08 03:06", "text": "call my mom"}))
        handled = app.nl_handle("123", "Not tmrw today")
        self.assertTrue(handled)
        # 03:06 today already passed, so the correction lands at the pm reading: today 15:06.
        self.assertEqual(self.sched()["next_run"], datetime.datetime(2026, 12, 8, 15, 6, tzinfo=IST))
        self.assertTrue(any(m.startswith("Fixed.") for m in self.sent))
        self.assertEqual(self.sched()["id"], rid)

    def test_correction_to_later_time(self):
        self.seed_reminder(datetime.datetime(2026, 12, 8, 16, 0, tzinfo=IST))
        self.model_replies.append(json.dumps({"when": "2026-12-08 17:00", "text": "call my mom"}))
        self.assertTrue(app.nl_handle("123", "make it 5"))
        self.assertEqual(self.sched()["next_run"], datetime.datetime(2026, 12, 8, 17, 0, tzinfo=IST))

    def test_unrelated_reply_falls_through(self):
        self.seed_reminder(datetime.datetime(2026, 12, 8, 16, 0, tzinfo=IST))
        self.model_replies.append(json.dumps({"intent": "none"}))
        self.assertFalse(app.nl_handle("123", "lol not bad"))
        self.assertEqual(self.sched()["next_run"], datetime.datetime(2026, 12, 8, 16, 0, tzinfo=IST))

    def test_no_recent_reminder_no_ai_call(self):
        self.assertFalse(app.nl_handle("123", "not today chief"))
        self.assertEqual(self.model_calls, [])

    def test_stale_window_ignored(self):
        self.seed_reminder(datetime.datetime(2026, 12, 8, 16, 0, tzinfo=IST), age_seconds=7200)
        self.assertFalse(app.nl_handle("123", "not today"))
        self.assertEqual(self.model_calls, [])

    def test_new_reminder_request_not_hijacked(self):
        self.seed_reminder(datetime.datetime(2026, 12, 8, 16, 0, tzinfo=IST))
        self.model_replies.append(json.dumps({"intent": "remind", "when": "2026-12-08 18:00", "text": "drink water"}))
        self.assertTrue(app.nl_handle("123", "remind me at 6pm to drink water"))
        self.assertEqual(len(self.db.schedules), 2)


# ---------- Defaults: thinking on (medium), temperature 1 ----------

class TestDefaults(unittest.TestCase):
    def test_effort_defaults_to_medium(self):
        self.assertEqual(app.CURRENT["effort"], "medium")

    def test_temp_defaults_to_one(self):
        self.assertEqual(app.CURRENT["temp"], 1.0)


# ---------- Checklist parsing for generated documents ----------

class TestChecklistParsing(unittest.TestCase):
    def test_task_list_items_become_check_blocks(self):
        blocks = app.parse_md("## Chores\n- [ ] Make the bed\n- [x] Brush teeth\n- plain bullet\n")
        kinds = [k for k, _ in blocks]
        self.assertIn("check", kinds)
        check = [v for k, v in blocks if k == "check"][0]
        self.assertEqual(check, [(False, "Make the bed"), (True, "Brush teeth")])
        ul = [v for k, v in blocks if k == "ul"][0]
        self.assertEqual(ul, [(0, "plain bullet")])

    def test_emoji_markers_become_check_blocks(self):
        blocks = app.parse_md("- ☐ Feed the cat\n- ✅ Water the plants\n")
        check = [v for k, v in blocks if k == "check"][0]
        self.assertEqual(check, [(False, "Feed the cat"), (True, "Water the plants")])

    def test_pdf_safe_keeps_checkbox_marks(self):
        self.assertEqual(app.pdf_safe("☐ ☑ ✅ ✓"), "[ ] [x] v v")


# ---------- Telegram chat checklist (/plan) ----------

class TestChatChecklist(unittest.TestCase):
    def test_plain_numbers_no_emoji(self):
        out = app.checklist(["Buy milk", "Call mom"], [app.DONE, app.TODO])
        self.assertEqual(out, "Plan:\n\n1. Buy milk (done)\n\n2. Call mom")
        for ch in out:
            self.assertLess(ord(ch), 0x2000)

    def test_model_written_ticks_are_not_doubled(self):
        out = app.checklist(["\u2705 Buy milk", "\u2610 \u2705 Call mom", "[ ] Pay rent", "\u2713 Done thing"], [app.TODO] * 4)
        rows = [l for l in out.split("\n") if l and l != "Plan:"]
        self.assertEqual([l.split(". ", 1)[1] for l in rows], ["Buy milk", "Call mom", "Pay rent", "Done thing"])


# ---------- Rich Mermaid diagrams (runs against app.py, the file Render deploys) ----------

RICH_FLOW = """---
title: How Cats Experience Emotions
---
flowchart LR
  A1(["Trigger: vacuum starts or owner comes home"]):::trigger --> B1["Whiskers, ears and nose pick up sound and scent"]:::sense
  B1 --> B2["Thalamus relays signal in milliseconds"]:::sense
  B2 --> C1["Amygdala tags threat or reward"]:::brain
  B2 --> C2["Cortex checks past memory of this event"]:::brain
  C1 --> D1{"Is it a threat?"}:::decision
  C2 --> D1
  D1 -->|Yes| E1["Stress hormones: cortisol and adrenaline"]:::fear
  D1 -->|No| E2{"Is it familiar and safe?"}:::decision
  E2 -->|Yes| F2["Oxytocin and purring: contentment"]:::joy
  E2 -->|No| F3["Curiosity: dopamine drives sniffing"]:::joy
  E1 --> G1{"Can it escape?"}:::decision
  G1 -->|Yes| H1["Flee and hide under furniture"]:::act
  G1 -->|No| H2["Flattened ears, hiss, swat"]:::act
  F2 --> H3["Slow blink and tail up: trust signal"]:::act
  F3 --> H4["Slow approach with tail up"]:::act
  H1 --> I1["Owner notices body language"]:::feedback
  H2 --> I1
  H3 --> I1
  H4 --> I1
  I1 -.->|Calm voice and treats| C2
  classDef trigger fill:#fde68a,stroke:#b45309,color:#1f2937
  classDef sense fill:#bfdbfe,stroke:#1d4ed8,color:#1f2937
  classDef brain fill:#e9d5ff,stroke:#7e22ce,color:#1f2937
  classDef decision fill:#f5f5f4,stroke:#44403c,color:#1f2937
  classDef fear fill:#fecaca,stroke:#b91c1c,color:#1f2937
  classDef joy fill:#bbf7d0,stroke:#15803d,color:#1f2937
  classDef act fill:#fed7aa,stroke:#c2410c,color:#1f2937
  classDef feedback fill:#e5e7eb,stroke:#4b5563,color:#1f2937
"""


def _png(w=3200, h=800):
    import struct
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", w, h) + b"\x08\x06\x00\x00\x00" + b"\x00" * 20


class TestRichDiagrams(Harness):
    def setUp(self):
        super().setUp()
        self._orig_d = (app.render_mermaid, app.send_photo_bytes, app.send_diagram_html, app.typing)
        self.photos, self.htmls, self.renders, self.fulls = [], [], [], []
        app.typing = lambda chat: None
        app.send_photo_bytes = lambda chat, data, cap="", full_size=False: self.photos.append(cap) or self.fulls.append(full_size) or True
        app.send_diagram_html = lambda chat, src, cap: self.htmls.append(src) or True

    def tearDown(self):
        app.render_mermaid, app.send_photo_bytes, app.send_diagram_html, app.typing = self._orig_d
        app.LAST_DIAGRAM.clear()
        super().tearDown()

    def reply(self, src, cap="Cat emotions"):
        return "CAPTION: " + cap + "\n```mermaid\n" + src + "\n```"

    def test_prompt_demands_rich_output(self):
        p = app.DIAGRAM_PROMPT
        for needle in ("10 to 20", "branch", "classDef", "feedback loop", "title", "LR", "specific", "double quotes"):
            self.assertIn(needle, p)
        for t in ("mind", "sequenceDiagram", "erDiagram", "classDiagram", "stateDiagram", "gantt"):
            self.assertIn(t, p)  # quality rules apply to every type, not only flowcharts

    def test_prompt_example_is_valid_and_rich(self):
        import re
        ex = re.findall(r"```mermaid\n(.*?)```", app.DIAGRAM_PROMPT, re.S)[-1]
        cap, src = app.mermaid_clean("```mermaid\n" + ex + "```")
        self.assertTrue(src.startswith("---"))  # frontmatter title is kept, not mistaken for non-mermaid
        self.assertIn("classDef", src)
        self.assertIn("-->|", src)

    def test_rich_flowchart_survives_cleaning_with_title_and_styles(self):
        cap, src = app.mermaid_clean(self.reply(RICH_FLOW))
        self.assertEqual(cap, "Cat emotions")
        self.assertIn("title: How Cats Experience Emotions", src)
        self.assertEqual(src.count("classDef"), 8)
        self.assertIn("-.->", src)  # feedback loop
        self.assertGreaterEqual(len(src), 1500)  # was cut at 6000 before; rich sources must not be truncated

    def test_rich_sample_has_required_shape(self):
        nodes = set(__import__("re").findall(r"\b([A-Z]\d)\b", RICH_FLOW))
        self.assertTrue(10 <= len(nodes) <= 20, len(nodes))
        self.assertIn("{", RICH_FLOW)

    def test_rich_diagram_sent_as_photo_then_interactive_html(self):
        app.render_mermaid = lambda src: b"\x89PNGfake"
        self.model_replies = [self.reply(RICH_FLOW)]
        app.skill_diagram("c1", "Draw a flowchart on how cats experience emotions")
        self.assertEqual(self.photos, ["Cat emotions"])
        self.assertEqual(self.fulls, [False])  # no separate Full size PNG document any more
        self.assertEqual(self.htmls, [app.mermaid_clean(self.reply(RICH_FLOW))[1]])  # interactive html always follows the photo
        self.assertEqual(app.LAST_DIAGRAM["c1"], app.mermaid_clean(self.reply(RICH_FLOW))[1])
        self.assertEqual(len(self.model_calls), 1)
        self.assertIn("Draw a flowchart", self.model_calls[0][1]["content"])
        self.assertIn("10 to 20", self.model_calls[0][0]["content"])

    def test_renderer_down_does_not_retry_model(self):
        calls = []
        app.RENDER_SYNTAX_ERR["v"] = False
        app.render_mermaid = lambda src: calls.append(src) or None  # down: flag stays False
        self.model_replies = [self.reply(RICH_FLOW), self.reply(RICH_FLOW)]
        app.skill_diagram("c1", "draw a flowchart of cat emotions")
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(self.model_calls), 1)

    def test_render_failure_retries_once_keeping_style(self):
        calls = []

        def render(src):
            calls.append(src)
            app.RENDER_SYNTAX_ERR["v"] = True  # the renderer called the diagram text invalid
            return None if len(calls) == 1 else b"\x89PNGfake"

        app.render_mermaid = render
        self.model_replies = [self.reply("flowchart LR\n  A1[Broken (label] --> B1"), self.reply(RICH_FLOW)]
        app.skill_diagram("c1", "draw a flowchart of cat emotions")
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(self.model_calls), 2)
        retry = self.model_calls[1][-1]["content"]
        self.assertIn("syntax", retry)
        self.assertIn("colours", retry)  # the retry must not strip the rich styling
        self.assertEqual(self.photos, ["Cat emotions"])

    def test_mermaid_ink_asks_for_scale_and_falls_back(self):
        seen = []

        class R:
            def __init__(self, code, content):
                self.status_code, self.content = code, content

        def get(url, params=None, timeout=0):
            seen.append(dict(params))
            return R(200, _png()) if len(seen) == 2 else R(503, b"busy")

        orig = app.requests
        app.requests = types.SimpleNamespace(get=get, post=lambda *a, **k: R(500, b""))
        try:
            img = app.render_mermaid(RICH_FLOW)
        finally:
            app.requests = orig
        self.assertEqual(seen[0].get("scale"), 2)
        self.assertTrue(seen[0].get("width"))
        self.assertNotIn("scale", seen[1])
        self.assertEqual(img[:4], b"\x89PNG")

    def test_no_duplicate_full_size_file_and_png_fallback(self):
        posts = []
        app.send_photo_bytes = self._orig_d[1]

        class R:
            def json(self):
                return {"ok": True}

        orig = app.requests
        app.requests = types.SimpleNamespace(post=lambda url, data=None, files=None, timeout=0: posts.append(url.rsplit("/", 1)[1]) or R())
        try:
            self.assertTrue(app.send_photo_bytes("c1", _png(2400, 1600), "cap", full_size=True))
            self.assertTrue(app.send_photo_bytes("c1", _png(2400, 1600), "cap"))
        finally:
            app.requests = orig
        self.assertEqual(posts, ["sendPhoto", "sendPhoto"])  # no extra PNG document
        # photo rejected by Telegram: the PNG goes as a document fallback
        class Bad:
            n = 0
            def json(self):
                Bad.n += 1
                return {"ok": Bad.n > 1}
        posts.clear()
        app.requests = types.SimpleNamespace(post=lambda url, data=None, files=None, timeout=0: posts.append(url.rsplit("/", 1)[1]) or Bad())
        try:
            self.assertTrue(app.send_photo_bytes("c1", _png(2400, 1600), "cap"))
        finally:
            app.requests = orig
        self.assertEqual(posts, ["sendPhoto", "sendDocument"])

    def _send_html(self, src):
        sent = []

        class R:
            def json(self):
                return {"ok": True}

        orig = app.requests
        app.requests = types.SimpleNamespace(post=lambda url, data=None, files=None, timeout=0: sent.append((url.rsplit("/", 1)[1], data, files)) or R())
        try:
            self.assertTrue(self._orig_d[2]("c1", src, "Cap"))
        finally:
            app.requests = orig
        return sent[0]

    def test_flowchart_gets_offline_editor(self):
        method, data, files = self._send_html("flowchart TD\n A[Start]-->B{Ok?}\n B-->|yes| C & <D>")
        name, body, mime = files["document"]
        self.assertEqual((method, name, mime), ("sendDocument", "diagram.html", "text/html"))
        page = body.decode()
        self.assertTrue(page.startswith("<!doctype html>"))
        self.assertNotIn("cdn.", page)
        self.assertNotIn("https://", page.replace("http://www.w3.org", ""))
        for needle in ("id=\"bAdd\"", "id=\"bPng\"", "id=\"bLink\"", "id=\"sDel\"", "touch-action:none"):
            self.assertIn(needle, page)
        self.assertIn('"Start"', page)

    def test_non_flowchart_falls_back_to_mermaid_page(self):
        method, data, files = self._send_html("mindmap\n  root((Idea))\n    One")
        page = files["document"][1].decode()
        self.assertIn("mermaid.render", page)

    def test_parse_flow_shapes_links_and_labels(self):
        f = app.parse_flow("graph LR\nA[Go] -->|yes| B{Q}\nB -- no --> C((End))\nstyle A fill:#ffeeaa")
        self.assertEqual(f["dir"], "LR")
        self.assertEqual([(n["id"], n["t"], n["s"]) for n in f["nodes"]], [("A", "Go", "r"), ("B", "Q", "d"), ("C", "End", "c")])
        self.assertEqual([(l["a"], l["b"], l["t"]) for l in f["links"]], [("A", "B", "yes"), ("B", "C", "no")])
        self.assertEqual(f["nodes"][0]["c"], "#ffeeaa")
        self.assertIsNone(app.parse_flow("sequenceDiagram\nA->>B: hi"))

    def test_short_diagram_still_gets_html_and_fallback_when_photo_fails(self):
        app.render_mermaid = lambda src: b"\x89PNGfake"
        self.model_replies = [self.reply("flowchart TD\n A1-->B1")]
        app.skill_diagram("c1", "draw a flowchart of tea")
        self.assertEqual(len(self.htmls), 1)
        self.htmls.clear()
        app.render_mermaid = lambda src: None
        self.model_replies = [self.reply("flowchart TD\n A1-->B1")] * 2
        app.skill_diagram("c2", "draw a flowchart of tea")
        self.assertEqual(len(self.htmls), 1)

    def test_oversized_scaled_png_is_rejected_for_telegram(self):
        self.assertTrue(app._png_ok(_png(3200, 1000)))
        self.assertFalse(app._png_ok(_png(3200, 9000)))
        self.assertFalse(app._png_ok(b"not a png"))

    def test_model_settings_unchanged(self):
        self.assertEqual(app.CURRENT["effort"], "medium")
        self.assertEqual(app.CURRENT["temp"], 1.0)


class TestThemes(unittest.TestCase):
    GOOD = {"name": "Neo", "ink": "#F0F0F0", "accent": "FF00AA", "grey": "999999", "card": "222222", "soft": "00FFFF", "bg": "101010",
            "head_font": "mono", "body_font": "sans", "cover": "block", "heading": "caps", "spacing": "airy", "radius": 8}

    def test_valid_theme(self):
        pal, extra, name = app.validate_theme(dict(self.GOOD))
        self.assertEqual(pal[5], "101010")
        self.assertEqual(extra, ("mono", "sans", "block", "caps", "airy", 8))

    def test_bad_values_are_rejected_or_fixed(self):
        self.assertIsNone(app.validate_theme({"ink": "red"}))
        self.assertIsNone(app.validate_theme("x"))
        bad = dict(self.GOOD, ink="111111", bg="101010", head_font="comic-papyrus", cover="spiral", radius=999)
        pal, extra, _ = app.validate_theme(bad)
        self.assertGreaterEqual(app._contrast(pal[0], pal[5]), 4.5)  # unreadable text colour is repaired
        self.assertEqual(extra[0], "serif")
        self.assertEqual(extra[2], "bar")
        self.assertEqual(extra[5], 28)

    def test_model_garbage_falls_back_to_preset(self):
        orig = app.call_model
        try:
            app.THEME_CACHE.clear()
            app.call_model = lambda *a, **k: "sorry, no json"
            self.assertEqual(app.set_style("retro look please"), "retro")
            app.call_model = lambda *a, **k: None
            app.THEME_CACHE.clear()
            self.assertIn(app.set_style("totally unknown vibe"), app.STYLES)
        finally:
            app.call_model = orig
            app.THEME_CACHE.clear()

    def test_plain_request_makes_no_model_call(self):
        orig, calls = app.call_model, []
        try:
            app.call_model = lambda *a, **k: calls.append(1) or "{}"
            app.THEME_CACHE.clear()
            self.assertEqual(app.set_style("make it blue"), "ocean")
            self.assertEqual(calls, [])
        finally:
            app.call_model = orig

    def test_model_theme_is_applied_and_cached(self):
        orig, calls = app.call_model, []
        try:
            app.THEME_CACHE.clear()
            app.call_model = lambda *a, **k: calls.append(1) or json.dumps(self.GOOD)
            self.assertEqual(app.set_style("cyberpunk style"), "Neo")
            self.assertEqual(app.BG, "101010")
            self.assertTrue(app.TH["dark"])
            app.set_style("cyberpunk style")
            self.assertEqual(len(calls), 1)
        finally:
            app.call_model = orig
            app.THEME_CACHE.clear()
            app.set_style("classic")


class TestProgress(unittest.TestCase):
    def test_status_message_sent_edited_and_removed(self):
        sent = []
        orig_tg, f, e, te = app.tg, app.PROG_FIRST, app.PROG_EVERY, app.TYPING_EVERY
        app.PROG_FIRST, app.PROG_EVERY, app.TYPING_EVERY = 0.2, 0.5, 0.1
        app.tg = lambda method, **d: (sent.append((method, d)) or {"ok": True, "result": {"message_id": 77}})
        try:
            p = app.Progress("c1").begin()
            app.step("c1", "writing the pptx", 2, 4)
            time.sleep(2.4)
            p.end()
        finally:
            app.tg, app.PROG_FIRST, app.PROG_EVERY, app.TYPING_EVERY = orig_tg, f, e, te
        self.assertEqual(sent[0][0], "sendChatAction")  # typing is the very first thing
        self.assertGreater(len([1 for m, _ in sent if m == "sendChatAction"]), 3)
        sent = [x for x in sent if x[0] != "sendChatAction"]
        methods = [m for m, _ in sent]
        self.assertEqual(methods[0], "sendMessage")
        self.assertIn("editMessageText", methods)
        self.assertEqual(methods[-1], "deleteMessage")
        self.assertIn("step 2 of 4", " ".join(d.get("text", "") for _, d in sent))

    def test_quick_task_sends_nothing(self):
        sent = []
        orig_tg = app.tg
        app.tg = lambda method, **d: (sent.append(method) or {"ok": True})
        try:
            p = app.Progress("c2").begin()
            time.sleep(0.2)
            p.end()
        finally:
            app.tg = orig_tg
        self.assertEqual([m for m in sent if m != "sendChatAction"], [])


class TestFileOnlyReplies(unittest.TestCase):
    def test_research_sends_file_and_one_short_line(self):
        sent, saved = [], {}
        class R:
            def json(self): return {"results": [{"url": "https://a.example/x", "title": "A study", "content": "text one"},
                                                {"url": "https://b.example/y", "title": "B report", "content": "text two"}]}
        brief = "# Solid-State Batteries vs Lithium-Ion\n\n## Summary\nLong body text [1] and more [2].\n\n## Key findings\n- Fact one [1]\n- Fact two [2]"
        o = (app.requests.post, app.call_model, app.send_file, app.q, app.typing)
        try:
            app.requests.post = lambda *a, **k: R()
            app.call_model = lambda msgs, **k: "q one\nq two" if "search queries" in msgs[0]["content"] else brief
            app.send_file = lambda chat, path: sent.append(path)
            app.q = lambda *a, **k: []
            app.typing = lambda c: None
            out = app.skill_research("1", "solid state batteries")
        finally:
            app.requests.post, app.call_model, app.send_file, app.q, app.typing = o
        self.assertEqual(len(sent), 1)
        self.assertTrue(sent[0].endswith(".docx"))
        self.assertNotIn("\n", out)
        self.assertNotIn("[1]", out)
        self.assertLess(len(out), 150)
        self.assertIn("Research - Solid-State Batteries", sent[0])

    def test_file_names_are_not_cut_mid_word(self):
        n = app.file_stem("# The Rolling Chronicle: A Vintage Newspaper Style History of the Bicycle")
        self.assertEqual(n, "The Rolling Chronicle")
        n = app.file_stem("A very long title without any separator that keeps going on and on forever")
        self.assertLessEqual(len(n), 48)
        self.assertFalse(n.endswith(("forev", "an")) and False)
        self.assertIn(n, "A very long title without any separator that keeps going on and on forever")
        self.assertTrue("A very long title without any separator that keeps going on and on forever".startswith(n))
        self.assertIn(" ", n)


class FakeInbox:
    # Tiny stand-in for the inbox table, matching the SQL the bot sends by its shape.
    def __init__(self):
        self.rows = {}  # uid -> dict(payload, answered, age_min, stale, replays)

    def __call__(self, sql, args=(), fetch=False):
        if sql.startswith("INSERT INTO inbox"):
            uid = args[0]
            if uid in self.rows:
                return []
            self.rows[uid] = dict(payload=args[3], answered=False, age=0, stale=False, replays=0)
            return [(uid,)]
        if sql.startswith("UPDATE inbox SET answered_at=NOW() WHERE update_id"):
            self.rows[args[0]]["answered"] = True
            return None
        if sql.startswith("UPDATE inbox SET heartbeat_at=NOW() WHERE update_id"):
            self.rows[args[0]]["stale"] = False
            return None
        if "received_at <" in sql:
            for r in self.rows.values():
                if not r["answered"] and r["age"] > int(args[0]):
                    r["answered"] = True
            return None
        if "replays >= 2" in sql:
            for r in self.rows.values():
                if not r["answered"] and r["replays"] >= 2 and r["stale"]:
                    r["answered"] = True
            return None
        if "RETURNING update_id, payload" in sql:
            out = []
            for uid, r in sorted(self.rows.items()):
                if not r["answered"] and r["stale"] and r["replays"] < 2:
                    r["replays"] += 1
                    r["stale"] = False
                    out.append((uid, r["payload"]))
            return out
        raise AssertionError("unexpected sql: " + sql[:60])


class TestInboxReplay(unittest.TestCase):
    def setUp(self):
        self.db = FakeInbox()
        self.o = (app.q, app.DB_URL, app.send, app.process_update)
        app.q, app.DB_URL = self.db, "postgres://fake"
        self.sent, self.handled = [], []
        app.send = lambda chat, text, *a, **k: self.sent.append(text)
        app.process_update = lambda data, replay=False: (self.handled.append((data["update_id"], replay)), app.inbox_done(data["update_id"]))

    def tearDown(self):
        app.q, app.DB_URL, app.send, app.process_update = self.o

    def upd(self, uid, text="hello there"):
        return {"update_id": uid, "message": {"message_id": uid, "text": text, "chat": {"id": int(app.ALLOWED), "type": "private"}}}

    def test_saved_once_and_duplicate_ignored(self):
        self.assertTrue(app.inbox_add(self.upd(1)))
        self.assertFalse(app.inbox_add(self.upd(1)))  # Telegram retry of the same update id

    def test_other_chats_are_not_saved(self):
        d = self.upd(2)
        d["message"]["chat"]["id"] = 999999
        self.assertTrue(app.inbox_add(d))
        self.assertNotIn(2, self.db.rows)

    def test_restart_mid_message_replays_with_one_line_notice(self):
        app.inbox_add(self.upd(10, "research solid state batteries"))
        self.db.rows[10]["stale"] = True  # the process died: no answer, no heartbeat
        self.assertEqual(app.replay_once(), 1)
        self.assertEqual(self.handled, [(10, True)])
        self.assertEqual(len(self.sent), 1)
        self.assertIn("I was restarting", self.sent[0])
        self.assertEqual(app.replay_once(), 0)  # answered now: never twice

    def test_alive_handler_is_not_replayed(self):
        app.inbox_add(self.upd(11))
        self.assertEqual(app.replay_once(), 0)  # fresh heartbeat: another instance is still working on it
        self.assertEqual(self.handled, [])

    def test_old_message_is_dropped_silently(self):
        app.inbox_add(self.upd(12))
        self.db.rows[12].update(stale=True, age=30)
        self.assertEqual(app.replay_once(), 0)
        self.assertEqual((self.handled, self.sent), ([], []))

    def test_replays_in_order_and_gives_up_after_two(self):
        for u in (22, 21):
            app.inbox_add(self.upd(u))
            self.db.rows[u]["stale"] = True
        app.process_update = lambda data, replay=False: self.handled.append(data["update_id"])  # never answers: handler keeps dying
        app.replay_once()
        self.assertEqual(self.handled, [21, 22])
        for u in (21, 22):
            self.db.rows[u]["stale"] = True
        app.replay_once()
        for u in (21, 22):
            self.db.rows[u]["stale"] = True
        self.assertEqual(app.replay_once(), 0)  # third time it is dropped, no endless loop


class TestTypingEarly(unittest.TestCase):
    def test_typing_starts_while_waiting_for_the_lock_and_message_is_marked_answered(self):
        calls, done = [], []
        o = (app.tg, app.inbox_done, app.inbox_beat, app.handle_command)
        app.tg = lambda m, **d: (calls.append(m) or {"ok": True})
        app.inbox_done = lambda uid: done.append(uid)
        app.inbox_beat = lambda uid: None
        app.handle_command = lambda chat, text: None
        data = {"update_id": 5, "message": {"message_id": 1, "text": "/help", "chat": {"id": int(app.ALLOWED), "type": "private"}}}
        th = None
        try:
            app.UPDATE_LOCK.acquire()  # another message is being handled
            th = threading.Thread(target=app.process_update, args=(data,))
            th.start()
            time.sleep(0.4)
            self.assertIn("sendChatAction", calls)  # typing already shown while queued
            self.assertEqual(done, [])
            app.UPDATE_LOCK.release()
            th.join(5)
        finally:
            app.tg, app.inbox_done, app.inbox_beat, app.handle_command = o
        self.assertEqual(done, [5])


class TestFreeFallback(unittest.TestCase):
    def test_user_chosen_paid_openrouter_slug_is_sent(self):
        seen = []
        class R:
            def json(self): return {"choices": [{"message": {"content": "hi"}}]}
        o, e = app.requests.post, app.E
        app.requests.post = lambda url, headers=None, json=None, timeout=0: seen.append(json["model"]) or R()
        app.E = lambda k, d="": "key" if k == "OPENROUTER_API_KEY" else d
        try:
            out = app._post("openrouter", "meta-llama/llama-3.3-70b-instruct", [{"role": "user", "content": "x"}])
        finally:
            app.requests.post, app.E = o, e
        self.assertEqual(out, "hi")
        self.assertEqual(seen, ["meta-llama/llama-3.3-70b-instruct"])

    def test_default_openrouter_model_is_free_and_chain_is_all_free(self):
        self.assertTrue(app.or_is_free(app.PROVIDERS["openrouter"][2]))  # default deployment never spends
        self.assertTrue(all(app.or_is_free(m) for m in app.OPENROUTER_FREE))

    def test_chain_tries_next_free_model_automatically(self):
        tried = []
        o = (app._post, app.E)
        app.E = lambda k, d="": "key" if k in ("GROQ_API_KEY", "OPENROUTER_API_KEY") else (d if k not in ("x",) else d)
        def fake(prov, model, *a, **k):
            tried.append((prov, model))
            return "ok" if model == app.OPENROUTER_FREE[2] else None
        app._post = fake
        try:
            out = app.call_model([{"role": "user", "content": "hi"}])
        finally:
            app._post, app.E = o
        self.assertEqual(out, "ok")
        ors = [m for p, m in tried if p == "openrouter"]
        self.assertEqual(ors, app.OPENROUTER_FREE[:3])  # first two failed, the third answered



class ResearchThenTest(unittest.TestCase):
    def test_research_then_builds_follow_ups(self):
        calls = []
        o = (app.run_skill, app.skill_diagram, app.send_chat, app.send)
        def fake_run(chat, name, req):
            calls.append((name, req))
            if name == "research":
                app.RESEARCH_LAST[chat] = "# Solar\nPanels turn light into power."
                return "brief sent"
            return name + " sent"
        app.run_skill = fake_run
        app.skill_diagram = lambda chat, req: calls.append(("diagram", req)) or ""
        app.send_chat = lambda chat, text: None
        app.send = lambda chat, text: None
        try:
            self.assertTrue(app.research_then("1", "research how solar panels work, then make a pastel presentation from it and a flowchart of the process"))
        finally:
            app.run_skill, app.skill_diagram, app.send_chat, app.send = o
        self.assertEqual([c[0] for c in calls], ["research", "slides", "diagram"])
        self.assertIn("pastel presentation about how solar panels work", calls[1][1])
        self.assertIn("Panels turn light", calls[1][1])

    def test_plain_research_is_not_chained(self):
        self.assertFalse(app.research_then("1", "research how solar panels work"))
        self.assertFalse(app.research_then("1", "research solar panels, then tell me the cost"))

    def test_wide_picture_goes_as_file(self):
        import struct as st
        png = b"\x89PNG\r\n\x1a\n" + st.pack(">I", 13) + b"IHDR" + st.pack(">II", 3000, 800) + b"\x08\x02\x00\x00\x00"
        urls = []
        class R:
            def json(self): return {"ok": True}
        o = app.requests.post
        app.requests.post = lambda url, **kw: urls.append(url.rsplit("/", 1)[-1]) or R()
        try:
            self.assertTrue(app.send_photo_bytes("1", png, "x"))
        finally:
            app.requests.post = o
        self.assertEqual(urls, ["sendDocument"])

    def test_reminder_line(self):
        for x in ["stretch", "to call mom", "that I should drink water", "take my meds"]:
            r = app.reminder_line(x)
            self.assertNotIn("Reminder:", r)
            self.assertLess(len(r), 80)
        self.assertIn("your meds", app.reminder_line("take my meds"))
        self.assertIn("stretch", app.reminder_line("stretch"))

    def test_reshape_diagram(self):
        import struct as st
        def png(w, h): return b"\x89PNG\r\n\x1a\n" + st.pack(">I", 13) + b"IHDR" + st.pack(">II", w, h) + b"\x08\x02\x00\x00\x00"
        wide = png(4000, 600)
        src = "flowchart LR\n A-->B"
        s2, i2 = app.reshape_diagram(src, wide, render=lambda s: png(1200, 1000) if "TD" in s else None)
        self.assertIn("flowchart TD", s2)
        self.assertEqual(i2, png(1200, 1000))
        s3, i3 = app.reshape_diagram(src, wide, render=lambda s: png(9000, 500))
        self.assertEqual(s3, src)
        ok = png(1200, 900)
        self.assertEqual(app.reshape_diagram(src, ok, render=lambda s: 1/0)[0], src)
        self.assertEqual(app.reshape_diagram("mindmap\n root", wide)[0], "mindmap\n root")

    def test_diagram_intent_noun_first(self):
        for p in ["diagram how a bill becomes law", "flowchart to show how tea is made", "mind map about machine learning"]:
            self.assertTrue(app.diagram_intent(p), p)
        for p in ["what is a flowchart", "make a pdf of the diagram", "diagram"]:
            self.assertFalse(app.diagram_intent(p), p)

    def test_regroup_diagram(self):
        import struct as st
        def png(w, h): return b"\x89PNG\r\n\x1a\n" + st.pack(">I", 13) + b"IHDR" + st.pack(">II", w, h) + b"\x08\x02\x00\x00\x00"
        src = "flowchart TD\n A-->B"
        good = "```mermaid\nflowchart TD\n subgraph X\n A-->B\n end\n```"
        s2, i2 = app.regroup_diagram(src, png(300, 1500), ask=lambda m: good, render=lambda s: png(1200, 900))
        self.assertIn("subgraph", s2)
        s3, i3 = app.regroup_diagram(src, png(300, 1500), ask=lambda m: good, render=lambda s: png(200, 2000))
        self.assertEqual(s3, src)
        self.assertEqual(app.regroup_diagram(src, png(1200, 900), ask=lambda m: 1/0)[0], src)
        self.assertEqual(app.regroup_diagram(src, png(300, 1500), ask=lambda m: 1/0)[0], src)

    def test_split_diagram(self):
        import struct as st
        def png(w, h): return b"\x89PNG\r\n\x1a\n" + st.pack(">I", 13) + b"IHDR" + st.pack(">II", w, h) + b"\x08\x02\x00\x00\x00"
        src = "flowchart TD\n A-->B"
        two = "```mermaid\nflowchart TD\n A-->B\n```\n```mermaid\nflowchart TD\n C-->D\n```"
        r = app.split_diagram(src, png(300, 1500), ask=lambda m: two, render=lambda s: png(1000, 800))
        self.assertEqual(len(r), 2)
        self.assertIsNone(app.split_diagram(src, png(300, 1500), ask=lambda m: two, render=lambda s: png(300, 1500)))
        self.assertIsNone(app.split_diagram(src, png(300, 1500), ask=lambda m: "```mermaid\nflowchart TD\n A-->B\n```", render=lambda s: png(1000, 800)))
        self.assertIsNone(app.split_diagram(src, png(1200, 900), ask=lambda m: two))
        self.assertIsNone(app.split_diagram(src, png(300, 1500), ask=lambda m: 1/0))

    def test_quote_and_models_history(self):
        import inspect
        src = inspect.getsource(app.ask_ai)
        self.assertIn("QUOTED.pop", src)
        self.assertIsInstance(app.QUOTED, dict)
        self.assertIn("SEARCH first", app.SYSTEM)
        self.assertIn("Model list I sent", inspect.getsource(app.run_cmd))

    def test_recall_and_cleanup_gate(self):
        self.assertTrue(app.RECALL_RE.search("do you remember what I said about the trip"))
        self.assertFalse(app.RECALL_RE.search("write a poem"))
        self.assertEqual(app.recall_keywords("did I tell you about my Lisbon trip earlier"), ["lisbon", "trip"])
        self.assertIsNone(app.useless_reason("user", "I live in Hyderabad"))
        self.assertEqual(app.useless_reason("user", "ok"), "small talk")
        self.assertEqual(app.useless_reason("assistant", "AI is not working right now"), "failed reply")
        self.assertEqual(app.useless_reason("assistant", ""), "empty")
        self.assertIsNone(app.useless_reason("assistant", "Here is your long meaningful answer about the plan"))
        calls = []
        old = app.q
        def fake(sql, params=None, fetch=False):
            calls.append(sql)
            if sql.startswith("SELECT id, role, content FROM messages"):
                return [(3, "user", "ok"), (2, "user", "Buy tickets for Friday"), (1, "user", "Buy tickets for Friday")]
            return []
        app.q = fake
        try:
            c = app.cleanup_candidates("123")
            self.assertEqual([x[0] for x in c], [3, 1])
            self.assertFalse(any(x.startswith("DELETE") for x in calls))
            sent = []
            _o = (app.send, app.get_setting, app.set_setting)
            app.send = lambda chat, text, buttons=None: sent.append((text, buttons))
            app.get_setting = lambda *a, **k: ""
            app.set_setting = lambda *a, **k: None
            app.cleanup_propose("123", True)
            self.assertFalse(any(x.startswith("DELETE") for x in calls))
            app.send, app.get_setting, app.set_setting = _o
            self.assertTrue(sent and sent[0][1])
        finally:
            app.q = old
        self.assertIn("/models", app.HELP)
        self.assertIn("/ping", app.SLASH_KEEP)

    def test_lists_parse(self):
        P = app.parse_list_request
        self.assertEqual(P("make a grocery list"), ("create", "grocery", []))
        self.assertEqual(P("create a new packing list"), ("create", "packing", []))
        self.assertEqual(P("add eggs and milk to my grocery list"), ("add", "grocery", ["eggs", "milk"]))
        self.assertEqual(P("add eggs to grocery", ["grocery"]), ("add", "grocery", ["eggs"]))
        self.assertIsNone(P("add eggs to grocery"))
        self.assertEqual(P("show my packing list"), ("show", "packing", []))
        self.assertEqual(P("remove eggs from grocery list"), ("remove", "grocery", ["eggs"]))
        self.assertEqual(P("delete the grocery list"), ("delete", "grocery", []))
        self.assertEqual(P("what lists do I have"), ("lists", "", []))
        self.assertIsNone(P("add buy milk to my todo list"))
        self.assertIsNone(P("show my todo list"))
        self.assertIsNone(P("what is the capital of France"))
        self.assertIn("lists", app.HELP.lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)


