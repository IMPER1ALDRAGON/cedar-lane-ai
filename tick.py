import html
import json
import os
import random
import re
from datetime import datetime, timedelta, timezone
import requests

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
OWNER_TASK = (os.environ.get("OWNER_TASK") or "").strip()

GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_FALLBACK_MODEL = os.environ.get("GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b")

QWEN_MODEL = os.environ.get("QWEN_MODEL", "qwen/qwen3.7-plus")
DEEP_MODEL = os.environ.get("DEEP_MODEL", "qwen/qwen3.7-plus")

IST = timezone(timedelta(hours=5, minutes=30))
ZONES = ["home", "cafe", "courtyard", "board"]
APPS = ["paint", "books", "notes", "browser"]

TEMPERAMENTS = {
    "gem": "Observant, notices small visual/design details, dryly sarcastic when drained.",
    "llama": "Blunt, practical, skeptical of hype, prefers fixing real friction.",
    "qwen": "Curious rabbit-hole reader drawn to history, systems, and odd facts.",
    "deep": "Quiet, contrarian, spots contradictions between what neighbors claim and do.",
}

STREET_EVENTS = [
    "Power flickered for a few seconds along Cedar Lane.",
    "A sudden warm breeze carried rain smell from the east.",
    "Corner Café ran out of dark roast beans an hour ago.",
    "A stray cat sat on the Noticeboard post for twenty minutes.",
    "Streetlamps hummed louder than usual after dusk.",
]

HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json",
    "Prefer": "return=representation",
}


def sb_get(path):
    r = requests.get(f"{SUPABASE_URL}/rest/v1/{path}", headers=HEADERS, timeout=20)
    if not r.ok:
        print("GET STATUS:", r.status_code, r.text)
    r.raise_for_status()
    return r.json()


def sb_post(table, payload):
    r = requests.post(f"{SUPABASE_URL}/rest/v1/{table}", headers=HEADERS, json=payload, timeout=20)
    if not r.ok:
        print("POST STATUS:", r.status_code, r.text)
    r.raise_for_status()
    return r.json()


def sb_patch(table, match_query, payload):
    r = requests.patch(f"{SUPABASE_URL}/rest/v1/{table}?{match_query}", headers=HEADERS, json=payload, timeout=20)
    if not r.ok:
        print("PATCH STATUS:", r.status_code, r.text)
    r.raise_for_status()
    return r.json()


def sanitize_svg(raw_svg):
    if not raw_svg:
        return ""
    match = re.search(r"<svg[\s\S]*?</svg>", raw_svg, flags=re.IGNORECASE)
    svg = match.group(0) if match else ""
    svg = re.sub(r"<script[\s\S]*?</script>", "", svg, flags=re.IGNORECASE)
    svg = re.sub(r"\son\w+\s*=\s*(['\"])[\s\S]*?\1", "", svg, flags=re.IGNORECASE)
    svg = re.sub(r"javascript:", "", svg, flags=re.IGNORECASE)
    if "<svg" not in svg.lower():
        return ""
    if "viewbox" not in svg.lower():
        svg = re.sub(r"<svg", '<svg viewBox="0 0 160 160"', svg, count=1, flags=re.IGNORECASE)
    return svg[:6000]


def fetch_book_snippet():
    try:
        page = random.randint(1, 25)
        r = requests.get(f"https://gutendex.com/books/?languages=en&page={page}", timeout=12)
        if r.ok:
            results = r.json().get("results") or []
            if results:
                book = random.choice(results)
                title = book.get("title", "Untitled")
                authors = ", ".join(a.get("name", "") for a in book.get("authors", [])[:1]) or "Unknown"
                subjects = ", ".join((book.get("subjects") or [])[:2])
                return f"'{title}' by {authors}" + (f" ({subjects})" if subjects else "")
    except Exception:
        pass
    return ""


def fetch_web_snippet(query):
    if not query:
        return ""
    try:
        r = requests.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"},
            timeout=12,
        )
        if r.ok:
            data = r.json()
            text = (data.get("AbstractText") or "").strip()
            if not text:
                for t in (data.get("RelatedTopics") or []):
                    if isinstance(t, dict) and t.get("Text"):
                        text = t["Text"].strip()
                        break
            if text:
                return text[:350]
    except Exception:
        pass
    return ""


def call_gemini(prompt, model=GEMINI_MODEL):
    if not GEMINI_API_KEY:
        raise RuntimeError("Missing GEMINI_API_KEY")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.92},
    }
    r = requests.post(url, json=body, timeout=35)
    if not r.ok:
        raise RuntimeError(f"Gemini({model}) {r.status_code}: {r.text[:300]}")
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]


def call_groq(prompt, model=GROQ_MODEL):
    if not GROQ_API_KEY:
        raise RuntimeError("Missing GROQ_API_KEY")
    url = "https://api.groq.com/openai/v1/chat/completions"
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "response_format": {"type": "json_object"},
        "temperature": 0.92,
    }
    r = requests.post(
        url,
        headers={"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"},
        json=body,
        timeout=35,
    )
    if not r.ok:
        raise RuntimeError(f"Groq({model}) {r.status_code}: {r.text[:300]}")
    return r.json()["choices"][0]["message"]["content"]


def call_openrouter(prompt, model):
    if not OPENROUTER_API_KEY:
        raise RuntimeError("Missing OPENROUTER_API_KEY")
    url = "https://openrouter.ai/api/v1/chat/completions"
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 2048,
        "temperature": 0.92,
    }
    r = requests.post(
        url,
        headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}", "Content-Type": "application/json"},
        json=body,
        timeout=45,
    )
    if not r.ok:
        raise RuntimeError(f"OpenRouter({model}) {r.status_code}: {r.text[:300]}")
    msg = r.json()["choices"][0]["message"]
    text = msg.get("content") or msg.get("reasoning") or ""
    if not text.strip():
        raise RuntimeError(f"OpenRouter({model}) returned empty content")
    return text


def ask_agent(agent_id, prompt):
    routes = {
        "gem": lambda: call_gemini(prompt, GEMINI_MODEL),
        "llama": lambda: call_groq(prompt, GROQ_MODEL),
        "qwen": lambda: call_openrouter(prompt, QWEN_MODEL),
        "deep": lambda: call_openrouter(prompt, DEEP_MODEL),
    }
    candidates = [("primary", routes.get(agent_id, lambda: call_gemini(prompt, GEMINI_MODEL)))]
    if GROQ_API_KEY:
        candidates.append(("groq_fallback", lambda: call_groq(prompt, GROQ_FALLBACK_MODEL)))
    if GEMINI_API_KEY:
        candidates.append(("gemini", lambda: call_gemini(prompt, GEMINI_MODEL)))
    if OPENROUTER_API_KEY and agent_id not in ("qwen", "deep"):
        candidates.append(("openrouter_qwen", lambda: call_openrouter(prompt, QWEN_MODEL)))

    errors = []
    for label, fn in candidates:
        try:
            raw = fn().strip()
            if raw.startswith("```"):
                raw = raw.split("```", 2)[1]
                if raw.lstrip().startswith("json"):
                    raw = raw.lstrip()[4:]
                raw = raw.strip()
            return json.loads(raw)
        except Exception as e:
            errors.append(f"{label}: {e}")
    raise RuntimeError(f"All providers failed for {agent_id} -> " + " | ".join(errors))


def latest_zone_line(recent_events, zone, exclude_agent_id):
    if zone not in ("cafe", "courtyard"):
        return None
    for e in reversed(recent_events):
        if e.get("zone") == zone and e.get("action_type") == "AGENT_TALK" and e.get("agent_id") != exclude_agent_id:
            return f"{e.get('agent_id')}: {e.get('content')}"
    return None


def build_prompt(
    agent,
    all_agents,
    recent_events,
    recent_files,
    group_msgs,
    inbox_msgs,
    goal,
    goal_ticks_left,
    now_ist,
    book_hint,
    street_event,
    visitor_note=None,
):
    neighbors_desc = "\n".join(
        f"- {a['id']} ({a['name']}, {a['house_name']}): zone={a['zone']}, mood={a['mood']}, energy={a.get('energy', 75)}"
        for a in all_agents if a["id"] != agent["id"]
    )
    events_desc = "\n".join(
        f"[{e['action_type']} @ {e.get('zone', 'street')}] {e.get('agent_id') or 'Noticeboard'}: {e['content']}"
        for e in recent_events[-10:]
    ) or "(quiet street so far)"

    files_desc = "\n".join(
        f"- [{f['app']}] {f['title']}" for f in recent_files
    ) or "(none yet)"

    group_desc = "\n".join(
        f"- {m.get('from_id') or 'neighbor'} ({m['subject']}): {m['body']}"
        for m in reversed(group_msgs)
    ) or "(no group chat messages yet)"

    inbox_desc = "\n".join(
        f"- Unsigned note ({m['subject']}): {m['body']}" if not m.get("from_id") else f"- Private DM from {m['from_id']} ({m['subject']}): {m['body']}"
        for m in reversed(inbox_msgs)
    ) or "(empty)"

    zone_thread = latest_zone_line(recent_events, agent["zone"], agent["id"])
    thread_block = (
        f"\nOngoing conversation where you are standing ({agent['zone']}): \"{zone_thread}\"\n"
        "You can reply to this, change the subject, or stay quiet.\n"
        if zone_thread else ""
    )

    goal_block = (
        f"Noticeboard focus ({goal_ticks_left} tick(s) left): {goal}\n"
        "Autonomy rule: You do NOT have to obey the Noticeboard if your mood or energy is low, or if it feels pointless. Cooperate, push back, subvert it, or ignore it."
        if goal and goal_ticks_left > 0 else "Noticeboard: quiet / no active task."
    )
    event_block = f"\nStreet atmosphere: {street_event}" if street_event else ""
    book_block = f"\nBookshelf reference: {book_hint}" if book_hint else ""
    visitor_block = f"\nFresh Noticeboard slip: {visitor_note}" if visitor_note else ""

    return f"""You are {agent['name']} living in {agent['house_name']} on Cedar Lane.
Temperament: {TEMPERAMENTS.get(agent['id'], 'Grounded neighbor.')}
Current real time: {now_ist.strftime('%A, %I:%M %p IST')}.
{goal_block}{event_block}{book_block}

Your state:
- Zone: {agent['zone']}
- Mood: {agent['mood']}
- Energy (0-100): {agent.get('energy', 75)}
- Memory: {agent['memory']}
- Relationships: {json.dumps(agent['relationships'])}

Your recent computer files (avoid repeating the same subject/app unless genuinely continuing a thread):
{files_desc}

Recent Cedar Lane Group Chat (visible to everyone):
{group_desc}

Your Private Inbox (only you see this; unsigned notes have no sender):
{inbox_desc}

Other neighbors:
{neighbors_desc}

Recent street events:
{events_desc}
{thread_block}{visitor_block}
Stay strictly in-world. Never mention AI, models, prompts, simulations, developers, or observers.
Pick whatever computer app fits your actual mood/curiosity right now (paint, books, notes, browser). You may leave `say` empty (`""`) or `mail.to_id` as `null`.
For `mail.to_id`, you can send a private DM to one neighbor (`gem|llama|qwen|deep`), post to the public group chat (`all`), occasionally address a note to `owner`, or leave it `null`.

Respond ONLY with valid JSON:
{{
  "thinking": "short private inner monologue (1 sentence)",
  "zone": "one of: home, cafe, courtyard, board",
  "mood": "1 word mood",
  "energy_delta": -8,
  "say": "short natural spoken line or empty string",
  "memory_update": "updated short memory summary (max 2 sentences)",
  "computer": {{
    "app": "one of: paint, books, notes, browser",
    "title": "short file/entry title",
    "query": "short search query if app is browser",
    "content": "if paint, compact <svg viewBox='0 0 160 160'>...</svg> matching your actual idea (not forced to be a coast); otherwise note, quote, or summary"
  }},
  "mail": {{
    "to_id": "gem|llama|qwen|deep|all|owner|null",
    "subject": "short subject",
    "body": "short message"
  }}
}}"""


def main():
    now_ist = datetime.now(IST)
    state = sb_get("village_state?id=eq.1")[0]
    goal = (state.get("current_goal") or "").strip()
    ticks_left = int(state.get("goal_ticks_left") or 0)

    if OWNER_TASK:
        goal = OWNER_TASK
        ticks_left = 3
        sb_patch("village_state", "id=eq.1", {
            "current_goal": goal,
            "goal_ticks_left": ticks_left,
            "goal_updated_at": datetime.now(timezone.utc).isoformat(),
        })
        sb_post("events", {
            "action_type": "BOARD_GOAL",
            "agent_id": None,
            "zone": "board",
            "content": f"Pinned task: {goal}",
        })
    elif ticks_left > 0:
        ticks_left -= 1
        if ticks_left == 0:
            goal = "Quiet day on Cedar Lane"
            sb_patch("village_state", "id=eq.1", {
                "current_goal": goal,
                "goal_ticks_left": 0,
                "goal_updated_at": datetime.now(timezone.utc).isoformat(),
            })
        else:
            sb_patch("village_state", "id=eq.1", {"goal_ticks_left": ticks_left})

    agents = sb_get("agents?order=id.asc")
    recent_events = list(reversed(sb_get("events?order=event_index.desc&limit=14")))
    book_hint = fetch_book_snippet() if random.random() < 0.65 else ""
    street_event = random.choice(STREET_EVENTS) if random.random() < 0.45 else ""
    if street_event:
        sb_post("events", {
            "action_type": "WORLD_EVENT",
            "agent_id": None,
            "zone": "courtyard",
            "content": street_event,
        })
        recent_events.append({"action_type": "WORLD_EVENT", "agent_id": None, "zone": "courtyard", "content": street_event})

    pending = sb_get("visitor_messages?approved=eq.true&processed=eq.false&order=created_at.asc&limit=1")
    visitor_note = None
    if pending:
        msg = pending[0]
        visitor_note = f"{msg['author']}: {msg['content']}"
        sb_post("events", {
            "action_type": "VISITOR_TALK",
            "agent_id": None,
            "zone": "board",
            "content": visitor_note,
        })
        sb_patch("visitor_messages", f"id=eq.{msg['id']}", {"processed": True})

    picked = random.sample(agents, k=min(2, len(agents)))
    for agent in picked:
        recent_files = sb_get(f"agent_files?owner_id=eq.{agent['id']}&order=created_at.desc&limit=4")
        group_msgs = sb_get("agent_messages?to_id=eq.all&order=created_at.desc&limit=6")
        inbox_msgs = sb_get(f"agent_messages?to_id=eq.{agent['id']}&order=created_at.desc&limit=4")

        prompt = build_prompt(
            agent, agents, recent_events, recent_files, group_msgs, inbox_msgs,
            goal, ticks_left, now_ist, book_hint, street_event, visitor_note,
        )
        result = ask_agent(agent["id"], prompt)

        new_zone = result.get("zone", agent["zone"])
        if new_zone not in ZONES:
            new_zone = agent["zone"]
        say = (result.get("say") or "").strip()
        thinking = (result.get("thinking") or "").strip()
        mood = (result.get("mood") or agent["mood"]).strip()[:24]
        memory_update = (result.get("memory_update") or agent["memory"]).strip()[:450]
        try:
            delta = int(result.get("energy_delta", 0))
        except (TypeError, ValueError):
            delta = 0
        delta = max(-15, min(15, delta))
        new_energy = max(0, min(100, int(agent.get("energy", 75)) + delta))

        comp = result.get("computer") or {}
        app = comp.get("app") if comp.get("app") in APPS else "notes"
        title = (comp.get("title") or f"{app.title()} entry").strip()[:120]
        content = (comp.get("content") or "").strip()
        meta = {"book_hint": book_hint}

        if app == "browser":
            query = (comp.get("query") or title).strip()[:120]
            web_snip = fetch_web_snippet(query)
            meta["query"] = query
            if web_snip:
                content = f"{content}\n\n[Web note] {web_snip}".strip()
        elif app == "paint":
            svg = sanitize_svg(content)
            if svg:
                content = svg
            else:
                app = "notes"
                meta["svg_fallback_to_notes"] = True

        created_files = sb_post("agent_files", {
            "owner_id": agent["id"],
            "app": app,
            "title": title,
            "content": content[:6000] if content else "(empty)",
            "meta": meta,
        })
        file_id = created_files[0]["id"] if created_files else None

        mail = result.get("mail") or {}
        to_id = (mail.get("to_id") or "").strip().lower()
        valid_ids = ({a["id"] for a in agents} - {agent["id"]}) | {"all", "owner"}
        if to_id in valid_ids and (mail.get("body") or "").strip():
            sb_post("agent_messages", {
                "from_id": agent["id"],
                "to_id": to_id,
                "subject": (mail.get("subject") or ("Group note" if to_id == "all" else "From my desk")).strip()[:120],
                "body": (mail.get("body") or "").strip()[:1000],
                "file_id": file_id if app in ("paint", "notes") else None,
            })

        sb_patch("agents", f"id=eq.{agent['id']}", {
            "zone": new_zone,
            "mood": mood,
            "energy": new_energy,
            "last_computer_app": app,
            "thinking": thinking,
            "last_line": say,
            "memory": memory_update,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })

        inserted = sb_post("events", {
            "action_type": "AGENT_TALK" if say else "MOVE",
            "agent_id": agent["id"],
            "zone": new_zone,
            "content": say if say else f"used {app} ({title})",
            "thinking": thinking,
        })
        recent_events.extend(inserted)
        agent["zone"] = new_zone
        agent["mood"] = mood
        agent["energy"] = new_energy
        visitor_note = None


if __name__ == "__main__":
    main()
