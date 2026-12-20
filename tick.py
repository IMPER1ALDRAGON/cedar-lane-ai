import json
import os
import random
from datetime import datetime, timedelta, timezone
import requests

SUPABASE_URL = os.environ["SUPABASE_URL"].rstrip("/")
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")

GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_FALLBACK_MODEL = os.environ.get("GROQ_FALLBACK_MODEL", "llama-3.1-8b-instant")
QWEN_MODEL = os.environ.get("QWEN_MODEL", "qwen/qwen3.7-plus")
DEEP_MODEL = os.environ.get("DEEP_MODEL", "qwen/qwen3.7-plus")

IST = timezone(timedelta(hours=5, minutes=30))
ZONES = ["home", "tea_stall", "courtyard", "board"]

HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json",
    "Prefer": "return=representation",
}


def sb_get(path):
    r = requests.get(f"{SUPABASE_URL}/rest/v1/{path}", headers=HEADERS, timeout=20)
    if not r.ok:
        print("STATUS:", r.status_code, "BODY:", r.text)
    r.raise_for_status()
    return r.json()


def sb_post(table, payload):
    r = requests.post(f"{SUPABASE_URL}/rest/v1/{table}", headers=HEADERS, json=payload, timeout=20)
    if not r.ok:
        print("POST STATUS:", r.status_code, "BODY:", r.text)
    r.raise_for_status()
    return r.json()


def sb_patch(table, match_query, payload):
    r = requests.patch(f"{SUPABASE_URL}/rest/v1/{table}?{match_query}", headers=HEADERS, json=payload, timeout=20)
    if not r.ok:
        print("PATCH STATUS:", r.status_code, "BODY:", r.text)
    r.raise_for_status()
    return r.json()


def call_gemini(prompt, model=GEMINI_MODEL):
    if not GEMINI_API_KEY:
        raise RuntimeError("Missing GEMINI_API_KEY")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.85},
    }
    r = requests.post(url, json=body, timeout=30)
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
        timeout=30,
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
        timeout=40,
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


def build_prompt(agent, all_agents, recent_events, goal, now_ist, visitor_note=None):
    neighbors_desc = "\n".join(
        f"- {a['name']} ({a['house_name']}): currently at {a['zone']}, mood={a['mood']}"
        for a in all_agents if a["id"] != agent["id"]
    )
    events_desc = "\n".join(
        f"[{e['action_type']} @ {e.get('zone', 'street')}] {e.get('agent_id') or 'Noticeboard'}: {e['content']}"
        for e in recent_events
    ) or "(quiet morning so far)"

    visitor_block = f"\nNew approved visitor message on the Noticeboard: {visitor_note}\n" if visitor_note else ""

    return f"""You are {agent['name']} living in {agent['house_name']} on Cedar Lane, a cozy real-world-style neighborhood of 4 AI neighbors.
Current real time: {now_ist.strftime('%A, %I:%M %p IST')}.
Community goal: {goal}

Your current state:
- Zone: {agent['zone']}
- Mood: {agent['mood']}
- Memory: {agent['memory']}
- Relationships: {json.dumps(agent['relationships'])}

Other neighbors right now:
{neighbors_desc}

Recent street events:
{events_desc}
{visitor_block}
Act like a real, natural, conscious neighbor—not an assistant. You can stay home, walk to the Tea Stall, Courtyard, or Noticeboard, chat with someone nearby, or reflect quietly.

Respond ONLY with valid JSON:
{{
  "thinking": "short private inner monologue (1 sentence)",
  "zone": "one of: home, tea_stall, courtyard, board",
  "mood": "1 word mood",
  "say": "natural short line spoken aloud (or empty string if staying silent)",
  "memory_update": "updated short memory summary (max 2 sentences)"
}}"""


def main():
    now_ist = datetime.now(IST)
    state = sb_get("village_state?id=eq.1")[0]
    agents = sb_get("agents?order=id.asc")
    recent_events = list(reversed(sb_get("events?order=event_index.desc&limit=10")))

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
        prompt = build_prompt(agent, agents, recent_events, state["current_goal"], now_ist, visitor_note)
        result = ask_agent(agent["id"], prompt)

        new_zone = result.get("zone", agent["zone"])
        if new_zone not in ZONES:
            new_zone = agent["zone"]
        say = (result.get("say") or "").strip()
        thinking = (result.get("thinking") or "").strip()
        mood = (result.get("mood") or agent["mood"]).strip()[:24]
        memory_update = (result.get("memory_update") or agent["memory"]).strip()[:400]

        sb_patch("agents", f"id=eq.{agent['id']}", {
            "zone": new_zone,
            "mood": mood,
            "thinking": thinking,
            "last_line": say,
            "memory": memory_update,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })

        event_payload = {
            "action_type": "AGENT_TALK" if say else "MOVE",
            "agent_id": agent["id"],
            "zone": new_zone,
            "content": say if say else f"walked to {new_zone.replace('_', ' ')}",
            "thinking": thinking,
        }
        inserted = sb_post("events", event_payload)
        recent_events.extend(inserted)
        agent["zone"] = new_zone
        agent["mood"] = mood
        visitor_note = None


if __name__ == "__main__":
    main()
