# 📑 FINAL_SYSTEM_INTEGRATION_DOCS
### Disk-Isolated Agentic Cognitive Engine — "Astra-Opus" Emulation
**वर्ज़न:** 2.0 (बग-फिक्स्ड + इंस्टीट्यूशनल माइक्रोस्ट्रक्चर + कोर नॉलेज मैट्रिक्स)

---

## 🛑 भाग 0: शुरू करने से पहले 6 सच्चाइयाँ (इन्हें पढ़ लें, वरना 3 घंटे बर्बाद होंगे)

| # | जो पहले डॉक में लिखा था | असल सच्चाई | क्या करें |
|---|---|---|---|
| 1 | "GPT Astra 6 और Claude Opus 5 का कंबाइन दिमाग" | ये नाम के कोई पब्लिक मॉडल नहीं हैं। आपका सिस्टम असल में एक **लोकल LLM** (Llama/Qwen/Mistral) चलाता है और सिस्टम-प्रॉम्ट के ज़रिए उसे "Astra-Opus" का पर्सोना देता है। | पर्सोना रखें — काम करता है। पर उम्मीद फ्रंटियर मॉडल जैसी न रखें। |
| 2 | `response.choices.message.content` | **बग था** — `choices` एक लिस्ट है। यह लाइन हमेशा क्रैश होती। | ✅ ठीक किया → `response.choices[0].message.content` |
| 3 | `if name == "main":` | **बग था** — `__` (डबल अंडरस्कोर) गायब। स्क्रिप्ट कभी खुद से रन नहीं होगी। | ✅ ठीक किया → `if __name__ == "__main__":` |
| 4 | `re.findall(r"python\n(.*?)", ...)` | **टूटी regex** — कोड ब्लॉक कभी ठीक से नहीं निकलेगा। | ✅ ठीक किया → `r"```(?:python\|py)?\s*\n(.*?)```"` |
| 5 | पूरा 12,000 कैरेक्टर टेक्स्ट एक ही embedding में | **घातक** — Vector DB का पूरा फ़ायदा खत्म। सर्च में सिर्फ़ पहला हिस्सा मिलेगा। | ✅ ठीक किया → **chunking** (1200 कैरेक्टर, 150 overlap) |
| 6 | `https://github.com/user/repo` को सीधे ingest | गिटहब का HTML पेज मेन्यू, बटन, फुटर सब ले आएगा — 90% कचरा। | ✅ ठीक किया → `raw.githubusercontent.com` + main→master fallback |

> ⚠️ **सैंडबॉक्स एक असली सैंडबॉक्स नहीं है।** `subprocess.run()` जो कोड रन करता है, वो **आपके ही यूज़र परमिशन्स** से चलता है — यानी वो आपकी फाइलें डिलीट कर सकता है, नेटवर्क कॉल कर सकता है। इसलिए भाग 9 (सुरक्षा) ज़रूर पढ़ें। सही सैंडबॉक्स = Docker कंटेनर या अलग VM।

---

## 🗺️ भाग 1: आर्किटेक्चर — 8 लेयर

```
┌─────────────────────────────────────────────────────────────┐
│ L8  इंसान (Human-in-the-Loop)   ← यहाँ आप बैठते हैं        │
├─────────────────────────────────────────────────────────────┤
│ L7  डिस्क सेपरेशन लेयर      fixed_solution.py (नई फाइल)    │
├─────────────────────────────────────────────────────────────┤
│ L6  आइसोलेशन टेस्ट लेयर     .sandbox/ + subprocess + timeout│
├─────────────────────────────────────────────────────────────┤
│ L5  कोड जनरेशन लेयर        (मंजूरी के बाद ही चालू)         │
├─────────────────────────────────────────────────────────────┤
│ L4  ऑडिट लेयर              (सिर्फ़ सुझाव, कोड नहीं)         │
├─────────────────────────────────────────────────────────────┤
│ L3  रीज़निंग कोर           Astra-Opus पर्सोना + RAG         │
├─────────────────────────────────────────────────────────────┤
│ L2  नॉलेज वॉल्ट            ChromaDB (./open_code_memory)   │
├─────────────────────────────────────────────────────────────┤
│ L1  लोकल LLM गेटवे         http://localhost:4000/v1        │
└─────────────────────────────────────────────────────────────┘
```

**काम करने का तरीका (Strict Safety Loop):**
1. स्टाइल स्कैन → प्रोजेक्ट के पुराने फाइलों से 3-4 सैंपल उठाता है।
2. RAG रिकॉल → ChromaDB से उसी डोमेन के नियम निकालता है।
3. ऑडिट → सिर्फ़ कमियाँ + सुझाव। **कोड ब्लॉक प्रिंट करना मना है।**
4. इंसान → `yes` नहीं लिखा तो सिस्टम वहीं रुक जाता है।
5. जनरेशन → मंजूरी मिलने पर पूरा कोड।
6. सैंडबॉक्स → `.sandbox/temp_sandbox_script.py` में लिखकर रन।
7. **क्रैश हुआ तो?** एरर ट्रेसबैक वापस एआई को जाता है, वो सुधार करके दोबारा भेजता है (3 कोशिशें)। यह आपके डॉक में नहीं था — यही असली "बग फिक्सिंग" है।
8. पास हुआ → `fixed_solution.py`। ओरिजिनल फाइल **कभी नहीं छूती**।

---

## 🛠️ भाग 2: स्टेप-बाय-स्टेप सेटअप (कहाँ जाना है, क्या करना है)

### स्टेप 1 — फोल्डर बनाएँ

```bash
mkdir open_code_intelligence
cd open_code_intelligence
```

### स्टेप 2 — Python वर्चुअल एनवायरनमेंट (नया, ज़रूरी)

पहले डॉक में यह नहीं था। इसके बिना पूरे कंप्यूटर का Python गड़बड़ हो सकता है।

**Windows:**
```bash
python -m venv .venv
.venv\Scripts\activate
```

**Linux / Mac:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### स्टेप 3 — आवश्यक पैकेज

```bash
pip install --upgrade pip
pip install openai chromadb
```
> ChromaDB अपना embedding मॉडल (all-MiniLM, ONNX) पहली बार रन पर खुद डाउनलोड करता है — कोई API की नहीं चाहिए।

### स्टेप 4 — लोकल LLM गेटवे चालू करें

आपका `tashfeenahmed/freellmapi` एक ऑप्शन है। पर ये ज़्यादा भरोसेमंद हैं:

| गेटवे | बेस URL | नोट |
|---|---|---|
| **Ollama** (सबसे आसान) | `http://localhost:11434/v1` | `ollama pull qwen2.5-coder:7b` |
| **LM Studio** | `http://localhost:1234/v1` | GUI, मॉडल लोड करके सर्वर ऑन करें |
| **llama.cpp server** | `http://localhost:8080/v1` | हल्का, तेज़ |
| **vLLM** | `http://localhost:8000/v1` | GPU वालों के लिए |
| FreeLLMAPI | `http://localhost:4000/v1` | आपका पहला चुनाव |

**गेटवे ज़िंदा है या नहीं — ये कमांड चलाकर पक्का करें:**

```bash
curl http://localhost:4000/v1/models
```
फ्री-लोकल टोकन के लिए:
```bash
curl -H "Authorization: Bearer free-local-token" http://localhost:4000/v1/models
```
⚠️ अगर यहाँ मॉडल की लिस्ट नहीं आई, तो आगे कुछ नहीं चलेगा। पहले यही ठीक करें।

**मॉडल का नाम नोट करें** — आपके पुराने कोड में `"smart-routing-fusion"` हार्डकोड था। वो नाम तभी चलेगा जब आपके गेटवे में वाकई वैसा मॉडल हो। नया कोड खुद-ब-खुद सही नाम चुन लेता है।

### स्टेप 5 — तीन फाइलें बनाएँ

| फ़ाइल | काम |
|---|---|
| `master_gateway.py` | मुख्य इंजन (ऑडिट → अप्रूवल → टेस्ट → फाइल) |
| `seed_knowledge.py` | सिर्फ़ ज्ञान भरने के लिए — महीने में एक बार |
| `sources.py` | सारे लिंक्स की लिस्ट (आप यहाँ नए लिंक जोड़ेंगे) |

**यह बदलाव ज़रूरी है:** पहले डॉक में ingestion का कोड मुख्य लूप के अंदर था — हर बार रन करने पर इंटरनेट से डेटा डाउनलोड होता। अब यह अलग फाइल में है।

---

## 💻 भाग 3: `master_gateway.py` — पूरा बग-फिक्स्ड कोड

```python
"""
master_gateway.py
Disk-Isolated Agentic Cognitive Engine  —  Astra-Opus Emulation
"""
import os
import re
import sys
import time
import subprocess
import urllib.request
from html import unescape

from openai import OpenAI
import chromadb
from chromadb.utils import embedding_functions

# =====================================================================
# ⚙️  कॉन्फ़िगरेशन
# =====================================================================
DB_PATH     = "./open_code_memory"
COLLECTION  = "system_intelligence_vault"

BASE_URL = os.getenv("LOCAL_LLM_BASE_URL", "http://localhost:4000/v1")
API_KEY  = os.getenv("LOCAL_LLM_API_KEY",  "free-local-token")
MODEL    = os.getenv("LOCAL_LLM_MODEL",    "smart-routing-fusion")

SANDBOX_DIR   = ".sandbox"
SANDBOX_TIMEOUT = 30          # सेकंड
MAX_RETRIES     = 3           # सैंडबॉक्स फेल होने पर एआई से दोबारा कोशिश

SKIP_DIRS  = {"open_code_memory", "node_modules", ".git", ".venv", "venv",
              "__pycache__", SANDBOX_DIR, "site-packages", ".mypy_cache"}
RESERVED   = {"master_gateway.py", "fixed_solution.py",
              "seed_knowledge.py", "sources.py"}
CODE_EXT   = (".py", ".js", ".ts", ".sol", ".ipynb")


# =====================================================================
# 🔧 यूटिलिटी
# =====================================================================
def chunk_text(text, size=1200, overlap=150):
    """लंबे डॉक्यूमेंट को ओवरलैपिंग चंक्स में तोड़ता है।"""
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
    """HTML पेज से सिर्फ़ असली टेक्स्ट निकालता है।"""
    raw = re.sub(r"(?is)<(script|style|nav|footer|header).*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return unescape(raw)


def fetch_url(url, timeout=40):
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (knowledge-ingestor/2.0)"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="ignore")
    head = raw[:3000].lower()
    if "<html" in head or "<!doctype" in head:
        return strip_html(raw)
    return raw


def github_raw(owner, repo, path="README.md", branch=None):
    """raw.githubusercontent.com से सीधा फाइल लाता है, main→master fallback।"""
    branches = [branch] if branch else ["main", "master"]
    last_err = None
    for b in branches:
        url = f"https://raw.githubusercontent.com/{owner}/{repo}/{b}/{path}"
        try:
            return url, fetch_url(url)
        except Exception as e:            # noqa: BLE001
            last_err = e
    raise RuntimeError(f"{owner}/{repo}/{path} नहीं मिला → {last_err}")


def extract_code(text):
    """एआई के जवाब से सबसे बड़ा कोड ब्लॉक निकालता है।"""
    blocks = re.findall(r"```(?:python|py|python3)?\s*\n(.*?)```", text or "", re.DOTALL)
    if blocks:
        return max(blocks, key=len).strip()
    return (text or "").strip()


def run_sandbox(code, timeout=SANDBOX_TIMEOUT):
    """
    कोड को अलग फोल्डर में लिखकर रन करता है।
    ⚠️ यह असली सैंडबॉक्स नहीं है — यह आपके ही यूज़र परमिशन्स से चलता है।
    """
    os.makedirs(SANDBOX_DIR, exist_ok=True)
    path = os.path.join(SANDBOX_DIR, "temp_sandbox_script.py")
    with open(path, "w", encoding="utf-8") as f:
        f.write(code)
    try:
        proc = subprocess.run(
            [sys.executable, "temp_sandbox_script.py"],
            capture_output=True, text=True, timeout=timeout, cwd=SANDBOX_DIR,
        )
        return proc.returncode == 0, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        return False, "", f"⏱️ Timeout: {timeout}s (इनफिनिट लूप या नेटवर्क वेट हो सकता है)"


# =====================================================================
# 📂 कंपोनेंट 1: इनफिनिटी मेमोरी वॉल्ट (ChromaDB)
# =====================================================================
class InfiniteMemoryVault:
    def __init__(self, path=DB_PATH):
        self.client = chromadb.PersistentClient(path=path)
        self.col = self.client.get_or_create_collection(
            name=COLLECTION,
            embedding_function=embedding_functions.DefaultEmbeddingFunction(),
            metadata={"hnsw:space": "cosine"},
        )

    def learn_library_rules(self, domain, topic_title, document_text):
        chunks = chunk_text(document_text)
        if not chunks:
            print(f"⚠️  [Skip] '{topic_title}' में पठनीय टेक्स्ट नहीं मिला।")
            return 0

        # पुराना वर्ज़न हटाएँ ताकि डुप्लिकेट न बने
        try:
            self.col.delete(where={"topic": topic_title})
        except Exception:                 # noqa: BLE001
            pass

        slug = re.sub(r"[^a-z0-9]+", "_", topic_title.lower()).strip("_")[:60]
        ids   = [f"{domain}_{slug}_{i}" for i in range(len(chunks))]
        metas = [{"domain": domain, "topic": topic_title, "chunk": i}
                 for i in range(len(chunks))]

        for i in range(0, len(chunks), 64):          # बैच में डालें
            self.col.add(documents=chunks[i:i + 64],
                         metadatas=metas[i:i + 64],
                         ids=ids[i:i + 64])

        print(f"📥 [Vault] '{topic_title}' [{domain}] → {len(chunks)} चंक लॉक हुए।")
        return len(chunks)

    def recall_exact_knowledge(self, query, domain=None, k=4):
        try:
            args = {"query_texts": [query], "n_results": k}
            if domain:
                args["where"] = {"domain": domain}
            res = self.col.query(**args)
            docs = (res.get("documents") or [[]])[0]
            if docs:
                return "\n---\n".join(docs)
            print(f"⚠️  [Vault] डोमेन '{domain}' में कुछ नहीं मिला — जेनेरिक नियम लगा रहे हैं।")
        except Exception as e:            # noqa: BLE001
            print(f"⚠️  [Vault] Recall fail: {e}")
        return ("Strict, deterministic, institution-grade Python. No hallucinated API "
                "parameters. No look-ahead bias. No unbounded loops. No eval/exec.")

    def count(self):
        try:
            return self.col.count()
        except Exception:                 # noqa: BLE001
            return 0


# =====================================================================
# 🧠 कंपोनेंट 2: रीज़निंग कोर (Astra-Opus पर्सोना)
# =====================================================================
MASTER_PROMPT = """You are "Astra-Opus" — an operational reasoning core emulating the
behaviour of a frontier reasoning model. You run locally inside an open-code
multi-agent infrastructure.

CRITICAL OPERATIONAL LAWS
1. [DEEP REASONING] Think step by step first. Put your reasoning inside
   thinking tags. Explore at least three independent solution paths
   (Path A, Path B, Path C) before concluding.
2. [STAGE DISCIPLINE] Obey the ACTIVE STAGE PROTOCOL absolutely.
3. [STYLE MIMICRY] Match the user's existing variable naming, logging,
   error-handling and file layout.
4. [NO HALLUCINATION] Never invent function names, API parameters or
   library arguments. If unsure, say you are unsure.

[INJECTED LIBRARY KNOWLEDGE — NEVER VIOLATE]
{knowledge}

[ACTIVE STAGE PROTOCOL]
{protocol}

[WORKSPACE STYLE TO MIMIC]
{style}
"""

AUDIT_PROTOCOL = """
STAGE: STRICT AUDIT ONLY.
Analyse the user's requirement and workspace. Identify logical errors,
security flaws, latency/architecture problems and library misuse.
Output a clean markdown checklist: PROBLEM → WHY IT MATTERS → TACTICAL FIX.
You are ABSOLUTELY FORBIDDEN from writing complete code blocks in this stage.
"""

CODING_PROTOCOL = """
STAGE: AUTHORISED IMPLEMENTATION.
The human has approved. Produce ONE complete, runnable, self-contained Python
file that solves the task end to end. Rules:
- Single code block only. No explanation after it.
- Must run with zero arguments, zero API keys, zero external data files.
- If live data is impossible, generate realistic synthetic data instead.
- Guard every network call in try/except.
- Match the workspace style provided above.
"""


class CognitiveCore:
    def __init__(self, base_url=BASE_URL, api_key=API_KEY, model=MODEL):
        self.base_url = base_url
        self.model = model
        self.client = OpenAI(base_url=base_url, api_key=api_key)

    def health_check(self):
        try:
            names = [m.id for m in self.client.models.list().data]
            print(f"✅ गेटवे ज़िंदा: {self.base_url}")
            print(f"   उपलब्ध मॉडल: {', '.join(names[:8]) or '(खाली)'}")
            if names and self.model not in names:
                print(f"⚠️  '{self.model}' नहीं मिला → '{names[0]}' इस्तेमाल कर रहे हैं।")
                self.model = names[0]
            return True
        except Exception as e:            # noqa: BLE001
            print(f"❌ गेटवे से कनेक्ट नहीं हुआ: {self.base_url}\n   {e}")
            print("   → सर्वर चालू है?  curl " + self.base_url + "/models")
            return False

    def invoke_brain(self, protocol, user_query, knowledge="", style=""):
        system = MASTER_PROMPT.format(
            knowledge=knowledge or "(none)",
            protocol=protocol,
            style=style or "(no workspace files found)",
        )
        for attempt in (1, 2):
            try:
                resp = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user_query},
                    ],
                    temperature=0.01,      # हॉलुसिनेशन कम करने के लिए
                )
                return resp.choices[0].message.content or ""
            except Exception as e:        # noqa: BLE001
                print(f"   ⚠️  कोशिश {attempt} फेल: {e}")
                time.sleep(2)
        return "⚠️ गेटवे एरर: रिक्वेस्ट पूरी नहीं हो सकी।"


# =====================================================================
# 📂 कंपोनेंट 3: वर्कस्पेस स्टाइल स्कैनर
# =====================================================================
class CodebaseScanner:
    @staticmethod
    def capture_current_folder_style(directory=".", limit=4, chars=800):
        out, n = [], 0
        for root, dirs, files in os.walk(directory):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
            for fname in sorted(files):
                if not fname.endswith(CODE_EXT) or fname in RESERVED:
                    continue
                fpath = os.path.join(root, fname)
                try:
                    with open(fpath, "r", encoding="utf-8", errors="ignore") as fh:
                        out.append(f"\n--- {fpath} ---\n{fh.read(chars)}")
                    n += 1
                except OSError:
                    continue
                if n >= limit:
                    return "".join(out)
        return "".join(out) or "(वर्कस्पेस में कोई सोर्स फाइल नहीं मिली)"


# =====================================================================
# 🤖 कंपोनेंट 4: मुख्य ऑर्केस्ट्रेटर
# =====================================================================
def run_master_cognitive_engine():
    memory = InfiniteMemoryVault()
    engine = CognitiveCore()

    print("=" * 78)
    print("🧠  DISK-ISOLATED AGENTIC COGNITIVE ENGINE  —  Astra-Opus")
    print(f"    वॉल्ट: {memory.count()} चंक   |   गेटवे: {engine.base_url}")
    print("=" * 78)

    if not engine.health_check():
        return

    # ---------------------------------------------------------------
    # स्टेज 0: स्टाइल स्कैन
    # ---------------------------------------------------------------
    print("\n🔍 [Stage 0/4] वर्कस्पेस स्टाइल स्कैन हो रहा है...")
    style = CodebaseScanner.capture_current_folder_style(".")

    task = input("\n📝 किस कोड / एल्गोरिदम का ऑडिट करना है? ").strip()
    if not task:
        print("❌ खाली टास्क — बाहर निकल रहे हैं।")
        return

    domain = (input("🏷️  डोमेन (crypto / quant / hacking / math / python): ").strip().lower()
              or "python")

    knowledge = memory.recall_exact_knowledge(task, domain=domain)

    # ---------------------------------------------------------------
    # स्टेज 1: ऑडिट — कोड नहीं
    # ---------------------------------------------------------------
    print("\n🛡️  [Stage 1/4] ऑडिट चल रहा है... (30–120 सेकंड)")
    report = engine.invoke_brain(AUDIT_PROTOCOL, f"Audit request: {task}",
                                 knowledge, style)

    print("\n" + "=" * 28 + " 📑 AUDIT REPORT " + "=" * 28)
    print(report)
    print("=" * 74)

    # ---------------------------------------------------------------
    # स्टेज 2: इंसान की मंजूरी
    # ---------------------------------------------------------------
    verdict = input("\n💬 [Stage 2/4] सहमत हैं? आगे बढ़ने के लिए 'yes': ").strip().lower()
    if verdict not in {"yes", "y", "fix", "approve", "ok", "ha", "haan"}:
        print("\n❌ रद्द कर दिया गया। वर्कस्पेस पूरी तरह अपरिवर्तित है।")
        return

    # ---------------------------------------------------------------
    # स्टेज 3: जनरेशन + सैंडबॉक्स टेस्टिंग (रिट्राई लूप के साथ)
    # ---------------------------------------------------------------
    print("\n⚡ [Stage 3/4] कोड जनरेट + सैंडबॉक्स टेस्ट...")
    code, feedback = "", ""
    passed = False

    for attempt in range(1, MAX_RETRIES + 1):
        print(f"\n   ▶️  कोशिश {attempt}/{MAX_RETRIES}")
        query = f"Write the final verified solution for: {task}"
        if feedback:
            query += ("\n\nपिछली कोशिश में यह रनटाइम एरर आया — इसे ठीक करके "
                      f"पूरा कोड दोबारा भेजें:\n{feedback[:2500]}")

        code = extract_code(engine.invoke_brain(CODING_PROTOCOL, query,
                                                knowledge, style))
        ok, out, err = run_sandbox(code)

        if ok:
            print("   ✅ सैंडबॉक्स टेस्ट पास — शून्य रनटाइम एरर।")
            if out.strip():
                print(f"\n   📊 Console Output:\n{out}")
            passed = True
            break

        print("   ❌ रनटाइम एरर पकड़ा गया — एआई को ट्रेसबैक वापस भेजा जा रहा है।")
        feedback = err

    # ---------------------------------------------------------------
    # स्टेज 4: डिस्क सेपरेशन
    # ---------------------------------------------------------------
    if not passed:
        print(f"\n⚠️  {MAX_RETRIES} कोशिशों के बाद भी टेस्ट पास नहीं हुआ।")
        print(f"अंतिम ट्रेसबैक:\n{feedback}")
        print(f"👉 ड्राफ्ट {SANDBOX_DIR}/temp_sandbox_script.py में रखा है — देखकर टास्क दोबारा लिखें।")
        return

    out_path = "fixed_solution.py"
    if os.path.exists(out_path):
        out_path = f"fixed_solution_{int(time.time())}.py"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(code)

    print("\n" + "=" * 78)
    print(f"🚀 [Stage 4/4] सुरक्षित फ़ाइल बन गई → {out_path}")
    print("   ओरिजिनल प्रोजेक्ट अनछुआ है। रिव्यू के बाद मैन्युअली मर्ज करें।")
    print("=" * 78)


if __name__ == "__main__":
    run_master_cognitive_engine()
```

---

## 🌐 भाग 4: `sources.py` — कोर नॉलेज सोर्स मैट्रिक्स

> 🔎 **ज़रूरी चेतावनी:** नीचे की लिंक्स समुदाय में प्रचलित हैं, पर रिपॉजिटरी नाम/ब्रांच बदलते रहते हैं। कोड में `main → master` fallback लगा है। फिर भी पहली बार रन करने से पहले 2-3 लिंक ब्राउज़र में खोलकर जाँच लें। जो लिंक 404 दे, उसे लिस्ट से हटा दें — बाकी सब चलता रहेगा।

```python
# sources.py  —  आप यहाँ नए लिंक जोड़ते रहें

# ─── (domain, title, owner, repo, path) ───────────────────────────────
GITHUB_SOURCES = [
    # ===== कोडिंग / सॉफ्टवेयर इंजीनियरिंग =====
    ("python",  "TheAlgorithms-Python",     "TheAlgorithms", "Python",        "README.md"),
    ("python",  "Awesome-Python",           "vinta",         "awesome-python", "README.md"),
    ("python",  "Awesome-Python-CN",        "jobbole",       "awesome-python-cn", "README.md"),
    ("coding",  "Clean-Code-Python",        "zedr",          "clean-code-python", "README.md"),
    ("coding",  "System-Design-Primer",     "donnemartin",   "system-design-primer", "README.md"),
    ("coding",  "Build-Your-Own-X",         "codecrafters-io", "build-your-own-x", "README.md"),
    ("coding",  "Coding-Interview-Univ",    "jwasham",       "coding-interview-university", "README.md"),
    ("coding",  "Free-Programming-Books",   "EbookFoundation", "free-programming-books", "README.md"),
    ("coding",  "Design-Patterns-Python",   "faif",          "python-patterns", "README.md"),

    # ===== बग फिक्सिंग / स्टैटिक एनालिसिस / टेस्टिंग =====
    ("bugfix",  "Ruff-Linter",              "astral-sh",     "ruff",           "README.md"),
    ("bugfix",  "Pytest",                   "pytest-dev",    "pytest",         "README.md"),
    ("bugfix",  "Mypy-Static-Types",        "python",        "mypy",           "README.md"),
    ("bugfix",  "Pylint",                   "pylint-dev",    "pylint",         "README.md"),
    ("bugfix",  "Semgrep",                  "semgrep",       "semgrep",        "README.md"),
    ("bugfix",  "CodeQL",                   "github",        "codeql",         "README.md"),
    ("bugfix",  "OSS-Fuzz",                 "google",        "oss-fuzz",       "README.md"),
    ("bugfix",  "Hypothesis-Testing",       "HypothesisWorks", "hypothesis",  "README.md"),

    # ===== रीज़निंग / प्रॉम्प्ट इंजीनियरिंग =====
    ("reasoning", "DSPy-Prompt-Opt",        "stanfordnlp",   "dspy",           "README.md"),
    ("reasoning", "LangChain",              "langchain-ai",  "langchain",      "README.md"),
    ("reasoning", "LM-Eval-Harness",        "EleutherAI",    "lm-evaluation-harness", "README.md"),
    ("reasoning", "Chain-of-Thought-Hub",   "FrameworksAI",  "Chain-of-Thought-Hub", "README.md"),
    ("reasoning", "Awesome-LLM-Reasoning",  "atfortes",      "Awesome-LLM-Reasoning", "README.md"),

    # ===== गणित / क्वांट मैथ =====
    ("math",    "SymPy",                    "sympy",         "sympy",          "README.md"),
    ("math",    "NumPy",                    "numpy",         "numpy",          "README.md"),
    ("math",    "Pandas",                   "pandas-dev",    "pandas",         "README.md"),
    ("math",    "SciPy",                    "scipy",         "scipy",          "README.md"),
    ("math",    "Statsmodels",              "statsmodels",   "statsmodels",    "README.md"),
    ("math",    "Arch-GARCH",               "bashtage",      "arch",           "README.md"),
    ("math",    "Ruptures-ChangePoint",     "deepcharles",   "ruptures",       "README.md"),
    ("math",    "HMMLearn-Regimes",         "hmmlearn",      "hmmlearn",       "README.md"),
    ("math",    "Scikit-Learn",             "scikit-learn",  "scikit-learn",   "README.md"),

    # ===== हैकिंग / साइबर सिक्योरिटी =====
    ("hacking", "OWASP-Top10",              "OWASP",         "www-project-top-ten", "README.md"),
    ("hacking", "PayloadsAllTheThings",     "swisskyrepo",   "PayloadsAllTheThings", "README.md"),
    ("hacking", "SecLists",                 "danielmiessler", "SecLists",     "README.md"),
    ("hacking", "HackTricks",               "HackTricks-wiki", "hacktricks",  "README.md"),
    ("hacking", "Scapy",                    "secdev",        "scapy",          "README.md"),
    ("hacking", "mitmproxy",                "mitmproxy",     "mitmproxy",      "README.md"),
    ("hacking", "SQLMap",                   "sqlmapproject", "sqlmap",         "README.md"),
    ("hacking", "Amass",                    "owasp-amass",   "amass",          "README.md"),
    ("hacking", "ZAP-Proxy",                "zaproxy",       "zaproxy",        "README.md"),
    ("hacking", "Awesome-Hacking",          "Hack-with-Github", "Awesome-Hacking", "README.md"),

    # ===== क्रिप्टो / ब्लॉकचेन / Web3 =====
    ("crypto",  "CCXT",                     "ccxt",          "ccxt",           "README.md"),
    ("crypto",  "Web3.py",                  "ethereum",      "web3.py",        "README.md"),
    ("crypto",  "OpenZeppelin-Contracts",   "OpenZeppelin",  "openzeppelin-contracts", "README.md"),
    ("crypto",  "Chainlink",                "smartcontractkit", "chainlink",   "README.md"),
    ("crypto",  "EIPs",                     "ethereum",      "EIPs",           "README.md"),
    ("crypto",  "Slither-SC-Audit",         "crytic",        "slither",        "README.md"),
    ("crypto",  "Echidna-Fuzzer",           "crytic",        "echidna",        "README.md"),
    ("crypto",  "Bitcoin-Core",             "bitcoin",       "bitcoin",        "README.md"),

    # ===== क्वांट / ट्रेडिंग / मार्केट डेटा =====
    ("quant",   "Awesome-Quant",            "wilsonfreitas", "awesome-quant",  "README.md"),
    ("quant",   "Awesome-Systematic-Trading", "paperswithbacktest", "awesome-systematic-trading", "README.md"),
    ("quant",   "ML-for-Trading",           "stefan-jansen", "machine-learning-for-trading", "README.md"),
    ("quant",   "QLib-Microsoft",           "microsoft",     "qlib",           "README.md"),
    ("quant",   "FinRL-DeepRL",             "AI4Finance-Foundation", "FinRL",  "README.md"),
    ("quant",   "FinGPT",                   "AI4Finance-Foundation", "FinGPT", "README.md"),
    ("quant",   "QuantConnect-Lean",        "QuantConnect",  "Lean",           "README.md"),
    ("quant",   "Backtrader",               "mementum",      "backtrader",     "README.md"),
    ("quant",   "VectorBT",                 "polakowo",      "vectorbt",       "README.md"),
    ("quant",   "Zipline-Reloaded",         "stefan-jansen", "zipline-reloaded", "README.md"),
    ("quant",   "PySystemTrade-Carver",     "robcarver17",   "pysystemtrade",  "README.md"),
    ("quant",   "PyPortfolioOpt",           "robertmartin8", "PyPortfolioOpt", "README.md"),
    ("quant",   "QuantStats",               "ranaroussi",    "quantstats",     "README.md"),
    ("quant",   "TA-Lib-Python",            "TA-Lib",        "ta-lib-python",  "README.md"),
    ("quant",   "yfinance",                 "ranaroussi",    "yfinance",       "README.md"),
    ("quant",   "freqtrade",                "freqtrade",     "freqtrade",      "README.md"),
    ("quant",   "Jesse",                    "jesse-ai",      "jesse",          "README.md"),
    ("quant",   "NautilusTrader",           "nautechsystems", "nautilus_trader", "README.md"),
    ("quant",   "Hummingbot-MarketMaker",   "hummingbot",    "hummingbot",     "README.md"),

    # ===== HFT / L2 ऑर्डरबुक / ऑर्डर फ्लो =====
    ("hft",     "HFTBacktest",              "nkaz001",       "hftbacktest",    "README.md"),
    ("hft",     "Cryptofeed-L2",            "bmoscon",       "cryptofeed",     "README.md"),
    ("hft",     "Orderflow-Indicators",     "tradingview",   "lightweight-charts", "README.md"),

    # ===== इंस्टीट्यूशनल ऑप्शंस / GEX =====
    ("institutional", "Awesome-Institutional-Trading", "LabinatorSolutions",
     "awesome-institutional-trading", "README.md"),
    ("institutional", "QuantLib",           "lballabio",     "QuantLib",       "README.md"),
    ("institutional", "QuantLib-Python",    "QuantLib",      "QuantLib-Python", "README.md"),
    ("institutional", "py_vollib-Greeks",   "vollib",        "py_vollib",      "README.md"),
    ("institutional", "Vollib",             "vollib",        "vollib",         "README.md"),

    # ===== इंडिया: NSE / BSE =====
    ("nse",     "Jugaad-Data",              "jugaad-py",     "jugaad-data",    "README.md"),
    ("nse",     "NSEpy",                    "swapniljariwala", "nsepy",        "README.md"),
    ("nse",     "NSEDownload",              "NSEDownload",   "NSEDownload",    "README.md"),
]


# ─── (domain, title, url) — गिटहब के अलावा बाकी सीधे लिंक ─────────────
WEB_SOURCES = [
    ("hacking", "OWASP-Top10-Live",
     "https://raw.githubusercontent.com/OWASP/Top10/master/2021/docs/index.md"),
    ("hacking", "HackTricks-Live",
     "https://raw.githubusercontent.com/HackTricks-wiki/hacktricks/master/README.md"),
    ("quant",   "Awesome-Quant-Topics",
     "https://raw.githubusercontent.com/wilsonfreitas/awesome-quant/master/README.md"),
]


# ─── (domain, title, text) — अपने खुद के नियम, हर रन पर उपलब्ध ────────
MANUAL_NOTES = [
    ("quant", "Core Microstructure Formulas", """
AUCTION MARKET THEORY: price auctions toward balance of supply and demand.
Order Book Imbalance (top of book):  OBI = (BidSize - AskSize) / (BidSize + AskSize)
   -> range [-1, +1]. Value > 0.30 sustained = bid wall absorbing sells.
Volume Delta:  Delta = AggressorBuyVol - AggressorSellVol
Cumulative Volume Delta:  CVD = running cumulative sum of Delta
Realized volatility (annualised):
   sigma = sqrt( sum((r_i - r_bar)^2) / (N-1) ) * sqrt(252)
Sharpe:  (mean_return - risk_free) / std_return ; annualise with sqrt(252)
Kelly fraction:  f* = (b*p - q) / b     where b = payoff ratio, p = win prob
Black-Scholes Gamma:
   d1 = ( ln(S/K) + (r + sigma^2/2)*T ) / (sigma*sqrt(T))
   Gamma = N'(d1) / (S * sigma * sqrt(T))
Vanna  = -N'(d1) * d2 / sigma
Charm  (approx) = -N'(d1) * (2*r*T - d2*sigma*sqrt(T)) / (2*T*sigma*sqrt(T))
Dealer Gamma Exposure (GEX), common vendor convention:
   GEX_strike = Gamma * OpenInterest * ContractMultiplier * S^2 * 0.01
   Calls positive, puts negative (assumes dealers long calls / short puts).
   NOTE: sign convention differs across vendors - always state yours explicitly.
GAMMA FLIP / ZERO-GAMMA LEVEL = spot price where total dealer GEX = 0.
   Below it -> negative gamma -> dealers chase moves -> volatility expands.
   Above it -> positive gamma -> dealers damp moves -> price pins to strikes.
"""),
    ("quant", "Liquidation and Stop-Hunt Mechanics", """
FORCED LIQUIDATION (isolated margin, linear USDT perpetual, approx):
   Long  liq price ~= Entry * (1 - 1/Leverage + MMR)
   Short liq price ~= Entry * (1 + 1/Leverage - MMR)
   MMR = maintenance margin rate from the exchange's tier table.
REAL liquidation data (not estimated):
   Binance USD-M futures forceOrder stream: wss://fstream.binance.com/ws/!forceOrder@arr
   Binance mark price stream:                wss://fstream.binance.com/ws/!markPrice@arr
   Open interest history:  GET /futures/data/openInterestHist
LIQUIDITY POOL / HIDDEN STOP concept:
   Retail stop-losses cluster just beyond recent swing highs/lows and round numbers.
   Aggregated stop clusters appear as dense bands on a liquidation heatmap.
   A 'sweep' = price spikes through such a band on high volume, then reverts.
   Detection: high |Delta| spike + fast wick + immediate reclaim of prior range.
COST OF CARRY / FUNDING: funding_rate * 3 per day (8h intervals) on perps.
"""),
    ("python", "Safety Rules I Never Want Broken", """
1. NEVER use eval() or exec() on network or user-derived data.
2. NEVER build SQL with string interpolation - use parameterised queries.
3. ALWAYS wrap network calls in try/except with finite timeout.
4. NEVER hardcode an API secret inside a script - read from env.
5. ALWAYS use Decimal or round() for money, never raw float arithmetic chain.
6. ALWAYS bound every while loop with a max-iteration counter.
7. Prefer pathlib.Path over string path concatenation.
8. Type-hint every public function signature.
"""),
]


# ─── (domain, title, file_path) — आपकी लोकल फाइलें ───────────────────
LOCAL_FILES = [
    # ("crypto", "My Trading Playbook", "my_notes/web3_guide.txt"),
    # ("quant",  "My Backtest Rules",   "my_notes/rules.md"),
]
```

---

## 🌐 भाग 5: सोर्स मैट्रिक्स — कौन-सा लिंक किस लिए (क्विक गाइड)

### 🔵 कोडिंग + बग फिक्सिंग

| ज़रूरत | सोर्स | क्यों |
|---|---|---|
| एल्गोरिदम पैटर्न | `TheAlgorithms/Python` | हज़ारों वर्किंग रेफरेंस इम्प्लीमेंटेशन |
| कोड स्टाइल | `faif/python-patterns` | डिज़ाइन पैटर्न का साफ़ Python |
| बग पकड़ना | `astral-sh/ruff`, `pylint-dev/pylint` | स्टैटिक एनालिसिस रूल्स |
| टाइप बग | `python/mypy` | स्ट्रक्चरल बग रनटाइम से पहले |
| टेस्ट जनरेशन | `HypothesisWorks/hypothesis` | प्रॉपर्टी-बेस्ड टेस्टिंग |
| सिक्योरिटी बग | `semgrep/semgrep`, `github/codeql` | रियल CVE पैटर्न |
| आर्किटेक्चर | `donnemartin/system-design-primer` | स्केलिंग डिज़ाइन |

### 🟢 रीज़निंग + मैथ

| ज़रूरत | सोर्स |
|---|---|
| प्रॉम्प्ट ऑप्टिमाइज़ेशन | `stanfordnlp/dspy` |
| चेन-ऑफ-थॉट पैटर्न | `FrameworksAI/Chain-of-Thought-Hub` |
| सिंबॉलिक मैथ | `sympy/sympy` |
| सांख्यिकी / टाइम सीरीज़ | `statsmodels/statsmodels` |
| वोलेटिलिटी मॉडलिंग (GARCH) | `bashtage/arch` |
| रीजीम चेंज डिटेक्शन | `deepcharles/ruptures`, `hmmlearn/hmmlearn` |
| मार्केट रीजीम (HMM) | `hmmlearn/hmmlearn` |

### 🔴 हैकिंग / सिक्योरिटी

| ज़रूरत | सोर्स |
|---|---|
| वेब vuln चेकलिस्ट | `OWASP/www-project-top-ten` |
| पेलोड रेफरेंस | `swisskyrepo/PayloadsAllTheThings` |
| वर्डलिस्ट | `danielmiessler/SecLists` |
| प्रैक्टिकल ट्रिक्स | `HackTricks-wiki/hacktricks` |
| पैकेट क्राफ्टिंग | `secdev/scapy` |
| स्मार्ट कॉन्ट्रैक्ट ऑडिट | `crytic/slither`, `crytic/echidna` |

### 🟣 क्रिप्टो अल्गो ट्रेडिंग

| ज़रूरत | सोर्स |
|---|---|
| एक्सचेंज कनेक्टर (100+) | `ccxt/ccxt` |
| L2/L3 ऑर्डरबुक वेबसॉकेट | `bmoscon/cryptofeed` |
| HFT बैकटेस्ट (क्यू मॉडल, VAMP) | `nkaz001/hftbacktest` |
| इंस्टीट्यूशनल-ग्रेड फ्रेमवर्क | `nautechsystems/nautilus_trader` |
| मार्केट मेकिंग | `hummingbot/hummingbot` |
| बैकटेस्ट इंजन | `QuantConnect/Lean`, `mementum/backtrader`, `polakowo/vectorbt` |
| ML-आधारित क्वांट प्लेटफ़ॉर्म | `microsoft/qlib` |
| डीप-RL ट्रेडिंग | `AI4Finance-Foundation/FinRL` |
| सिस्टमैटिक ट्रेडिंग (रोब कार्वर) | `robcarver17/pysystemtrade` |
| पोर्टफोलियो ऑप्टिमाइज़ेशन | `robertmartin8/PyPortfolioOpt` |
| परफॉर्मेंस रिपोर्ट | `ranaroussi/quantstats` |
| इंडिकेटर्स | `TA-Lib/ta-lib-python` |

### 🟠 इंस्टीट्यूशनल माइक्रोस्ट्रक्चर (GEX / लिक्विडेशन)

| अवधारणा | कहाँ से ज्ञान लें |
|---|---|
| डीलर Gamma/Vanna/Charm फ्लो | `LabinatorSolutions/awesome-institutional-trading` |
| ऑप्शन ग्रीक्स (Vollib) | `vollib/py_vollib` |
| इंडस्ट्री-स्टैंडर्ड प्राइसिंग | `lballabio/QuantLib` |
| लिक्विडेशन ट्रैकिंग रेपो | GitHub टॉपिक: `github.com/topics/liquidation` — सर्च करें |
| GEX कैलकुलेटर (ओपन सोर्स) | GitHub सर्च: `gamma exposure gex python` |
| ऑर्डर फ्लो / फुटप्रिंट | GitHub सर्च: `orderflow footprint python` |
| लिक्विडेशन हीटमैप | GitHub सर्च: `liquidation heatmap binance` |

**L2/लिक्विडेशन डेटा के असली, फ्री सोर्स (सबसे कीमती हिस्सा):**

| डेटा | एंडपॉइंट |
|---|---|
| **असली फोर्स-लिक्विडेशन स्ट्रीम** | `wss://fstream.binance.com/ws/!forceOrder@arr` |
| मार्क प्राइस + फंडिंग | `wss://fstream.binance.com/ws/!markPrice@arr` |
| L2 डेप्थ स्नैपशॉट | `https://fapi.binance.com/fapi/v1/depth?symbol=BTCUSDT&limit=1000` |
| ओपन इंटरेस्ट हिस्ट्री | `https://fapi.binance.com/futures/data/openInterestHist?symbol=BTCUSDT&period=5m` |
| एग्रीगेटेड ट्रेड्स (CVD हेतु) | `wss://fstream.binance.com/ws/btcusdt@aggTrade` |
| NSE ऑप्शन चेन | `https://www.nseindia.com/api/option-chain-indices?symbol=NIFTY` *(कुकीज़/हेडर्स चाहिए)* |
| NSE EOD डेटा | `jugaad-py/jugaad-data` लाइब्रेरी से |

> 💡 **Binance का `!forceOrder@arr` असली इंस्टीट्यूशनल-ग्रेड डेटा है और बिल्कुल फ्री है।** हेज फंड यही डेटा हज़ारों डॉलर में खरीदते हैं। इसे `MANUAL_NOTES` में फ़ॉर्मूला के साथ डालकर आपका एआई इसे सही इस्तेमाल कर सकेगा।

### 🟡 भारत: NSE / BSE

| ज़रूरत | सोर्स |
|---|---|
| EOD ऑप्शन + इक्विटी | `jugaad-py/jugaad-data` |
| पुरानी नोटबुक एक्सपोर्ट्स | `swapniljariwala/nsepy` |
| Bhavcopy डाउनलोडर | `NSEDownload/NSEDownload` |
| लाइव ऑप्शन चेन | NSE का अनऑफिशियल API (ब्राउज़र कुकीज़ ज़रूरी) |
| F&O OI एनालिसिस | GitHub सर्च: `nse option chain open interest python` |

---

## 🌱 भाग 6: `seed_knowledge.py` — ज्ञान भरने का तरीका

```python
"""
seed_knowledge.py  —  महीने में एक बार चलाएँ, यह मुख्य इंजन से अलग है।
"""
import os
import re
import sys

from master_gateway import (InfiniteMemoryVault, fetch_url, github_raw,
                            strip_html, chunk_text)
import sources


class KnowledgeIngestor:
    def __init__(self, vault):
        self.vault = vault

    def from_text(self, domain, title, text):
        return self.vault.learn_library_rules(domain, title, text)

    def from_url(self, domain, title, url, max_chars=400_000):
        print(f"🌐 {url}")
        try:
            text = fetch_url(url)
        except Exception as e:                      # noqa: BLE001
            print(f"❌ डाउनलोड फेल: {e}")
            return 0
        return self.vault.learn_library_rules(domain, title, text[:max_chars])

    def from_github(self, domain, title, owner, repo, path="README.md"):
        try:
            url, text = github_raw(owner, repo, path)
        except Exception as e:                      # noqa: BLE001
            print(f"❌ {owner}/{repo} फेल: {e}")
            return 0
        print(f"🌐 {url}")
        return self.vault.learn_library_rules(domain, title, text)

    def from_file(self, domain, title, path):
        if not os.path.exists(path):
            print(f"⚠️  लोकल फ़ाइल नहीं मिली: {path}")
            return 0
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return self.vault.learn_library_rules(domain, title, f.read())


def main():
    vault = InfiniteMemoryVault()
    ing = KnowledgeIngestor(vault)

    print("=" * 70)
    print("🌱 नॉलेज सीडिंग शुरू — इस सत्र में सब कुछ लोकल डिस्क पर लॉक हो जाएगा")
    print("=" * 70)

    # 1) गिटहब रेपो
    #    ध्यान: पहली बार चलाने पर नीचे की लाइनों को अनकमेंट करें।
    #    बाद में आप इसे चालू ही रख सकते हैं — डुप्लिकेट अपने-आप हट जाते हैं।
    # for domain, title, owner, repo, path in sources.GITHUB_SOURCES:
    #     ing.from_github(domain, title, owner, repo, path)

    # 2) सीधे वेब लिंक
    # for domain, title, url in sources.WEB_SOURCES:
    #     ing.from_url(domain, title, url)

    # 3) आपके खुद के नियम — ये हर बार लोड करें, ये सबसे कीमती हैं
    for domain, title, text in sources.MANUAL_NOTES:
        ing.from_text(domain, title, text)

    # 4) लोकल फाइलें
    for domain, title, path in sources.LOCAL_FILES:
        ing.from_file(domain, title, path)

    print("=" * 70)
    print(f"🎉 पूरा हुआ। वॉल्ट में अब {vault.count()} चंक हैं।")
    print("=" * 70)


if __name__ == "__main__":
    main()
```

### चलाने का क्रम (पहली बार)

```bash
# 1. सिर्फ़ मैन्युअल नियम + फॉर्मूले लोड करें (ये कभी फेल नहीं होंगे, 5 सेकंड)
python seed_knowledge.py

# 2. अब seed_knowledge.py में GITHUB_SOURCES वाला लूप अनकमेंट करें, फिर:
python seed_knowledge.py
#    (इसमें 20–60 मिनट लग सकते हैं। बीच में रोकने से कोई नुकसान नहीं — चंक्स बनते रहते हैं।)

# 3. अब मुख्य इंजन:
python master_gateway.py
```

> 💡 **टिप:** 50+ रेपो एक साथ डालने की ज़रूरत नहीं। जिस लाइब्रेरी पर आज काम करना है, सिर्फ़ उसी को अनकमेंट करें। कम चंक = तेज़ और सटीक सर्च।

### नया ज्ञान जोड़ने के 3 तरीके

| तरीका | कब इस्तेमाल करें | कैसे |
|---|---|---|
| **इंटरनेट लिंक** | नई लाइब्रेरी सीखनी है | `from_url(...)` में raw टेक्स्ट/MD लिंक डालें। ⚠️ HTML पेज नहीं, **raw** लिंक। |
| **लोकल फाइल** | आपके पास .txt/.md/.py गाइड है | `LOCAL_FILES` में `(domain, title, "path")` जोड़ें |
| **सीधा टेक्स्ट** | आपका अपना नियम है | `MANUAL_NOTES` में ट्रिपल-कोट में लिख दें |

---

## 🔄 भाग 7: रोज़ का वर्कफ़्लो (क्या-कहाँ-कैसे)

```
टर्मिनल खोलें
   ↓
.venv\Scripts\activate          ← (Linux/Mac: source .venv/bin/activate)
   ↓
गेटवे चालू है?  →  curl http://localhost:4000/v1/models
   ↓ (हाँ)
python master_gateway.py
   ↓
📝 टास्क लिखें:  "मेरे CCXT ऑर्डर एक्ज़ीक्यूशन स्क्रिप्ट में slippage bug है, ठीक करो"
🏷️  डोमेन:       crypto
   ↓
📑 ऑडिट रिपोर्ट पढ़ें — कोड नहीं, सिर्फ़ कमियाँ और सुझाव आएँगे
   ↓
💬 ठीक लगा?  →  yes लिखें
   ↓
⚡ .sandbox/ में कोड लिखा जाएगा और रन होगा
   ↓
   ✅ पास  →  🚀 fixed_solution.py बन गई
   ❌ फेल  →  ट्रेसबैक एआई को वापस जाता है, वो सुधार कर री-ट्राई करता है (3 बार)
   ↓
fixed_solution.py रिव्यू करें  →  संतुष्ट हों तो मैन्युअली मर्ज करें
```

### नियम जो कभी न तोड़ें

1. 📄 `master_gateway.py`, `seed_knowledge.py`, `sources.py` — ये 3 फाइलें आपके प्रोजेक्ट के अंदर ही रहें, ताकि स्कैनर इन्हें छोड़ सके।
2. 🚫 **जेनेरेटेड कोड को कभी अपने-आप मुख्य फाइल में मर्ज न करें।** हमेशा खुद आँख से देखें।
3. 💾 `fixed_solution.py` हर बार ओवरराइट नहीं होगी — टाइमस्टैम्प लग जाता है। फ़ायदा: पुराना वर्ज़न नहीं खोएगा।
4. 🔑 API सीक्रेट `.env` फाइल में रखें, कभी स्क्रिप्ट के अंदर नहीं।
5. 🔍 हर हफ़्ते एक बार `python seed_knowledge.py` चलाकर नॉलेज रिफ्रेश करें।

---

## 🩺 भाग 8: ट्रबलशूटिंग

| लक्षण | वजह | इलाज |
|---|---|---|
| `Connection refused` | LLM गेटवे बंद है | सर्वर चालू करें, फिर `curl .../v1/models` से जाँचें |
| `model not found` | मॉडल का नाम गलत | कोड खुद नाम बदल लेता है — लॉग देखें, या `.env` में `LOCAL_LLM_MODEL` सेट करें |
| `chromadb.errors.DuplicateIDError` | पुराना डेटा रह गया | `seed_knowledge.py` दोबारा चलाएँ (यह खुद पुराना हटा देता है) |
| ऑडिट रिपोर्ट खाली | मॉडल बहुत छोटा या लोड नहीं | 7B+ कोडिंग मॉडल चुनें (जैसे Qwen2.5-Coder) |
| हर बार "डोमेन में कुछ नहीं मिला" | उस डोमेन में डेटा नहीं डाला | `seed_knowledge.py` चलाकर उस डोमेन का डेटा डालें |
| सैंडबॉक्स में Timeout | कोड में इनफिनिट लूप | `SANDBOX_TIMEOUT` बढ़ाएँ या टास्क में "no infinite loops" लिखें |
| `ModuleNotFoundError` सैंडबॉक्स में | वो लाइब्रेरी इंस्टॉल नहीं | `.venv` में `pip install <package>` |
| सर्च रिज़ल्ट असंगत | चंक साइज़ ठीक नहीं | `chunk_text(size=...)` 800–1500 के बीच ट्यून करें |
| गिटहब लिंक 404 | ब्रांच `main` नहीं, `master` है | कोड में fallback है; फिर भी फेल हो तो `sources.py` से वो लाइन हटा दें |
| सब धीमा चल रहा है | बहुत सारे चंक | वॉल्ट को अलग-अलग डोमेन के लिए 2-3 फोल्डर में बाँटें |

---

## 🛡️ भाग 9: सुरक्षा — जो आपके पहले डॉक में नहीं था

आपका सिस्टम LLM का जनरेट किया हुआ कोड सीधे आपके कंप्यूटर पर रन करता है। यह **खतरा** है। कम से कम इतना करें:

1. **वर्चुअल एनवायरनमेंट** में चलाएँ (भाग 2, स्टेप 2) — पूरा सिस्टम नहीं गड़बड़ होगा।
2. **`SANDBOX_TIMEOUT = 30`** रखें — इनफिनिट लूप कंप्यूटर नहीं लटकाएगा।
3. **अलग फोल्डर से चलाएँ** — `.sandbox/` किसी ज़रूरी डेटा वाले फोल्डर के अंदर न हो।
4. **असली सैंडबॉक्स चाहिए तो Docker:**

   ```bash
   docker run --rm -i --network=none --memory=512m --cpus=1 \
     -v "%cd%\.sandbox:/work" -w /work python:3.12-slim \
     python temp_sandbox_script.py
   ```
   इससे कोड नेटवर्क भी नहीं कर सकेगा, और 512MB से ज़्यादा रैम नहीं खा सकेगा।

5. **लाइव ट्रेडिंग कभी न करें** इस जेनेरेटेड कोड से। पेपर ट्रेडिंग / बैकटेस्ट तक सीमित रहें। ब्रोकर API कीज़ अलग अकाउंट में रखें जिसमें पैसा न हो।
6. **कभी `eval()` / `exec()`** वाले कोड को रन न करें — मैन्युअली देखें।
7. LLM का जनरेट किया हुआ कोड **कभी-कभी सही दिखता है पर गणित गलत होता है** (खासकर GEX, ग्रीक्स, लिक्विडेशन प्राइस)। हर फ़ॉर्मूला अपने हाथ से एक बार वेरिफ़ाई करें।

---

## 🚀 भाग 10: रोडमैप — अगले अपग्रेड

| प्राथमिकता | अपग्रेड | फ़ायदा |
|---|---|---|
| 🔴 उच्च | Docker सैंडबॉक्स को डिफ़ॉल्ट बनाना | असली आइसोलेशन |
| 🔴 उच्च | `MANUAL_NOTES` में और फ़ॉर्मूले भरना | एआई गणित गलत नहीं करेगा |
| 🟠 मध्यम | डोमेन-वाइज़ अलग ChromaDB कलेक्शन | सर्च ज़्यादा सटीक |
| 🟠 मध्यम | स्ट्रीमिंग आउटपुट (`stream=True`) | लंबे जनरेशन में इंतज़ार कम |
| 🟠 मध्यम | फ्लेक-8 + ब्लैक को सैंडबॉक्स से पहले चलाना | बहुत से बग पहले ही पकड़े जाएँगे |
| 🟢 निम्न | `fixed_solution.py` का डिफ़ डिफ़ व्यू | मर्ज करने से पहले बदलाव दिखें |
| 🟢 निम्न | लोकल LLM को फाइन-ट्यून (LoRA) | आपके स्टाइल का आदी हो जाएगा |

---

## ✅ भाग 11: सेटअप चेकलिस्ट (प्रिंट करके रखें)

- [ ] फोल्डर बना: `open_code_intelligence`
- [ ] वर्चुअल एनवायरनमेंट बना और एक्टिवेट हुआ
- [ ] `pip install openai chromadb` चला
- [ ] लोकल LLM गेटवे चालू है
- [ ] `curl .../v1/models` पर मॉडल लिस्ट आ रही है
- [ ] `master_gateway.py` सेव हुई (भाग 3 का कोड)
- [ ] `seed_knowledge.py` सेव हुई (भाग 6 का कोड)
- [ ] `sources.py` सेव हुई (भाग 4 का कोड)
- [ ] `python seed_knowledge.py` चला — `MANUAL_NOTES` लोड हुए
- [ ] `python master_gateway.py` चला — हेल्थ चेक पास हुआ
- [ ] पहला टेस्ट टास्क रन किया
- [ ] `fixed_solution.py` बनी और रिव्यू किया
- [ ] `.sandbox/` फोल्डर `.gitignore` में डाल दिया
- [ ] `open_code_memory/` फोल्डर `.gitignore` में डाल दिया

---

*यह डॉक एक जीवित दस्तावेज़ है — जब भी नई लाइब्रेरी सीखें, `sources.py` में जोड़ दें और ऊपर वाली टेबल अपडेट कर दें।*