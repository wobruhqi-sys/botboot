# botboot

A personal AI assistant that lives in your own Telegram chat. You talk to it in plain words. It answers, searches the web, reads your files, makes documents and diagrams, keeps reminders, and remembers things about you. You run it yourself, on free tiers, and it only answers you.

Everything is in one file (`app.py`, a small Flask web app). It stores data in a Postgres database and runs on any host that can run Python. This guide uses Neon (database) and Render (hosting) because both have free plans.

If you would rather have an AI assistant walk you through the setup, jump to [Set it up by asking your AI assistant](#set-it-up-by-asking-your-ai-assistant).

---

## What it solves

**Control**
- You own it. It runs in your own accounts (your Telegram bot, your Neon database, your Render service). There is no account with this project.
- You pick the model. Switch between Groq, OpenRouter, Gemini, Cerebras, Mistral and Cloudflare in chat with `/model`, or set a default with an environment variable.
- Your data lives in your own database. Chat history, memories, reminders, todos and skills are stored in your Postgres. `/memory` shows and edits them, and `/transfer` exports everything as one file.
- Open source (MIT). Read it, change it, move it to another host. No vendor lock in.
- Only you can use it. It answers one Telegram chat id and ignores everyone else.
- Be aware that your messages are sent to the AI provider you choose, under that provider's terms.

**Money**
- It is built to run on free tiers: Telegram, Neon free plan, Render free plan, and free AI keys (Groq and others).
- The default and fallback models are free ones, so a default setup never spends money. No subscription, and at the time of writing the setup in this guide does not ask for a card (providers can change this).
- You only pay if you choose to: for example by picking a paid OpenRouter model, or upgrading a plan. Free tiers have limits and can change, so check each provider.

---

## Contents

1. [What it can do](#what-it-can-do)
2. [What you need](#what-you-need)
3. [Step 1: Create the Telegram bot](#step-1-create-the-telegram-bot)
4. [Step 2: Get an AI key](#step-2-get-an-ai-key)
5. [Step 3: Create the database on Neon](#step-3-create-the-database-on-neon)
6. [Step 4: Put the code on your own GitHub](#step-4-put-the-code-on-your-own-github)
7. [Step 5: Deploy on Render](#step-5-deploy-on-render)
8. [Step 6: Connect Telegram to Render (webhook)](#step-6-connect-telegram-to-render-webhook)
9. [Step 7: Find your chat id and lock the bot to you](#step-7-find-your-chat-id-and-lock-the-bot-to-you)
10. [Environment variables](#environment-variables)
11. [Optional extras](#optional-extras)
12. [Choosing models](#choosing-models)
13. [Commands](#commands)
14. [Ask for everything in plain words](#ask-for-everything-in-plain-words)
15. [Run it on your own computer and run the tests](#run-it-on-your-own-computer-and-run-the-tests)
16. [Limits](#limits)
17. [Troubleshooting](#troubleshooting)
18. [Security notes](#security-notes)
19. [Set it up by asking your AI assistant](#set-it-up-by-asking-your-ai-assistant)
20. [License](#license)

---

## What it can do

- **Plain asking.** No commands to learn. Say "remind me at 6 to call mom" or "search the web for the best budget laptops".
- **Chat with several AI providers.** Groq, OpenRouter, Gemini, Cerebras, Mistral and Cloudflare. You only need one key to start.
- **Auto mode (`/auto on`).** The bot picks a specialist model for each message (code, reasoning, research, writing) and tells you which one it used.
- **Lazy mode (`/lazy on`).** Low usage mode. Fixed rules pick a cheaper model and effort for each message, with no extra model call. Good for staying inside free limits.
- **Memory.** It saves important things you tell it and uses them in later replies. You can see and edit them with `/memory`.
- **Skills.** Make your own mini assistants in words, for example "create a skill called tldr that summarizes text into 3 bullets", then "use the tldr skill on ...".
- **Documents with styles.** Ask for a Word doc, PDF, presentation, CSV or text file. Say how it should look in plain words ("pastel", "like a newspaper", "dark green and gold") and it builds a matching style. Replies with a file are the file plus one short line.
- **Research.** "Research the pros and cons of solar panels" gives a cited brief (needs the Tavily key, see [Optional extras](#optional-extras)).
- **Diagrams.** "Draw a flowchart of how login works" returns an image. "Add a step for password reset" edits the last diagram.
- **Pictures.** "Draw me a picture of a fox in the snow" (needs the Cloudflare keys).
- **Files and media you send.** PDF, Word, PowerPoint, CSV, photos, voice notes and short videos.
- **Reminders and schedules.** One time ("remind me tomorrow at 8am to ...") or repeating ("every morning at 9 send me the news"). See the [time zone note](#limits).
- **To do list.** "Add buy milk to my todo list", "mark 2 as done".
- **Shortcuts.** "When I say standup, summarize my todos".
- **Safe typing indicator and replay.** Messages are saved before the bot answers. If the server restarts mid answer, the bot answers after it comes back.

---

## What you need

- A **Telegram** account (the phone app is fine).
- A **GitHub** account (free) to hold your copy of the code.
- A **Neon** account (free plan) for the database.
- A **Render** account (free plan) to run the bot.
- At least **one AI key**. Groq is the easiest, and it has a free tier with no card.
- About 30 minutes.

For running on your own computer you also need **Python 3.10 or newer** and **git**.

Free plans change. Check each site's pricing page for current limits before you rely on them.

---

## Step 1: Create the Telegram bot

1. Open Telegram and search for **@BotFather**. Open the chat with the verified account (blue check).
2. Send `/newbot`.
3. BotFather asks for a **name** (what people see, for example `My Assistant`). Send it.
4. BotFather asks for a **username**. It must end in `bot`, for example `my_assistant_123_bot`. If it is taken, try another.

**Name your bot whatever you like.** The BotFather name and username are entirely your choice. "botboot" is only the name of this project, not something your bot has to be called. The bot's name does not appear in any setting below.
5. BotFather replies with a **token**. It looks like `123456789:AAH...` (numbers, a colon, then letters). Copy it and keep it private. This is your `TELEGRAM_TOKEN`.
6. Optional: send `/setprivacy` to BotFather, pick your bot, and choose **Disable** only if you want the bot to read all messages in a group. For a private chat you can skip this.

If your token ever leaks, send `/revoke` to BotFather to get a new one.

---

## Step 2: Get an AI key

You need at least one. Groq is the default, so start there.

| Provider | Needed? | Where to sign up | Variable |
| --- | --- | --- | --- |
| Groq | Default, recommended | console.groq.com, then API Keys | `GROQ_API_KEY` |
| OpenRouter | Optional, also used for photo analysis and fallback | openrouter.ai/keys | `OPENROUTER_API_KEY` |
| Gemini | Optional | aistudio.google.com/apikey | `GEMINI_API_KEY` |
| Cerebras | Optional | cloud.cerebras.ai | `CEREBRAS_API_KEY` |
| Mistral | Optional | console.mistral.ai/api-keys | `MISTRAL_API_KEY` |
| Cloudflare Workers AI | Optional, for pictures | dash.cloudflare.com | `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` |

Groq steps: create an account, open **API Keys**, click **Create API Key**, name it, copy the key (it starts with `gsk_`). It is shown once.

Each provider has a free tier at the time of writing. Free tiers have rate limits and daily caps, and they can change.

---

## Step 3: Create the database on Neon

The bot needs a Postgres database. It creates its own tables the first time it starts, so you only need an empty database.

1. Go to **neon.tech** and sign up.
2. Create a **project** (any name, for example `botboot`). Pick the region closest to your Render region.
3. On the project dashboard, click **Connect** (or find **Connection string**).
4. Choose the **pooled** or direct connection string, either works. It looks like:
   `postgresql://USER:PASSWORD@ep-something.region.aws.neon.tech/neondb?sslmode=require`
5. Copy the whole string. This is your `DATABASE_URL`. It contains your password, so keep it private.

---

## Step 4: Put the code on your own GitHub

Render deploys from a GitHub repo.

1. On this repo's page, click **Fork** (top right) to copy it into your account. A fork of a public repo is public, which is fine because it holds no secrets. If you want a private copy, use the git commands below instead.
2. Your fork is now at `github.com/YOUR_USERNAME/botboot`.

Or from a terminal:

```bash
git clone https://github.com/wobruhqi-sys/botboot.git
cd botboot
```

then create your own empty repo on GitHub (it can be private, Render can still deploy it) and push to it.

---

## Step 5: Deploy on Render

1. Go to **render.com** and sign up (you can sign in with GitHub). Connect your GitHub account when asked.
2. Click **New**, then **Web Service**.
3. Pick your `botboot` repo and click **Connect**.
4. Fill in the settings exactly:

| Setting | Value |
| --- | --- |
| Name | anything, for example `botboot` (this becomes your URL) |
| Language | **Python 3** |
| Branch | `main` |
| Root Directory | leave empty |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `gunicorn app:app` |
| Instance Type | Free |

5. Under **Environment Variables**, add at least:
   - `TELEGRAM_TOKEN` (from Step 1)
   - `DATABASE_URL` (from Step 3)
   - `GROQ_API_KEY` (from Step 2)
   - `TELEGRAM_WEBHOOK_SECRET` (make up a long random string using only letters, numbers, `_` and `-`)
   - `ALLOWED_CHAT_ID` (you will fill this in Step 7; add a placeholder like `0` for now)
6. Click **Create Web Service**. The first deploy takes a few minutes. When the log says the service is live, open the URL Render shows (like `https://botboot.onrender.com`). Add `/health` to it. You should see `ok`.

Render's Python version defaults can change. If the build complains about Python, add an environment variable `PYTHON_VERSION` set to `3.11.9`.

**Free plan note.** A free Render web service goes to sleep after a while with no traffic, and wakes on the next request. Telegram retries messages, but the first reply can be slow. Reminders only fire while the service is awake. To keep it awake, point a free uptime pinger (for example UptimeRobot) at `https://YOUR-SERVICE.onrender.com/health` every 5 minutes. A ping to `/health` also checks for due reminders.

---

## Step 6: Connect Telegram to Render (webhook)

The bot receives messages at `POST /telegram`. You tell Telegram that address once. Replace the three values in capitals and open this in a terminal (macOS, Linux, or Windows PowerShell with `curl.exe`):

```bash
curl "https://api.telegram.org/botYOUR_TELEGRAM_TOKEN/setWebhook" \
  -d "url=https://YOUR-SERVICE.onrender.com/telegram" \
  -d "secret_token=YOUR_TELEGRAM_WEBHOOK_SECRET"
```

You should get `{"ok":true,"result":true,"description":"Webhook was set"}`.

- `secret_token` must be the exact same value as the `TELEGRAM_WEBHOOK_SECRET` variable on Render. The bot rejects calls without it.
- Check it any time: `https://api.telegram.org/botYOUR_TELEGRAM_TOKEN/getWebhookInfo`. Look at `url` and `last_error_message`.
- You do not need a terminal. You can paste the same address into a browser, but the secret token must be added: `https://api.telegram.org/botTOKEN/setWebhook?url=https://YOUR-SERVICE.onrender.com/telegram&secret_token=SECRET`. Do not share a link that contains your token.

---

## Step 7: Find your chat id and lock the bot to you

The bot only answers the chat id in `ALLOWED_CHAT_ID`. Everyone else is ignored. Without it set, the bot does not answer anyone.

Find your id:

- **Easy way:** in Telegram, message **@userinfobot**. It replies with your numeric `Id`.
- **Other way:** send any message to your own bot, then open `https://api.telegram.org/botYOUR_TELEGRAM_TOKEN/getUpdates` in a browser (only works while no webhook is set, so use the easy way after Step 6) and look for `"chat":{"id":123456789`.

Then on Render open your service, go to **Environment**, set `ALLOWED_CHAT_ID` to that number, and save. Render redeploys. Open your bot in Telegram, press **Start**, and say hello.

---

## Environment variables

Set these in Render under **Environment** (or in a local `.env` you export, see below). Never commit real values.

### Required

| Variable | Meaning | Example |
| --- | --- | --- |
| `TELEGRAM_TOKEN` | Bot token from BotFather | `123456789:AAH...` |
| `DATABASE_URL` | Neon Postgres connection string | `postgresql://user:pass@ep-x.neon.tech/neondb?sslmode=require` |
| `ALLOWED_CHAT_ID` | Your numeric Telegram id. Only this chat is answered | `123456789` |
| `GROQ_API_KEY` | Key for the default provider. Required unless you set `AI_PROVIDER` to another provider and give its key | `gsk_...` |

### Strongly recommended

| Variable | Meaning | Example |
| --- | --- | --- |
| `TELEGRAM_WEBHOOK_SECRET` | Random string. If set, the bot only accepts webhook calls that carry the same value (set it in `setWebhook` too) | `a-long-random_string-123` |

### Other AI providers (optional)

| Variable | Meaning | Default |
| --- | --- | --- |
| `AI_PROVIDER` | Provider used by default: `groq`, `openrouter`, `gemini`, `cerebras`, `mistral` | `groq` |
| `GROQ_MODEL` | Default Groq model | `openai/gpt-oss-120b` |
| `OPENROUTER_API_KEY` | OpenRouter key | none |
| `OPENROUTER_MODEL` | Default OpenRouter model, any slug, paid or free | `openrouter/free` |
| `GEMINI_API_KEY` | Google Gemini key | none |
| `GEMINI_MODEL` | Default Gemini model | `gemini-2.5-flash` |
| `CEREBRAS_API_KEY` | Cerebras key | none |
| `CEREBRAS_MODEL` | Default Cerebras model | `gpt-oss-120b` |
| `MISTRAL_API_KEY` | Mistral key | none |
| `MISTRAL_MODEL` | Default Mistral model | `mistral-small-latest` |
| `CLOUDFLARE_API_TOKEN` | Cloudflare Workers AI token (pictures, optional text models) | none |
| `CLOUDFLARE_ACCOUNT_ID` | Your Cloudflare account id | none |
| `CLOUDFLARE_MODEL` | Cloudflare text model, used only if you pick it with `/model cloudflare` | `@cf/qwen/qwen3-30b-a3b-fp8` |
| `IMAGE_MODEL` | Cloudflare image model | `@cf/black-forest-labs/flux-1-schnell` |
| `IMAGE_DAILY_LIMIT` | Your own cap on pictures per day | `100` |
| `VISION_MODELS` | Comma separated OpenRouter models tried for photo and video questions (free ones by default) | built in list |

### Tools and behavior (optional)

| Variable | Meaning | Default |
| --- | --- | --- |
| `TAVILY_API_KEY` | Enables web search, reading links and research briefs | none |
| `HYPERBROWSER_API_KEY` | Enables "open this website" and screenshots (asks your approval first) | none |
| `WHISPER_MODEL` | Voice note transcription model (uses your Groq key) | `whisper-large-v3` |
| `WHISPER_LANG` | Voice note language code | `en` |
| `CUSTOM_INSTRUCTIONS` | Standing instructions added to every conversation. You can also set them in chat | empty |
| `DEFAULT_EFFORT` | Reasoning effort at start: `low`, `medium`, `high` | `medium` |
| `DEFAULT_TEMP` | Temperature at start, 0 to 2 | `1` |
| `HISTORY_LIMIT` | How many recent messages the bot sends to the model | `12` |
| `KEEP_DAYS` | After this many days the bot offers to delete useless old messages (it always asks first, everything else is kept) | `30` |
| `MAX_PER_CHAT` | Not used for deleting any more, all messages stay searchable | `unlimited` |
| `MEM_MAX` | Maximum saved memories | `5000` |
| `LEARN_MODEL` | Set to `1` to let a model decide what to remember (uses more tokens) | off |

Local testing only: `NO_SCHEDULER=1` stops background threads (the tests set it).

---

## Optional extras

- **Web search and research:** make a free account at tavily.com, create an API key, set `TAVILY_API_KEY`.
- **Pictures:** make a Cloudflare account, open **Workers AI**, create an API token with Workers AI permission, and set `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`. The free daily allowance is shared with Cloudflare text models.
- **Open websites and screenshots:** sign up at hyperbrowser.ai, set `HYPERBROWSER_API_KEY`. The bot asks for your approval before every browser action.
- **Voice notes:** work with just your Groq key.
- **Photos and videos:** work with an OpenRouter key (the default vision models are free).

---

## Choosing models

- **Default is free.** The default provider is Groq, and the default and fallback OpenRouter models are all free ones (`OPENROUTER_FREE` near the top of `app.py`). A default setup never spends money.
- **Switch in chat.** `/model <name>` or `/model <provider>/<name>`. Say "list available models" in plain words to see what your keys offer. Say "which providers are ready" to see which keys are set.
- **Any OpenRouter model works, paid or free.** Use `/model openrouter/<slug>` (for example `/model openrouter/meta-llama/llama-3.3-70b-instruct`) or set `OPENROUTER_MODEL`. Paid models are charged to your own OpenRouter account, which is your choice and your cost.
- **Fallback.** If a model fails, the bot tries your other providers, and for OpenRouter it walks the free list.
- **Effort and temperature.** `/effort low|medium|high|off`, `/temp 0.7`. Always add a value. A bare `/effort` or `/temp` turns the setting off.

---

## Commands

Nine slash commands (plus `/start`, which shows help). Everything else is plain words.

| Command | What it does |
| --- | --- |
| `/help` | Shows what the bot can do |
| `/model <name>` | Switch model, or `/model <provider>/<name>` |
| `/effort low\|medium\|high\|off` | Reasoning effort |
| `/temp <0 to 2>\|off` | Temperature (creativity) |
| `/auto on\|off\|team` | Pick a specialist model automatically. `/auto label on\|off` shows or hides the label |
| `/lazy on\|off` | Low usage mode with cheaper settings per message |
| `/memory show\|search <word>\|forget <number>\|tidy\|clear` | See or edit what the bot remembers |
| `/transfer` | One file with everything the bot knows about you, to move to another agent |
| `/reset` | Clear chat history (saved notes stay) |

Shortcuts you create in words ("when I say standup, ...") also work as slash commands.

---

## Ask for everything in plain words

Examples you can copy:

**Think and write**
- "think carefully about whether I should rent or buy"
- "give me a deep answer about how vaccines work"
- "make a plan to learn Spanish in 3 months"
- "explain recursion like I am ten"
- "translate good morning to Hindi"
- "what is 12*(3+4)"
- "summarize our chat", "redo that"

**Web and files**
- "search the web for the latest Python release"
- Send a link and say "summarize"
- "research electric cars and give me a brief with sources"
- "make a PDF about the water cycle in a pastel style"
- "make a presentation about my startup idea, dark green and gold"
- "make a CSV of 10 healthy snacks with calories"
- "draw a flowchart of how a bill becomes law", then "add a step for the veto"
- "draw me a picture of a lighthouse at sunset"
- Send a PDF, Word, PowerPoint, CSV, photo or voice note and ask a question about it

**Reminders and shortcuts**
- "remind me at 6 to call mom"
- "remind me tomorrow at 8am to send the invoice"
- "every morning at 9 send me the news"
- "what reminders do I have", "cancel the water reminder"
- "when I say standup, summarize my todos"

**Memory and tasks**
- "remember that my sister's birthday is May 4"
- "what do you remember about me"
- "forget that I like tea"
- "add buy milk to my todo list", "what's on my todo list", "mark 2 as done"

**Skills**
- "what skills do you have"
- "create a skill called tldr that summarizes text into 3 bullets"
- "use the tldr skill on this: ..."
- "delete the tldr skill"

**Info and settings**
- "which model are you using", "list available models", "which providers are ready"
- "show my stats", "what time is it"
- "set my instructions to always answer in short sentences"
- "export our chat", "clean up old history"
- "run the command ls on the server" (safe read only commands run; risky ones ask your approval first)

---

## Run it on your own computer and run the tests

```bash
git clone https://github.com/wobruhqi-sys/botboot.git
cd botboot
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

**Run the tests** (they use fake data and need no keys or database):

```bash
python test_app.py
python test_image.py
python test_memory.py
```

Each should end with `OK`.

**Run the bot locally.** Telegram can only reach public addresses, so use a tunnel such as `ngrok http 5000` and register its https address with `setWebhook` (Step 6, using the tunnel address). Then:

```bash
export TELEGRAM_TOKEN="your token"
export DATABASE_URL="your neon connection string"
export ALLOWED_CHAT_ID="your chat id"
export GROQ_API_KEY="your groq key"
export TELEGRAM_WEBHOOK_SECRET="your secret"
gunicorn app:app --bind 0.0.0.0:5000
```

Use a separate test bot from BotFather for local work, so you never switch your live webhook by accident. Putting the exports in a file named `.env` is fine because `.gitignore` excludes it, but the app does not read `.env` by itself. Load it in your shell first (`set -a; source .env; set +a`).

---

## Limits

- **One user.** The bot answers only `ALLOWED_CHAT_ID`. In a group it answers only that person, and only when addressed.
- **One message at a time.** Messages are handled in order.
- **Files:** Telegram lets bots download files up to 20 MB. Documents over about 15 MB are refused. Short videos only.
- **Time zone.** Reminders and schedules use India Standard Time (IST, UTC+5:30), and the bot tells the model the time in IST. If you live elsewhere, say times in IST or edit the `IST` setting in `app.py`.
- **Free tiers.** Every provider has rate limits and daily caps. If you hit one, the bot tries another provider you set a key for.
- **Free Render sleeps.** See the free plan note in Step 5.
- **Restarts.** In memory items such as an unfinished multi step plan are lost on restart. Saved messages are replayed.
- **Pictures** have your own daily cap (`IMAGE_DAILY_LIMIT`) on top of Cloudflare's.

---

## Troubleshooting

**The bot does not reply at all.**
1. Open `https://YOUR-SERVICE.onrender.com/health`. It should say `ok`. If it times out, the free service was asleep, wait a minute and retry.
2. Open `https://api.telegram.org/botYOUR_TELEGRAM_TOKEN/getWebhookInfo`. The `url` must be your `/telegram` address. If `last_error_message` is set, read it (see below).
3. Check `ALLOWED_CHAT_ID` is your own numeric id (not your username, not the bot's id). A wrong id means the bot silently ignores you.
4. Look at Render, **Logs**, for errors.

**Webhook says `401` or `403` or "forbidden".** The `secret_token` in `setWebhook` does not match `TELEGRAM_WEBHOOK_SECRET`. Run `setWebhook` again with the same value.

**Webhook says "wrong response from the webhook" or `502`/`503`.** The service is sleeping, crashed, or still deploying. Check the Render logs and try again.

**Webhook says "Failed to resolve host".** The URL has a typo. It must be `https://NAME.onrender.com/telegram`.

**Build fails on Render.** Check the Build Command is exactly `pip install -r requirements.txt` and Root Directory is empty. If you see a Python version error, add `PYTHON_VERSION=3.11.9`.

**`psycopg2` or database connection errors.** The `DATABASE_URL` is wrong or has a missing `?sslmode=require`. Copy it again from Neon. Check that the Neon project is not paused.

**"AI SKIPPED" or "needs ... key" messages.** The key for that provider is missing or wrong. Say "which providers are ready" in the chat to see.

**Replies are slow or fail.** You hit a free rate limit. Wait, or add a second provider key. Try `/lazy on`.

**Pictures say the free allowance is used up.** Cloudflare's daily pool is spent. Try tomorrow.

**The bot answers twice or in the wrong order.** Run only one instance. Do not set the webhook from two places.

**I changed an environment variable and nothing happened.** Render redeploys on save. Wait for the deploy to go live.

---

## Security notes

- **Never commit keys.** Tokens, API keys and your database URL go only in Render environment variables (or your own shell). The `.gitignore` excludes `.env`.
- **Never paste keys into public places.** That means GitHub issues, Discord, forums, screenshots, and AI chat tools you do not trust. If you do, revoke the key right away and make a new one.
- **Keep `TELEGRAM_WEBHOOK_SECRET` and `ALLOWED_CHAT_ID` set.** They stop strangers from using your bot and your keys.
- The `/sh` and "run the command" feature runs on your server and hides secret environment variables, but treat it as powerful. Only you can use it.
- If you add personal text to your copy, make it a private repo.
- If a key leaks: revoke it at the provider, create a new one, update Render.

---

## Set it up by asking your AI assistant

You can have any AI assistant (ChatGPT, Claude, Gemini, Copilot, or a coding assistant in your editor) walk you through the whole setup. Copy the prompt below, replace `12312413231` with the repo owner's GitHub name, and paste it into the assistant.

> I want to set up the open source project at https://github.com/wobruhqi-sys/botboot (a personal Telegram AI assistant). Please read its README.md first. My bot can have any name and username I like ("botboot" is just the project name), so let me pick them. Use only what the README says plus the current docs of each service.
>
> Walk me through the setup one small step at a time, and wait for me to say "done" before the next step. I am a beginner, so tell me exactly what to click and what I should see. Cover, in order: creating the Telegram bot with BotFather, getting an AI key (start with Groq), creating the Neon database and its connection string, putting the code on my own GitHub, deploying on Render with the exact build command, start command and environment variables from the README, registering the Telegram webhook with a secret token, and finding my Telegram chat id for ALLOWED_CHAT_ID.
>
> Secrets rule: never ask me to paste a token, API key, database URL or password into this chat. Instead tell me which variable it is, where to find it, and have me paste it only into the Render environment settings (or my own terminal). When a command needs a secret, show the command with obvious placeholders like YOUR_TELEGRAM_TOKEN, and I will fill them in myself. If I ever paste a secret by mistake, tell me to revoke it and make a new one.
>
> When setup is done, help me test it by sending my bot a message, and help me fix any errors using the Troubleshooting section.

**Warning:** do not paste real keys, tokens or database URLs into any AI chat, GitHub issue, forum or screenshot. Put them only in your host's environment settings. Even private chats can be logged.

---

## License

MIT. See the [LICENSE](LICENSE) file. You can use, change and share this project, including for commercial use, as long as you keep the copyright and license notice. It is provided as is, with no warranty. You are responsible for the costs of any paid services you connect.
