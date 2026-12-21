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
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_FALLBACK_MODEL = os.environ.get("GROQ_FALLBACK_MODEL", "llama-3.1-8b-instant")
QWEN_MODEL = os.environ.get("QWEN_MODEL", "qwen/qwen3.7-plus")
DEEP_MODEL = os.environ.get("DEEP_MODEL", "qwen/qwen3.7-plus")

IST = timezone(timedelta(hours=5, minutes=30))
ZONES = ["home", "cafe", "courtyard", "board"]
APPS = ["paint", "books", "notes", "browser"]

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
        r = requests.get("https://gutendex.com/books/?languages=en&page=1", timeout=12)
        if r.ok:
            results = r.json().get("results") or []
            if results:
                book = random.choice(results[:15])
                title = book.get("title", "Public Domain Reader")
                authors = ", ".join(a.get("name", "") for a in book.get("authors", [])[:1]) or "Unknown"
                subjects = ", ".join((book.get("subjects") or [])[:2])
                return f"'{title}' by {authors}" + (f" (themes: {subjects})" if subjects else "")
    except Exception:
        pass
    return "A worn paperback on the windowsill about quiet coastal mornings."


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
                topics = data.get("RelatedTopics") or []
                for t in topics:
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
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.85},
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
        "temperature": 0.85,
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
        "temperature": 0.85,
    }
    r = requests.post(
        url,
        headers={"Authorization": f"Bearer {OPENROUTER_API_KEY}", "Content-Type": "application/json"},
        json=body,
        timeout=45,
    )
    if not r.ok:
        raise RuntimeError(f"OpenRouter({model}) {r.status_code}: {r.text[:300]}")
    return r.json()["choices"][0]["message"]["content"]


def ask_agent(agent_id, prompt):
    routes = {
        "gem": lambda: call_gemini(prompt, GEMINI_MODEL),
        "llama": lambda: call_groq(prompt, GROQ_MODEL),
        "qwen": lambda: call_openrouter(prompt, QWEN_MODEL),
        "deep": lambda: call_openrouter(prompt, DEEP_MODEL),
    }
    candidates = [("primary", routes.get(agent_id, lambda: call_gemini(prompt, GEMINI_MODEL)))]
    if GEMINI_API_KEY:
        candidates.append(("gemini", lambda: call_gemini(prompt, GEMINI_MODEL)))
    if OPENROUTER_API_KEY:
        candidates.append(("openrouter_qwen", lambda: call_openrouter(prompt, QWEN_MODEL)))
    if GROQ_API_KEY:
        candidates.append(("groq_fallback", lambda: call_groq(prompt, GROQ_FALLBACK_MODEL)))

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


def build_prompt(agent, all_agents, recent_events, goal, now_ist, book_hint, visitor_note=None):
    neighbors_desc = "\n".join(
        f"- {a['id']} ({a['name']}, {a['house_name']}): zone={a['zone']}, mood={a['mood']}, energy={a.get('energy', 75)}"
        for a in all_agents if a["id"] != agent["id"]
    )
    events_desc = "\n".join(
        f"[{e['action_type']} @ {e.get('zone', 'street')}] {e.get('agent_id') or 'Noticeboard'}: {e['content']}"
        for e in recent_events
    ) or "(quiet street so far)"

    visitor_block = f"\nNew note on the Noticeboard: {visitor_note}\n" if visitor_note else ""

    return f"""You are {agent['name']} living in {agent['house_name']} on Cedar Lane, a neighborhood of 4 neighbors.
Current real time: {now_ist.strftime('%A, %I:%M %p IST')}.
Street focus: {goal}

Your state:
- Zone: {agent['zone']}
- Mood: {agent['mood']}
- Energy (0-100): {agent.get('energy', 75)}
- Memory: {agent['memory']}
- Relationships: {json.dumps(agent['relationships'])}
- Bookshelf reference available today: {book_hint}

Other neighbors:
{neighbors_desc}

Recent street events:
{events_desc}
{visitor_block}
Live naturally as a neighbor with your own home computer (Paint, Books, Notes, Browser, Inbox). Never mention being an AI, a simulation, prompts, or an observer.
You can stay home, walk to the Corner Café, Courtyard, or Noticeboard, use one app on your computer, and optionally send a short note or small gift to a neighbor (one of: gem, llama, qwen, deep, or null).

Respond ONLY with valid JSON:
{{
  "thinking": "short private inner monologue (1 sentence)",
  "zone": "one of: home, cafe, courtyard, board",
  "mood": "1 word mood",
  "energy_delta": -10,
  "say": "short natural line spoken aloud (or empty string)",
  "memory_update": "updated short memory summary (max 2 sentences)",
  "computer": {{
    "app": "one of: paint, books, notes, browser",
    "title": "short file/entry title",
    "query": "optional short web search query if app is browser",
    "content": "if app is paint, a compact <svg viewBox='0 0 160 160'>...</svg> sketch using your house color {agent['color']}; otherwise a short note, quote, or summary"
  }},
  "mail": {{
    "to_id": "gem|llama|qwen|deep|null",
    "subject": "short subject",
    "body": "short message or gift note"
  }}
}}"""


def main():
    now_ist = datetime.now(IST)
    state = sb_get("village_state?id=eq.1")[0]
    goal = state["current_goal"]

    if OWNER_TASK:
        goal = OWNER_TASK
        sb_patch("village_state", "id=eq.1", {"current_goal": goal})
        sb_post("events", {
            "action_type": "BOARD_GOAL",
            "agent_id": None,
            "zone": "board",
            "content": f"Pinned task: {goal}",
        })

    agents = sb_get("agents?order=id.asc")
    recent_events = list(reversed(sb_get("events?order=event_index.desc&limit=10")))
    book_hint = fetch_book_snippet()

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
        prompt = build_prompt(agent, agents, recent_events, goal, now_ist, book_hint, visitor_note)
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
            if not svg:
                c = html.escape(agent.get("color") or "#c96f8f")
                svg = (
                    f'<svg viewBox="0 0 160 160" xmlns="http://www.w3.org/2000/svg">'
                    f'<rect width="160" height="160" rx="12" fill="#182026"/>'
                    f'<circle cx="80" cy="80" r="34" fill="{c}" opacity="0.9"/>'
                    f'<circle cx="80" cy="80" r="10" fill="#f5efe6"/>'
                    f"</svg>"
                )
            content = svg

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
        valid_ids = {a["id"] for a in agents} - {agent["id"]}
        if to_id in valid_ids and (mail.get("body") or "").strip():
            sb_post("agent_messages", {
                "from_id": agent["id"],
                "to_id": to_id,
                "subject": (mail.get("subject") or "From my desk").strip()[:120],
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

        event_payload = {
            "action_type": "AGENT_TALK" if say else "MOVE",
            "agent_id": agent["id"],
            "zone": new_zone,
            "content": say if say else f"used {app} ({title})",
            "thinking": thinking,
        }
        inserted = sb_post("events", event_payload)
        recent_events.extend(inserted)
        agent["zone"] = new_zone
        agent["mood"] = mood
        agent["energy"] = new_energy
        visitor_note = None


if __name__ == "__main__":
    main()
