# JARVIS — a self‑hosted AI agent for a small IT business

> 개인 서버에서 24시간 도는 업무 자동화 에이전트 · [한국어 README](README.ko.md)

A personal assistant that runs on my own server PC and handles the daily back‑office work of a small PC/network business — **from a voice message on my phone to a finished, stamped quotation spreadsheet.**

"Write a quote for OO Corp: i5‑14400F, B760M board, two 16 GB DDR5 sticks" → JARVIS looks up live retail prices, checks part compatibility, adds labor cost and VAT, and fills the company's real Excel quotation form — ready for approval.

![JARVIS mobile UI](design/jarvis-design-board.png)

## What it does

- **Natural‑language agent** — an LLM (via Codex CLI with a strict `--output-schema`) turns chat into structured `{reply, actions}`; the server **validates every action before executing it** (schedule, to‑dos, payment checklist, quotes, inventory)
- **Quotation pipeline** — live price lookup from a Korean PC retailer (search → parse → product matching, 6‑hour cache, rate limiting, price history, ±30% jump / sold‑out warnings); CPU↔board socket and board↔RAM DDR checks; automatic cooler labor cost; VAT with `ROUNDDOWN`; fills an `.xlsx` template with logo and company seal; blocks approval when any price is unconfirmed (never silently ₩0)
- **Inventory** — stock in/out, weighted average cost, low‑stock alerts, full edit/audit history, Excel import/export, chat commands ("2× RTX 5070 arrived")
- **Local voice input** — Whisper runs fully on‑device (MLX on Apple Silicon ≈1 s, faster‑whisper on CPU ≈5 s); domain glossary and number/model‑name correction ("RTX 5072개" → "RTX 5070 ×2"). Audio never leaves the machine
- **Google Calendar** — OAuth (PKCE, loopback) with two‑way sync and conflict checks
- **Two front‑ends** — a mobile PWA (React) and a 3‑column HUD dashboard for the server PC, sharing the same API

## Architecture

```
Phone (PWA) ──Tailscale HTTPS──▶ FastAPI server (127.0.0.1 only)
                                   ├─ agent.py      LLM → validated actions
                                   ├─ quote*.py     pricing · compatibility · xlsx
                                   ├─ inventory.py  SQLite
                                   ├─ stt.py        local Whisper
                                   └─ gcal.py       Google Calendar sync
```

Security by default: the server binds to localhost only, the phone reaches it through Tailscale Serve (HTTPS), access is token‑gated, no port forwarding.

## Stack

Python · FastAPI · SQLite · openpyxl · BeautifulSoup · MLX / faster‑whisper · React 18 · Vite · TypeScript · Windows + WSL2 · Tailscale

## Run

```sh
./dev.sh   # API :8080 + mobile app :5180 + PC HUD :5181/pc/
cd server && .venv/bin/python -m unittest discover -s tests   # 45 tests
```

Config: `server/.env.example`. Calendar setup and server deployment steps are in [README.ko.md](README.ko.md).

> Company details in this repo (issuer names, business numbers, bank accounts, logo/seal images) are **placeholders** — real data is kept out of version control.
