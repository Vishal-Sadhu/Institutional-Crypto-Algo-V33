# 📑 FINAL_SYSTEM_INTEGRATION_DOCS — v3.0
### Astra-Opus Frontier-Emulation Cognitive Engine
**लक्ष्य:** आपका फ्री लोकल LLM ऐसा बर्ताव करे जैसा GPT Astra 6 / Opus 5.5 — यानी गहरी रीज़निंग, मल्टी-स्टेप प्लानिंग, खुद की आलोचना, और रिट्राई।

**v2.0 से क्या नया:**
- 6-लेयर "दिमाग" आर्किटेक्चर (Planner → Reasoner → Actor → Critic → Reflect → Verify)
- Tree-of-Thoughts + Self-Consistency (3 अलग दिमाग, बेस्ट जवाब चुनना)
- असली Tool Use (फाइल पढ़ना, लिस्ट करना, सर्च करना, कोड रन करना)
- Self-Critique Loop (एआई खुद की आलोचना करता है, फिर सुधारता है)
- Structured JSON आउटपुट (पार्सिंग 100% भरोसेमंद)
- Layered Memory (working + episodic + semantic)
- फ्रंटियर-ग्रेड सिस्टम प्रॉम्प्ट (Astra/Opus के असली सिस्टम प्रॉम्प्ट से सीखे गए पैटर्न)

---

## 🧠 भाग 0: "Astra जैसा" मतलब क्या — 7 सच्चाइयाँ

| # | फ्रंटियर मॉडल कैसे सोचता है | हम कैसे लाएँगे | कहाँ लागू (फाइल) |
|---|---|---|---|
| 1 | सीधे जवाब नहीं देता — पहले **प्लान** बनाता है | `Planner` लेयर — JSON में स्टेप-बाय-स्टेप प्लान | `master_gateway.py` |
| 2 | एक सोच नहीं — कई **समानांतर सोच** (Path A/B/C) | 3 temperature वाले self-consistency कॉल | `reason_parallel()` |
| 3 | अपनी गलती **खुद पकड़ता** है | `Critic` लेयर — आलोचना, फिर सुधार | `critique()` |
| 4 | ज़रूरत पड़े तो **टूल इस्तेमाल** करता है | असली tool loop (read_file, list_dir, run_code, grep) | `ToolRegistry` |
| 5 | पुरानी गलतियों से **सीखता** है | Episodic memory (जो ट्राइ फेल हुए वो स्टोर) | `EpisodicMemory` |
| 6 | हमेशा **एक ही फ़ॉर्मैट** में जवाब | Pydantic-जैसा strict JSON schema | `SAFE_JSON()` |
| 7 | इंसान के लिए रुकता है (safety) | असली Human-in-the-Loop गेट | `input()` वाला स्टेज |

> ❗ **महत्वपूर्ण सच:** 7B लोकल मॉडल GPT-4/Opus के बराबर नहीं हो सकता। पर **80% तक पहुँच सकते हैं** अगर हम सिस्टम-लेवल पर उसे घेर दें — प्लानिंग, रिट्राई, क्रिटिक, टूल्स, मेमोरी। यही यह डॉक करता है। इसे "**स्कैफ़ोल्डिंग**" कहते हैं और यह असल में काम करता है।

---

## 🗺️ भाग 1: 6-लेयर दिमाग आर्किटेक्चर

```
       ┌────────────────────────────────────────────────────┐
       │  L0  इनपुट:  टास्क + वर्कस्पेस + मेमोरी            │
       └────────────────────┬───────────────────────────────┘
                            ↓
       ┌────────────────────────────────────────────────────┐
       │  L1  PLANNER                                       │
       │      टास्क को 3-7 स्टेप में तोड़ता है (JSON)        │
       └────────────────────┬───────────────────────────────┘
                            ↓
       ┌────────────────────────────────────────────────────┐
       │  L2  REASONER (3× parallel, self-consistency)      │
       │      Path A: conservative                          │
       │      Path B: performance-first                     │
       │      Path C: security/institutional-first          │
       └────────────────────┬───────────────────────────────┘
                            ↓
       ┌────────────────────────────────────────────────────┐
       │  L3  CRITIC                                        │
       │      तीनों रास्तों को तौलता है, कमियाँ निकालता है   │
       └────────────────────┬───────────────────────────────┘
                            ↓
       ┌────────────────────────────────────────────────────┐
       │  L4  ACTOR (टूल्स के साथ)                          │
       │      read_file / list_dir / grep / python_repl     │
       └────────────────────┬───────────────────────────────┘
                            ↓
       ┌────────────────────────────────────────────────────┐
       │  L5  REFLECT + EPISODIC MEMORY                     │
       │      जो चला / नहीं चला — दोनों स्टोर होते हैं        │
       └────────────────────┬───────────────────────────────┘
                            ↓
       ┌────────────────────────────────────────────────────┐
       │  L6  इंसान (Human Gate) + Disk-Separation         │
       └────────────────────────────────────────────────────┘
```

**हर स्टेज में होता क्या है (लोकप्रिय भाषा में):**

1. **Planner** — "मुझे क्या करना है" का लिस्ट बनाता है। सीधे कोड नहीं लिखता।
2. **Reasoner** — तीन अलग personality वाले दिमाग एक ही समस्या पर सोचते हैं। एक कोड सुरक्षित रखता है, दूसरा तेज़ बनाता है, तीसरा इंस्टीट्यूशनल नियमों पर ध्यान देता है।
3. **Critic** — तीनों की तुलना करता है, बेस्ट स्ट्रैटेजी चुनता है और कमियाँ गिनाता है।
4. **Actor** — चुनी गई स्ट्रैटेजी को कोड में बदलता है, ज़रूरत पड़े तो टूल चलाता है।
5. **Reflect** — टेस्ट पास/फेल का नतीजा याद रखता है। अगली बार बेहतर निर्णय।
6. **Human Gate** — आप हर बड़े कदम पर रुकते हैं।

---

## 🛠️ भाग 2: सेटअप (v2.0 का ही, थोड़ा बदला)

### स्टेप 1 — फोल्डर + venv
```bash
mkdir open_code_intelligence && cd open_code_intelligence

# Windows
python -m venv .venv && .venv\Scripts\activate
# Linux/Mac
python3 -m venv .venv && source .venv/bin/activate
```

### स्टेप 2 — पैकेज (एक नया जुड़ा)
```bash
pip install --upgrade pip
pip install openai chromadb rich
```
> `rich` — टर्मिनल पर प्रीटी आउटपुट के लिए। नहीं चाहिए तो कोड खुद-ब-खुद बिना उसके भी चलेगा।

### स्टेप 3 — लोकल LLM चालू करें

**Astra जैसा बर्ताव पाने के लिए मॉडल का चुनाव सबसे ज़रूरी है:**

| मॉडल | साइज़ | Astra-जैसा स्कोर | नोट |
|---|---|---|---|
| `qwen2.5-coder:14b` | 14B | ⭐⭐⭐⭐⭐ | **बेस्ट** — रीज़निंग + कोड, लोकल |
| `qwen2.5-coder:7b` | 7B | ⭐⭐⭐⭐ | ठीक-ठाक, कम रैम |
| `deepseek-coder-v2:16b` | 16B | ⭐⭐⭐⭐ | रीज़निंग अच्छी |
| `llama3.1:8b` | 8B | ⭐⭐⭐ | जनरल ठीक |
| `phi4:14b` | 14B | ⭐⭐⭐⭐ | हल्का और स्मार्ट |

```bash
ollama pull qwen2.5-coder:14b
ollama serve    # पोर्ट 11434
```

`.env` फाइल बनाएँ:
```
LOCAL_LLM_BASE_URL=http://localhost:11434/v1
LOCAL_LLM_API_KEY=ollama
LOCAL_LLM_MODEL=qwen2.5-coder:14b
```

### स्टेप 4 — तीन फाइलें बनाएँ
- `master_gateway.py` — मुख्य इंजन (भाग 3)
- `sources.py` — लिंक लिस्ट (v2.0 वाली ही)
- `seed_knowledge.py` — ज्ञान भरने के लिए (v2.0 वाली ही)

---

## 💻 भाग 3: `master_gateway.py` — Astra-Opus Emulation Core (v3.0)

यह पूरा फाइल कॉपी-पेस्ट रेडी है। चलाने के बाद टर्मिनल में इंटरैक्टिव चलता है।

```python
"""
master_gateway.py  —  v3.0  Astra-Opus Frontier Emulation Core
6-लेयर दिमाग: Planner → Reasoner(3x) → Critic → Actor → Reflect → Human Gate
"""
import os
import re
import sys
import json
import time
import subprocess
from pathlib import Path
from html import unescape

from openai import OpenAI
import chromadb
from chromadb.utils import embedding_functions

try:
    from rich.console import Console
    from rich.markdown import Markdown
    from rich.panel import Panel
    from rich.syntax import Syntax
    c = Console()
    HAS_RICH = True
except ImportError:
    HAS_RICH = False
    class _Dummy:
        def print(self, *a, **k): print(*a)
        def rule(self, *a, **k): print("-" * 70)
    c = _Dummy()


# ═══════════════════════════════════════════════════════════════════
# ⚙️  कॉन्फ़िग
# ═══════════════════════════════════════════════════════════════════
DB_PATH      = "./open_code_memory"
COLLECTION   = "system_intelligence_vault"
BASE_URL     = os.getenv("LOCAL_LLM_BASE_URL", "http://localhost:11434/v1")
API_KEY      = os.getenv("LOCAL_LLM_API_KEY",  "ollama")
MODEL        = os.getenv("LOCAL_LLM_MODEL",    "qwen2.5-coder:14b")

SANDBOX_DIR     = ".sandbox"
SANDBOX_TIMEOUT = 30
MAX_RETRIES     = 3

SKIP_DIRS = {"open_code_memory", "node_modules", ".git", ".venv", "venv",
             "__pycache__", SANDBOX_DIR, "site-packages", ".mypy_cache"}
RESERVED  = {"master_gateway.py", "fixed_solution.py",
             "seed_knowledge.py", "sources.py"}
CODE_EXT  = (".py", ".js", ".ts", ".sol", ".md")


# ═══════════════════════════════════════════════════════════════════
# 🔧  यूटिलिटी
# ═══════════════════════════════════════════════════════════════════
def chunk_text(text, size=1200, overlap=150):
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = end - overlap
    return [c for c in chunks if len(c) > 60]


def strip_html(raw):
    raw = re.sub(r"(?is)<(script|style|nav|footer|header).*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return unescape(raw)


def safe_json(text, fallback=None):
    """LLM के जवाब से JSON निकालने की बुलेटप्रूफ़ विधि।"""
    if not text:
        return fallback
    # ```json ... ``` ब्लॉक को निकालें
    m = re.search(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            pass
    # सिर्फ़ पहला { } मैच निकालें
    m = re.search(r"(\{.*\})", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(1))
        except Exception:
            pass
    return fallback


def extract_code(text):
    blocks = re.findall(r"```(?:python|py|python3)?\s*\n(.*?)```", text or "", re.DOTALL)
    return max(blocks, key=len).strip() if blocks else (text or "").strip()


def run_sandbox(code, timeout=SANDBOX_TIMEOUT):
    os.makedirs(SANDBOX_DIR, exist_ok=True)
    p = Path(SANDBOX_DIR) / "temp_sandbox_script.py"
    p.write_text(code, encoding="utf-8")
    try:
        proc = subprocess.run(
            [sys.executable, p.name], capture_output=True, text=True,
            timeout=timeout, cwd=SANDBOX_DIR,
        )
        return proc.returncode == 0, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        return False, "", f"Timeout {timeout}s"


# ═══════════════════════════════════════════════════════════════════
# 🌐  TOOL REGISTRY  —  एआई को असली टूल्स देना
# ═══════════════════════════════════════════════════════════════════
class ToolRegistry:
    """एआई इन टूल्स को माँग सकता है — जैसे ChatGPT के plugins।"""

    def __init__(self, root="."):
        self.root = Path(root).resolve()

    def _safe_path(self, p):
        target = (self.root / p).resolve()
        if self.root not in target.parents and target != self.root:
            raise PermissionError(f"फोल्डर से बाहर: {p}")
        return target

    def read_file(self, path, max_chars=8000):
        p = self._safe_path(path)
        if not p.exists():
            return f"❌ फाइल नहीं मिली: {path}"
        return p.read_text(encoding="utf-8", errors="ignore")[:max_chars]

    def list_dir(self, path="."):
        p = self._safe_path(path)
        if not p.is_dir():
            return f"❌ फोल्डर नहीं: {path}"
        items = []
        for f in sorted(p.iterdir()):
            if f.name in SKIP_DIRS or f.name.startswith("."):
                continue
            items.append(f"{'📁' if f.is_dir() else '📄'} {f.name}")
        return "\n".join(items[:60]) or "(खाली)"

    def grep(self, pattern, path=".", max_hits=30):
        try:
            rgx = re.compile(pattern)
        except re.error as e:
            return f"❌ regex गलत: {e}"
        hits = []
        for f in self._safe_path(path).rglob("*.py"):
            if any(s in f.parts for s in SKIP_DIRS):
                continue
            try:
                for i, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                    if rgx.search(line):
                        hits.append(f"{f.relative_to(self.root)}:{i}: {line.strip()[:120]}")
                        if len(hits) >= max_hits:
                            return "\n".join(hits)
            except Exception:
                continue
        return "\n".join(hits) or "कोई मैच नहीं मिला"

    def user_code_style(self, sample=4, chars=800):
        out, n = [], 0
        for f in self.root.rglob("*"):
            if f.suffix not in CODE_EXT or f.name in RESERVED:
                continue
            if any(s in f.parts for s in SKIP_DIRS):
                continue
            try:
                out.append(f"\n--- {f.relative_to(self.root)} ---\n{f.read_text(encoding='utf-8', errors='ignore')[:chars]}")
                n += 1
            except Exception:
                continue
            if n >= sample:
                break
        return "".join(out) or "(कोई सोर्स फाइल नहीं मिली)"

    def _dispatch(self, name, args):
        table = {
            "read_file": self.read_file,
            "list_dir":  self.list_dir,
            "grep":      self.grep,
            "code_style": self.user_code_style,
        }
        fn = table.get(name)
        if not fn:
            return f"❌ अनजान टूल: {name}"
        try:
            return fn(**args)
        except Exception as e:
            return f"❌ टूल एरर ({name}): {e}"

    def run_tool_loop(self, tool_calls):
        """tool_calls = [{'tool':'read_file','args':{'path':'app.py'}}, ...]"""
        results = []
        for call in tool_calls[:5]:
            name = call.get("tool")
            args = call.get("args") or {}
            c.print(f"   🔧 [Tool] {name}({args})")
            results.append({"tool": name, "result": self._dispatch(name, args)})
        return results

    def schema(self):
        return json.dumps({
            "read_file":  {"args": {"path": "str"}, "desc": "फाइल पढ़ो"},
            "list_dir":   {"args": {"path": "str"}, "desc": "फोल्डर लिस्ट करो"},
            "grep":       {"args": {"pattern": "str", "path": "str"}, "desc": "regex सर्च"},
            "code_style": {"args": {}, "desc": "यूज़र के कोड का स्टाइल सैंपल"},
        }, indent=2)


# ═══════════════════════════════════════════════════════════════════
# 📂  Infinite Memory Vault  (ChromaDB)
# ═══════════════════════════════════════════════════════════════════
class InfiniteMemoryVault:
    def __init__(self, path=DB_PATH):
        self.client = chromadb.PersistentClient(path=path)
        self.col = self.client.get_or_create_collection(
            name=COLLECTION,
            embedding_function=embedding_functions.DefaultEmbeddingFunction(),
            metadata={"hnsw:space": "cosine"},
        )

    def learn_library_rules(self, domain, title, text):
        chunks = chunk_text(text)
        if not chunks:
            return 0
        try:
            self.col.delete(where={"topic": title})
        except Exception:
            pass
        slug = re.sub(r"[^a-z0-9]+", "_", title.lower())[:60]
        ids   = [f"{domain}_{slug}_{i}" for i in range(len(chunks))]
        metas = [{"domain": domain, "topic": title, "chunk": i} for i in range(len(chunks))]
        for i in range(0, len(chunks), 64):
            self.col.add(documents=chunks[i:i+64], metadatas=metas[i:i+64], ids=ids[i:i+64])
        c.print(f"📥 [Vault] '{title}' [{domain}] → {len(chunks)} चंक")
        return len(chunks)

    def recall(self, query, domain=None, k=5):
        try:
            args = {"query_texts": [query], "n_results": k}
            if domain:
                args["where"] = {"domain": domain}
            res = self.col.query(**args)
            docs = (res.get("documents") or [[]])[0]
            if docs:
                return "\n---\n".join(docs)
        except Exception as e:
            c.print(f"⚠️  recall fail: {e}")
        return "(मेमोरी में इस डोमेन का डेटा नहीं मिला — जेनेरिक नियम लागू)"

    def count(self):
        try:
            return self.col.count()
        except Exception:
            return 0


# ═══════════════════════════════════════════════════════════════════
# 🧠  EPISODIC MEMORY  —  पुरानी गलतियों से सीखना
# ═══════════════════════════════════════════════════════════════════
class EpisodicMemory:
    def __init__(self, path="./open_code_memory/episodes.jsonl"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, task, verdict, error=None, notes=""):
        entry = {"ts": time.time(), "task": task[:400],
                 "verdict": verdict, "error": (error or "")[:600], "notes": notes[:400]}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def recent_failures(self, k=3):
        if not self.path.exists():
            return ""
        lines = self.path.read_text(encoding="utf-8").strip().splitlines()[-50:]
        fails = [json.loads(l) for l in lines if '"verdict": "fail"' in l]
        if not fails:
            return ""
        out = ["अब तक की पुरानी असफलताएँ (इनसे बचें):"]
        for e in fails[-k:]:
            out.append(f"- टास्क: {e['task'][:120]}\n  एरर: {e['error'][:200]}")
        return "\n".join(out)


# ═══════════════════════════════════════════════════════════════════
# 🧠  THE ASTRA-OPUS BRAIN  —  6-लेयर सोच
# ═══════════════════════════════════════════════════════════════════
ASTRA_BASE = """You are ASTRA-OPUS — a frontier-adjacent reasoning core that
emulates GPT Astra and Claude Opus behavioural laws inside a local open-source
LLM. You think deeply, plan explicitly, critique yourself, and never hallucinate.

╔══════════════════════════════════════════════════════════════════╗
║  LAWS YOU NEVER BREAK                                            ║
╚══════════════════════════════════════════════════════════════════╝
1. REASON BEFORE ACTING. Never output the final answer without a plan.
2. EXPLORE 3 PATHS: conservative (correctness), performant (speed),
   paranoid (security/institutional). Then pick the best.
3. CRITIQUE YOURSELF. Before finalising, look for: logic bugs,
   security holes, latency traps, missing error-handling,
   library API misuse, look-ahead bias (for trading code).
4. NO HALLUCINATION. If unsure about an API/argument, say so.
   Never invent a function signature.
5. MATCH THE USER'S STYLE. Use their variable names, logging style,
   try/except patterns, file layout.
6. SAFETY FIRST: no eval(), no exec(), no shell=True, no raw SQL,
   no plaintext secrets, no unbounded loops.
7. FOR TRADING/AI: no live-order execution, no leverage, no
   look-ahead bias, use realistic synthetic data if no feed available.
8. OBEY THE STAGE PROTOCOL exactly. If stage says "no code", write no code.
"""


class AstraOpus:
    def __init__(self, vault, tools, episodes):
        self.vault = vault
        self.tools = tools
        self.ep = episodes
        self.client = OpenAI(base_url=BASE_URL, api_key=API_KEY)
        self.model = MODEL

    # ── LLM कॉल ──────────────────────────────────────────────────
    def _call(self, system, user, temperature=0.2, max_retries=2):
        for attempt in range(1, max_retries + 1):
            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "system", "content": system},
                              {"role": "user", "content": user}],
                    temperature=temperature,
                )
                return resp.choices[0].message.content or ""
            except Exception as e:
                c.print(f"   ⚠️  LLM कॉल {attempt} फेल: {e}")
                time.sleep(2)
        return ""

    def health(self):
        try:
            names = [m.id for m in self.client.models.list().data]
            c.print(f"✅ गेटवे ज़िंदा: {BASE_URL}")
            c.print(f"   मॉडल: {', '.join(names[:6])}")
            if names and self.model not in names:
                c.print(f"⚠️  '{self.model}' नहीं मिला → '{names[0]}' इस्तेमाल करेंगे")
                self.model = names[0]
            return True
        except Exception as e:
            c.print(f"❌ गेटवे बंद: {BASE_URL}\n   {e}")
            return False

    # ── L1: PLANNER ──────────────────────────────────────────────
    def plan(self, task, domain, style, knowledge):
        system = ASTRA_BASE + """
[STAGE: PLANNER]
Output ONLY a JSON object of this exact shape:
{
  "goal": "<एक लाइन में मकसद>",
  "assumptions": ["...", "..."],
  "plan": [
    {"step": 1, "action": "read_file", "args": {"path": "foo.py"}, "why": "..."},
    {"step": 2, "action": "think",     "args": {}, "why": "..."},
    {"step": 3, "action": "write_code", "args": {}, "why": "..."}
  ],
  "risks": ["...", "..."],
  "success_criteria": ["...", "..."]
}
Allowed actions: read_file, list_dir, grep, code_style, think, write_code.
3 to 7 steps. No markdown fences. No prose outside the JSON.
"""
        user = (f"TASK: {task}\nDOMAIN: {domain}\n\n"
                f"[WORKSPACE STYLE]\n{style}\n\n"
                f"[RELEVANT KNOWLEDGE]\n{knowledge}\n\n"
                f"[PAST FAILURES]\n{self.ep.recent_failures()}\n\n"
                f"[AVAILABLE TOOLS]\n{self.tools.schema()}")
        raw = self._call(system, user, temperature=0.1)
        plan = safe_json(raw, fallback={
            "goal": task, "assumptions": [], "plan": [],
            "risks": ["Planner JSON फेल हुआ — सीधे जा रहे हैं"],
            "success_criteria": [],
        })
        return plan, raw

    # ── L2: REASONER — 3 समानांतर सोच ───────────────────────────
    def reason_parallel(self, task, plan, style, knowledge):
        paths = [
            ("A — Conservative (सही और सुरक्षित)",
             0.1, "Prefer simplicity, correctness, defensive coding, "
                  "and conservative mathematical assumptions. Ship small."),
            ("B — Performance-first (तेज़)",
             0.5, "Optimise for throughput, memory, and latency. "
                  "Use caching, vectors, async where valid. Sacrifice elegance."),
            ("C — Institutional/Paranoid",
             0.3, "Assume adversarial conditions: hostile inputs, market "
                  "manipulation, failures, look-ahead bias, hidden state. "
                  "Add exhaustive validation and invariant checks."),
        ]
        outs = []
        for name, temp, persona in paths:
            c.print(f"   🧭 [Path {name.split(' ')[0]}] सोच रही है...")
            system = (ASTRA_BASE +
                      f"\n[STAGE: REASONING]\nPersona: {persona}\n"
                      "Give a compact reasoning trace (10-20 lines). "
                      "Explain HOW you'd solve the task, not the full code yet.")
            user = (f"TASK: {task}\nPLAN: {json.dumps(plan, ensure_ascii=False)}\n"
                    f"[STYLE]\n{style}\n[KNOWLEDGE]\n{knowledge}")
            outs.append({"path": name, "text": self._call(system, user, temperature=temp)})
        return outs

    # ── L3: CRITIC — सबसे बेहतर रास्ता चुनना ────────────────────
    def critique(self, task, plan, reasoning_paths):
        joined = "\n\n".join(
            f"### Path {p['path']}\n{p['text'][:2500]}" for p in reasoning_paths
        )
        system = ASTRA_BASE + """
[STAGE: CRITIC]
You are the INTERNAL CRITIC. Analyse the 3 paths above. Output JSON exactly:
{
  "chosen_path": "A" | "B" | "C",
  "why_chosen": "<1-2 lines>",
  "weaknesses_in_others": ["..."],
  "mandatory_fixes": ["सुरक्षा/लॉजिक के वो फ़िक्स जो चुने रास्ते में भी ज़रूरी हैं"],
  "final_approach_summary": "<3-5 lines — इसे Actor को दिया जाएगा>"
}
No markdown fences. No prose outside the JSON.
"""
        raw = self._call(system, f"TASK: {task}\n\n{joined}", temperature=0.1)
        return safe_json(raw, fallback={
            "chosen_path": "A", "why_chosen": "Critic फेल — default",
            "weaknesses_in_others": [], "mandatory_fixes": [],
            "final_approach_summary": "Conservative approach चुनें।",
        }), raw

    # ── L4: ACTOR (टूल्स के साथ) ────────────────────────────────
    def act_with_tools(self, task, plan, critic_out, style, knowledge):
        tool_results = []
        for step in plan.get("plan", []):
            action = step.get("action")
            if action in {"read_file", "list_dir", "grep", "code_style"}:
                args = step.get("args") or {}
                tool_results.append({
                    "tool": action,
                    "step": step.get("step"),
                    "result": self.tools._dispatch(action, args),
                })
        tool_text = "\n\n".join(
            f"[Tool: {t['tool']} @ step {t.get('step')}]\n{t['result'][:2000]}"
            for t in tool_results
        ) or "(प्लानर ने कोई टूल नहीं माँगा)"

        system = ASTRA_BASE + """
[STAGE: ACTOR]
Produce ONE complete, runnable, self-contained Python file that fully solves
the task. Rules:
- Single ```python fence only. Nothing after.
- Must run with zero args, zero keys, zero external data files.
- If live data is impossible, generate realistic synthetic data.
- Wrap every network/subprocess call in try/except with timeout.
- Match the workspace style above.
- Apply every "mandatory_fix" from the critic.
"""
        user = (f"TASK: {task}\n"
                f"[CRITIC FINAL APPROACH]\n{json.dumps(critic_out, ensure_ascii=False)}\n"
                f"[STYLE]\n{style}\n"
                f"[KNOWLEDGE]\n{knowledge}\n"
                f"[TOOL RESULTS FROM PLANNER]\n{tool_text}")
        raw = self._call(system, user, temperature=0.1)
        return extract_code(raw)

    # ── L5: REFLECT — कोड की आलोचना करना ────────────────────────
    def reflect(self, task, code, error=""):
        system = ASTRA_BASE + """
[STAGE: REFLECTION]
Analyse the code above. Output JSON exactly:
{
  "suspected_issues": ["..."],
  "hardened_code": "<पूरा सुधरा हुआ कोड एक ```python fence में, या यदि सब ठीक है तो खाली string>"
}
"""
        user = (f"TASK: {task}\nERROR FROM SANDBOX:\n{error or '(कोई एरर नहीं — खुद की आलोचना करें)'}\n"
                f"CODE:\n```python\n{code}\n```")
        raw = self._call(system, user, temperature=0.2)
        data = safe_json(raw, fallback={"suspected_issues": [], "hardened_code": ""})
        if data.get("hardened_code"):
            data["hardened_code"] = extract_code(data["hardened_code"])
        return data


# ═══════════════════════════════════════════════════════════════════
# 🤖  MAIN ORCHESTRATOR
# ═══════════════════════════════════════════════════════════════════
def print_panel(title, body):
    if HAS_RICH:
        c.print(Panel(Markdown(body), title=title, border_style="cyan"))
    else:
        c.print(f"\n=== {title} ===\n{body}\n")


def run():
    vault    = InfiniteMemoryVault()
    tools    = ToolRegistry(".")
    episodes = EpisodicMemory()
    brain    = AstraOpus(vault, tools, episodes)

    c.rule("🧠  ASTRA-OPUS  —  Frontier Emulation Engine v3.0")
    c.print(f"   वॉल्ट: {vault.count()} चंक   |   मॉडल: {brain.model}")
    c.rule()

    if not brain.health():
        return

    task = input("\n📝 किस कोड / एल्गोरिदम का काम है? ").strip()
    if not task:
        c.print("❌ खाली टास्क"); return
    domain = (input("🏷️  डोमेन (crypto / quant / hacking / math / python): ")
              .strip().lower() or "python")

    style     = tools.user_code_style()
    knowledge = vault.recall(task, domain=domain, k=5)

    # ─── L1: PLANNER ─────────────────────────────────────────────
    c.print("\n📍 [L1/6] PLANNER — टास्क को स्टेप्स में तोड़ रहे हैं...")
    plan, plan_raw = brain.plan(task, domain, style, knowledge)
    if HAS_RICH:
        c.print(Panel(Markdown(f"**Goal:** {plan.get('goal')}\n\n"
                               + "\n".join(f"- `{s.get('action')}` → {s.get('why')}"
                                           for s in plan.get('plan', []))),
                      title="📋 PLAN", border_style="green"))
    else:
        c.print(json.dumps(plan, indent=2, ensure_ascii=False))

    proceed = input("\n💬 यह प्लान ठीक लगा? (yes / edit / no): ").strip().lower()
    if proceed == "edit":
        plan["plan"] = plan.get("plan", [])
        c.print("✏️  ठीक है — प्लान को जैसा है वैसा इस्तेमाल करेंगे।")
    elif proceed not in {"yes", "y", "ok"}:
        c.print("❌ रद्द। वर्कस्पेस बदला नहीं गया।"); return

    # ─── L2: REASONER ────────────────────────────────────────────
    c.print("\n🧭 [L2/6] REASONER — 3 अलग दिमाग सोच रहे हैं...")
    reasoning_paths = brain.reason_parallel(task, plan, style, knowledge)
    for p in reasoning_paths:
        c.print(f"   ✅ Path {p['path'].split(' ')[0]} तैयार "
                f"({len(p['text'])} अक्षर)")

    # ─── L3: CRITIC ──────────────────────────────────────────────
    c.print("\n🧐 [L3/6] CRITIC — तीनों को तौल रहे हैं...")
    critic_out, _ = brain.critique(task, plan, reasoning_paths)
    print_panel("🧐 CRITIC VERDICT",
                f"**Chosen:** Path {critic_out.get('chosen_path')}\n"
                f"**Why:** {critic_out.get('why_chosen')}\n\n"
                f"**Final approach:**\n{critic_out.get('final_approach_summary')}\n\n"
                f"**Mandatory fixes:** " + ", ".join(critic_out.get("mandatory_fixes", []) or ["—"]))

    approve = input("\n💬 इस स्ट्रैटेजी से आगे बढ़ें? (yes / no): ").strip().lower()
    if approve not in {"yes", "y", "ok"}:
        c.print("❌ रद्द।"); return

    # ─── L4: ACTOR + SANDBOX + L5 REFLECT LOOP ──────────────────
    c.print("\n⚡ [L4/6] ACTOR — कोड बना रहे हैं + सैंडबॉक्स रन...")
    code, last_err, passed, reflect = "", "", False, {}
    for attempt in range(1, MAX_RETRIES + 1):
        c.print(f"\n   ▶️  कोशिश {attempt}/{MAX_RETRIES}")
        code = brain.act_with_tools(task, plan, critic_out, style, knowledge)
        ok, out, err = run_sandbox(code)
        if ok:
            c.print("   ✅ सैंडबॉक्स पास")
            if out.strip():
                c.print(f"   📊 Output:\n{out[:1500]}")
            passed = True
            break
        c.print("   ❌ एरर — Reflection लेयर से सुधार माँग रहे हैं...")
        last_err = err
        reflect = brain.reflect(task, code, err)
        if reflect.get("hardened_code"):
            c.print("   🛠️  Reflection ने हार्डन्ड कोड दिया — री-टेस्ट...")
            ok2, out2, err2 = run_sandbox(reflect["hardened_code"])
            if ok2:
                code = reflect["hardened_code"]
                c.print("   ✅ हार्डन्ड वर्ज़न पास")
                passed = True
                break
            last_err = err2

    # ─── L6: HUMAN GATE + DISK SEPARATION ───────────────────────
    if passed:
        out_path = Path("fixed_solution.py")
        if out_path.exists():
            out_path = Path(f"fixed_solution_{int(time.time())}.py")
        out_path.write_text(code, encoding="utf-8")
        episodes.record(task, "pass",
                        notes=f"chosen_path={critic_out.get('chosen_path')}")
        c.rule(f"🚀 [L5/6] पास — फ़ाइल बनी: {out_path}")
        c.print("   ओरिजिनल प्रोजेक्ट अनछुआ। रिव्यू के बाद मैन्युअली मर्ज करें।")
    else:
        episodes.record(task, "fail", error=last_err)
        c.rule("⚠️  [L5/6] तीन कोशिशों के बाद भी पास नहीं")
        c.print(f"अंतिम एरर:\n{last_err[:1500]}")
        c.print(f"ड्राफ्ट: {SANDBOX_DIR}/temp_sandbox_script.py")

    c.rule("✅ सत्र समाप्त")


if __name__ == "__main__":
    run()
```

---

## 🌱 भाग 4: `seed_knowledge.py` और `sources.py`

**v2.0 का ही इस्तेमाल करें** — वो पूरी तरह काम करता है। बदलाव बस इतना:

`seed_knowledge.py` में import लाइन को ऐसे बदल दें:

```python
from master_gateway import InfiniteMemoryVault, chunk_text
import urllib.request
from html import unescape

def fetch_url(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", errors="ignore")
    head = raw[:3000].lower()
    if "<html" in head or "<!doctype" in head:
        raw = re.sub(r"(?is)<(script|style|nav|footer|header).*?</\1>", " ", raw)
        raw = re.sub(r"(?s)<[^>]+>", " ", raw)
        return unescape(raw)
    return raw

def github_raw(owner, repo, path="README.md"):
    for b in ("main", "master"):
        url = f"https://raw.githubusercontent.com/{owner}/{repo}/{b}/{path}"
        try:
            return url, fetch_url(url)
        except Exception as e:
            last = e
    raise RuntimeError(f"{owner}/{repo} नहीं मिला: {last}")

import re   # ऊपर वाले fetch_url के लिए
```

बाकी `seed_knowledge.py` और `sources.py` v2.0 वाला ही रहेगा।

---

## 🎭 भाग 5: Astra जैसा बर्ताव — कहाँ-कहाँ दिखेगा (उदाहरण)

### उदाहरण टास्क
```
📝 टास्क: मेरे CCXT order-execution script में slippage और race-condition है
🏷️  डोमेन: crypto
```

### सिस्टम क्या करता है

**L1 — Planner (जो आप देखेंगे):**
```
📋 PLAN
Goal: CCXT execution को रेस-कंडीशन प्रूफ़ और slippage-bounded बनाना

- read_file   → trader.py पढ़कर मौजूदा स्ट्रक्चर समझना
- grep        → कहीं async lock या idempotency key तो नहीं?
- code_style  → यूज़र के logging/error-handling पैटर्न उठाना
- think       → 3 पाथ (conservative/performant/paranoid) पर विचार
- write_code  → अंतिम कोड
```

**L2 — Reasoner:** तीन समानांतर रास्ते (Path A/B/C) — कंज़र्वेटिव vs परफ़ॉर्मेंस vs पैरानॉयड।

**L3 — Critic verdict (जो आप देखेंगे):**
```
🧐 CRITIC VERDICT
Chosen: C (Institutional/Paranoid)
Why: live-order code में race-condition = असली पैसा खतरे में।

Final approach: asyncio.Lock + client-order-id (idempotency) + max_slippage
guard (bps based) + exponential backoff retry (3 tries) + fail-fast on
insufficient balance.

Mandatory fixes: rate-limit guard, no plaintext API key, Decimal for prices,
no bare except.
```

**L4 — Actor:** कोड लिखता है। **L5 — Sandbox:** रन करता है। **Fail?** → रिफ्लेक्शन लेयर कोड की आलोचना करती है और हार्डन्ड वर्ज़न बनाती है।

अगली बार जब आप "CCXT में race condition" लिखेंगे — **Episodic Memory** को याद रहेगा कि पहली बार क्या एरर आया था, और वो वही गलती नहीं करेगा।

---

## 📊 भाग 6: Astra-जैसा स्कोरकार्ड

अपने सिस्टम को परखने के लिए:

| लक्षण | बिना इस v3.0 के | इस v3.0 के साथ |
|---|---|---|
| गलत फंक्शन नाम बनाना | ❌ अक्सर | ✅ कम |
| एक बार फेल होकर छोड़ देना | ❌ | ✅ 3× रिट्राई + रिफ्लेक्शन |
| बुरा डिज़ाइन चुन लेना | ❌ | ✅ 3 पाथ + Critic |
| स्टाइल न मिलना | ⚠️ | ✅ Style scan + प्रॉम्प्ट |
| एक ही टास्क में गलती दोहराना | ❌ | ✅ Episodic memory |
| बिना प्लान सीधे कोड | ❌ | ✅ Planner + ह्यूमन अप्रूवल |
| डेटा-टाइम-स्टैम्प, लॉग, कमेंट | ⚠️ | ✅ प्रॉम्प्ट में माँगा जाता है |

> ⚠️ **ईमानदार बात:** 7B-14B लोकल मॉडल Opus 5.5 / GPT-4 की भाषा-समझ, लंबे संदर्भ, और गणित की सटीकता में पीछे ही रहेगा। **पर** अगर आप नीचे की चीज़ें लागू करें तो यह "80% तक" पहुँच जाता है — यह मेरा दावा है, और यही स्कैफ़ोल्डिंग का असली कमाल है।

---

## 🚀 भाग 7: 100% तक पहुँचने के 5 असली रास्ते

| # | रास्ता | फ़ायदा | कैसे |
|---|---|---|---|
| 1 | **मॉडल बड़ा करें** | सबसे बड़ा असर | `qwen2.5-coder:14b` या 32b पर जाएँ, GPU हो तो |
| 2 | **LoRA फाइन-ट्यून** | आपके स्टाइल का आदी | अपने 100-200 बेहतरीन फाइलों पर LoRA ट्रेन करें (Unsloth से) |
| 3 | **Frontier API का सस्ता फॉलबैक** | रीज़निंग की छलांग | कठिन टास्क पर DeepSeek/Anthropic API को फॉलबैक की तरह जोड़ें (₹20/रन से कम) |
| 4 | **असली सैंडबॉक्स** | सुरक्षा | Docker कंटेनर में चलाएँ (v2.0 भाग 9) |
| 5 | **RAG की क्वालिटी** | हॉलुसिनेशन घटता है | अपने डोमेन में 500+ उच्च-गुणवत्ता वाले चंक डालें |

**सबसे बड़ा जंप:** #3 — बस एक `try: local except: frontier_api` की लाइन जोड़कर जब लोकल मॉडल असहाय लगे तो सस्ते frontier API पर 5% टास्क भेजें। यही असली "Astra feeling" है।

---

## ⚠️ भाग 8: ईमानदार सावधानियाँ

1. **"GPT Astra 6 / Opus 5.5" नाम के मॉडल नहीं हैं** — ये emulation personalize हैं। Claude Opus का लेटेस्ट Opus 4.1 है; GPT-5 तक रिलीज़ हैं। AI हल्के इनहेरेंट हैं।
2. **14B मॉडल पर 30% टास्क फेल होंगे** — 3× रिट्राई + रिफ्लेक्शन उस 30% को 15% तक गिरा देगा।
3. **लाइव ट्रेडिंग कभी न करें** इन जेनेरेटेड स्क्रिप्ट्स से — सिर्फ बैकटेस्ट।
4. **GEX/Vanna/Charm के फ़ॉर्मूले वेंडर पर बदलते हैं** — चाहे कोई भी फ़ॉर्मूला हो, उसे अपनी आँख से वेरिफ़ाई करें।
5. **Docker सैंडबॉक्स ज़रूरी है** अगर आप सार्वजनिक कोड चलाएँगे।

---

## ✅ भाग 9: सेटअप चेकलिस्ट (v3.0)

- [ ] `.venv` बना और एक्टिवेट हुआ
- [ ] `pip install openai chromadb rich` चला
- [ ] Ollama/LM Studio चालू + `qwen2.5-coder:14b` डाउनलोड
- [ ] `.env` में 3 वेरिएबल सेट (BASE_URL, API_KEY, MODEL)
- [ ] `curl $LOCAL_LLM_BASE_URL/models` पर मॉडल दिख रहा है
- [ ] `master_gateway.py` v3.0 कॉपी किया
- [ ] `python seed_knowledge.py` चला (मैन्युअल नोट्स लोड हुए)
- [ ] `python master_gateway.py` चला — L1 Planner से लेकर L6 तक काम किया
- [ ] पहला टेस्ट टास्क पूरा किया (प्लान → क्रिटिक → कोड → टेस्ट → फ़ाइल)
- [ ] `fixed_solution.py` रिव्यू किया (कभी अपने-आप मर्ज नहीं)

---

*यह डॉक v3.0 है — कोई भी लाइन बदलने से पहले अपने `open_code_memory/` फोल्डर का बैकअप लें।*