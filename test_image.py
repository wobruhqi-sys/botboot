"""Offline tests for /image (Cloudflare Workers AI). No network, no database. Run: python3 test_image.py"""
import os, sys, types, base64, json, io, contextlib, importlib.util, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.update(ALLOWED_CHAT_ID="123", NO_SCHEDULER="1", CLOUDFLARE_ACCOUNT_ID="acct123", CLOUDFLARE_API_TOKEN="SECRET-TOKEN-XYZ")
os.environ.pop("DATABASE_URL", None)
for name, attrs in (("flask", {}), ("hyperbrowser", {}), ("psycopg2", {})):
    try:
        __import__(name)
    except Exception:
        m = types.ModuleType(name)
        if name == "flask":
            class Flask:
                def __init__(self, *a, **k): pass
                def get(self, *a, **k): return lambda fn: fn
                def post(self, *a, **k): return lambda fn: fn
            m.Flask = Flask; m.request = types.SimpleNamespace(headers={}, get_json=lambda silent=True: {})
        if name == "hyperbrowser":
            m.Hyperbrowser = lambda *a, **k: None
        sys.modules[name] = m
spec = importlib.util.spec_from_file_location("botapp", os.path.join(HERE, "app.py"))
app = importlib.util.module_from_spec(spec); spec.loader.exec_module(app); app.SLASH_GATE = False  # tests exercise the internal command handlers

JPEG = b"\xff\xd8\xff\xe0" + b"x" * 50

class Resp:
    def __init__(self, status=200, js=None, content=b"", ctype="application/json"):
        self.status_code, self._js, self.content, self.headers = status, js, content, {"content-type": ctype}
    def json(self):
        if self._js is None: raise ValueError("no json")
        return self._js

class T(unittest.TestCase):
    def setUp(self):
        self.sent, self.posts, self.settings = [], [], {}
        app.send = lambda chat, text, buttons=None: self.sent.append(text) or {}
        app.typing = lambda chat: None
        app.get_setting = lambda chat, k, d="": self.settings.get(k, d)
        app.set_setting = lambda chat, k, v: self.settings.__setitem__(k, v)
        app.CF_ACCOUNT, app.CF_TOKEN, app.IMAGE_DAILY_LIMIT = "acct123", "SECRET-TOKEN-XYZ", 100
        self.cf = Resp(js={"result": {"image": base64.b64encode(JPEG).decode()}, "success": True})
        def post(url, **kw):
            self.posts.append((url, kw))
            return {"cf": self.cf}.get("cf") if "cloudflare" in url else Resp(js={"ok": True})
        app.requests = types.SimpleNamespace(post=post, get=post)

    def test_generate_ok_request_shape(self):
        data, why = app.generate_image("a red fox")
        self.assertEqual((data, why), (JPEG, ""))
        url, kw = self.posts[0]
        self.assertEqual(url, "https://api.cloudflare.com/client/v4/accounts/acct123/ai/run/@cf/black-forest-labs/flux-1-schnell")
        self.assertEqual(kw["json"], {"prompt": "a red fox", "steps": 4})
        self.assertEqual(kw["headers"]["Authorization"], "Bearer SECRET-TOKEN-XYZ")

    def test_raw_image_response(self):
        self.cf = Resp(content=JPEG, ctype="image/jpeg")
        self.assertEqual(app.generate_image("x")[0], JPEG)

    def test_limit_and_error_paths(self):
        self.cf = Resp(429, {"success": False, "errors": [{"code": 4006, "message": "you have used up your daily free allocation of 10,000 neurons"}]})
        self.assertEqual(app.generate_image("x"), (None, "limit"))
        self.cf = Resp(500, {"success": False, "errors": [{"message": "boom"}]})
        self.assertEqual(app.generate_image("x"), (None, "error"))
        self.cf = Resp(200, None)
        self.assertEqual(app.generate_image("x"), (None, "error"))
        app.requests = types.SimpleNamespace(post=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("net")))
        self.assertEqual(app.generate_image("x"), (None, "error"))

    def test_not_configured(self):
        app.CF_ACCOUNT = ""
        self.assertEqual(app.generate_image("x"), (None, "config"))
        app.run_image("123", "a cat"); self.assertIn("not set up", self.sent[-1])

    def test_run_image_sends_photo_and_counts(self):
        app.run_image("123", "a cozy cabin")
        tg = [p for p in self.posts if "sendPhoto" in p[0]]
        self.assertEqual(len(tg), 1)
        self.assertEqual(tg[0][1]["files"]["photo"][1], JPEG)
        self.assertEqual(tg[0][1]["files"]["photo"][2], "image/jpeg")
        self.assertEqual(tg[0][1]["data"]["caption"], "a cozy cabin")
        self.assertTrue(self.settings["img_day"].endswith(":1"))
        app.run_image("123", "again"); self.assertTrue(self.settings["img_day"].endswith(":2"))
        self.assertFalse(any("daily" in s for s in self.sent))

    def test_soft_daily_cap_friendly(self):
        today, _ = app.image_budget_left("123")
        self.settings["img_day"] = f"{today}:100"
        app.run_image("123", "a cat")
        self.assertIn("today's free image allowance", self.sent[-1]); self.assertEqual(self.posts, [])
        self.settings["img_day"] = "2020-01-01:100"  # old day resets
        app.run_image("123", "a cat"); self.assertTrue(any("sendPhoto" in p[0] for p in self.posts))

    def test_cloudflare_limit_message_and_no_count(self):
        self.cf = Resp(429, {"errors": [{"message": "daily neurons used"}]})
        app.run_image("123", "a cat")
        self.assertIn("allowance for today is used up", self.sent[-1]); self.assertNotIn("img_day", self.settings)

    def test_generic_failure_message(self):
        self.cf = Resp(500, {"errors": [{"message": "boom"}]})
        app.run_image("123", "a cat"); self.assertIn("could not make that image", self.sent[-1])

    def test_token_never_logged_or_sent(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.cf = Resp(500, {"errors": [{"message": "boom"}]}); app.run_image("123", "a cat")
            app.requests = types.SimpleNamespace(post=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Bearer SECRET-TOKEN-XYZ failed")))
            app.run_image("123", "a cat")
        self.assertNotIn("SECRET-TOKEN-XYZ", buf.getvalue()); self.assertFalse(any("SECRET" in s for s in self.sent))

    def test_intent(self):
        for y in ["draw me a cat in space", "generate an image of a mountain at sunrise", "make a picture of my dog as a pirate", "create an illustration of a robot barista", "draw a dragon"]:
            self.assertTrue(app.image_intent(y), y)
        for n in ["how do I generate an image in python", "make a pdf report with pictures", "draw a flowchart of login", "create a diagram", "remind me to draw a picture tomorrow",
                  "what is in this picture", "I like this photo", "send me the report file", "make a presentation with images", "draw the login process", "draw how a user signs up", "draw the architecture of my app", "sketch the org structure", "draw a timeline of my week"]:
            self.assertFalse(app.image_intent(n), n)

    def test_intent_broad_phrasing_and_typos(self):
        for y in ["generate a image", "generate image", "generate image of a dog", "make me an image of a sunset", "create a picture", "genrate a imge of a cat",
                  "can you make an image of a tiger", "please give me a pic of a car", "image of a red car", "create me a logo for my cafe", "genarate an image"]:
            self.assertTrue(app.image_intent(y), y)
        for n in ["make a flowchart of login", "create a pdf report", "generate a diagram of the system", "what is an image", "how do I make an image in python",
                  "give me a summary", "can you make it shorter", "get me the news", "describe this image", "resize the image", "create a file"]:
            self.assertFalse(app.image_intent(n), n)

    def test_plain_chat_reaches_image(self):
        app.pick_reaction = lambda t: ""
        app.process_update({"message": {"chat": {"id": 123, "type": "private"}, "message_id": 5, "text": "draw me a cat in space"}})
        self.assertTrue(any("sendPhoto" in p[0] for p in self.posts))
        self.posts.clear()
        for d in ("draw the login process", "draw a flowchart of signup"):
            self.assertTrue(app.diagram_intent(d) and not app.image_intent(d), d)  # diagrams keep their old route
        asked = []
        app.ask_ai = lambda chat, text, **k: asked.append(text) or "ok"
        app.send_chat = lambda chat, text: None
        app.auto_on = lambda chat: False
        app.process_update({"message": {"chat": {"id": 123, "type": "private"}, "message_id": 6, "text": "how do I generate an image in python"}})
        self.assertEqual(asked, ["how do I generate an image in python"]); self.assertFalse(any("cloudflare" in p[0] for p in self.posts))

    def test_command_routing(self):
        for c in ("/image a cat", "/img a cat", "/draw a cat"):
            self.posts.clear(); app.handle_command("123", c); self.assertTrue(any("sendPhoto" in p[0] for p in self.posts), c)
        app.handle_command("123", "/image"); self.assertIn("what to draw", self.sent[-1])

if __name__ == "__main__":
    unittest.main()
