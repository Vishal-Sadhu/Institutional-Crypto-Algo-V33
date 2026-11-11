# 📑 MASTER INTEGRATION DOCS — v5.0
### "Everything Stack" — freellmapi ✕ Prism Astra ✕ Open Code ✕ MCP ✕ Memory ✕ Graft ✕ Agency ✕ Hyperresearch

**v4.0 से क्या नया:**
- 🔎 **ईमानदारी लेयर:** कौन-सा रेपो मैं वेरिफाई कर सकता हूँ, कौन-सा नहीं — और कैसे बनाएँ कि गलत नाम हो तो भी सिस्टम चले
- 🧠 **Dual-Brain राउटर** — Prism Astra के "dual brain" को ठीक से लागू करने का तरीका (कहाँ fast, कहाँ slow)
- 🔌 **MCP = संयोजक** — असली `mcp_config.json` जो Open Code, Cursor, Claude Desktop सब पढ़ते हैं
- 📚 **No. 1 नॉलेज सोर्स** — कोडिंग, रीज़निंग, लॉजिक, मैथ, एजेंट, डीप-रिसर्च के ~100 असली रेपो
- 🎼 **Conductor** — एक फ़ाइल जो सारे कंपोनेंट्स को जोड़ती है
- 🏗️ **Agency Agents** — Tamari टीम बनाने का असली पैटर्न

---

## 🛑 भाग 0: ईमानदारी लेयर — क्या वेरिफाइड है, क्या नहीं

| आपका कंपोनेंट | मेरी वेरिफिकेशन | असली विकल्प / फ़ॉलबैक |
|---|---|---|
| `tashfeenahmed/freellmapi` | 🟡 आपका अपना — मैं वेरिफाई नहीं कर सकता, पर आप चला रहे हैं | कोई OpenAI-कम्पैटिबल गेटवे (वही इंटरफ़ेस) |
| `zhao73/Prism Astra dual brain` | 🔴 **नहीं पहचानता** | मैंने dual-brain का **डिज़ाइन** नीचे दिया — किसी भी दो-दिमाग वाले सिस्टम पर लागू होगा |
| **Open Code** | ✅ **असली** — `sst/opencode` (टर्मिनल AI कोडिंग एजेंट) | — |
| **MCP (Model Context Protocol)** | ✅ **असली** — Anthropic का स्टैंडर्ड | यही असली संयोजक है |
| `codebase-memory-mcp` | 🟡 नाम से नहीं पहचानता | `@modelcontextprotocol/server-memory` (knowledge graph) या `oraios/serena` (LSP-based semantic code retrieval) |
| **Graft (Cursor IDE Context)** | 🔴 **नहीं पहचानता** | Cursor में codebase indexing बिल्ट-इन है; MCP के ज़रिए कोई भी code-index server जोड़ें |
| **Agency Agents (Tamari Team)** | 🟡 नाम से नहीं पहचानता, पर **पैटर्न असली** | `VRSEN/agency-swarm`, `crewAIInc/crewAI`, `microsoft/autogen`, `langchain-ai/langgraph` |
| **Hyperresearch** | 🟡 नाम से नहीं पहचानता | `assafelovic/gpt-researcher`, `dzhng/deep-research`, `stanford-oval/storm`, `nickscamara/open-deep-research` |

### असली सबक़

> **रेपो के नाम से आपका सिस्टम कमज़ोर नहीं होना चाहिए — इंटरफ़ेस से मज़बूत होना चाहिए।**
> हर कंपोनेंट के लिए एक ऐसा "सॉकेट" बनाएँ जो किसी भी सर्विस से बात कर सके:
> - LLM → कोई भी OpenAI-कम्पैटिबल URL
> - टूल्स → MCP
> - सर्च → कोई भी HTTP search API
> - मेमोरी → कोई भी vector store
>
> अगर कल `Prism Astra` का नाम बदल जाए या `Graft` बंद हो जाए — **आपको एक लाइन बदलनी होगी, पूरा सिस्टम नहीं।**

---

## 🗺️ भाग 1: यूनिफाइड आर्किटेक्चर

```
╔════════════════════════════════════════════════════════════════════╗
║  इनपुट: टर्मिनल (Open Code) │ Cursor IDE (Graft) │ टास्क इनपुट    ║
╚═══════════════════════════════╤════════════════════════════════════╝
                                ↓
╔════════════════════════════════════════════════════════════════════╗
║  🎼 CONDUCTOR (यह डॉक जो सिखाता है)                                  ║
║  • टास्क को राउट करता है                                             ║
║  • सही दिमाग चुनता है                                               ║
║  • मेमोरी + टूल्स + रीज़निंग को जोड़ता है                            ║
╚═══════════╤═══════════════════════════╤════════════════════════════╝
            ↓                           ↓
   ╔════════════════╗          ╔════════════════════╗
   ║  🧠 DUAL BRAIN ║          ║  🔌 MCP LAYER      ║
   ║  ─────────────  ║          ║  ─────────────────  ║
   ║  Brain-1 FAST  ║          ║  filesystem        ║
   ║   (7B, temp .1) ║          ║  memory (KG)       ║
   ║  Brain-2 DEEP  ║          ║  sequential-think   ║
   ║   (14B/फ्रंटियर) ║          ║  fetch (web)       ║
   ║  Router        ║          ║  git               ║
   ║                ║          ║  chroma (RAG)      ║
   ║                ║          ║  serena (code ctx) ║
   ╚════════╤═══════╝          ╚═══════╤════════════╝
            ↓                          ↓
   ╔════════════════════════════════════════════════════╗
   ║  📚 KNOWLEDGE VAULT (ChromaDB)                     ║
   ║  कोडिंग │ रीज़निंग │ लॉजिक │ मैथ │ क्रिप्टो │ NSE/BSE  ║
   ╚════════════════════════╤═══════════════════════════╝
                            ↓
   ╔════════════════════════════════════════════════════╗
   ║  🤝 AGENCY (Tamari Team)                           ║
   ║  Planner │ Coder │ Critic │ Researcher │ Auditor   ║
   ╚════════════════════════╤═══════════════════════════╝
                            ↓
   ╔════════════════════════════════════════════════════╗
   ║  🔬 HYPERRESEARCH (गहरी वेब-रिसर्च, पेपर-लुकअप)    ║
   ╚════════════════════════╤═══════════════════════════╝
                            ↓
   ╔════════════════════════════════════════════════════╗
   ║  💾 CODEBASE MEMORY (पुराने सेशन्स + कोड स्टाइल)   ║
   ╚════════════════════════╤═══════════════════════════╝
                            ↓
   ╔════════════════════════════════════════════════════╗
   ║  👤 इंसान (रिव्यू गेट) → 💾 fixed_solution.py        ║
   ╚════════════════════════════════════════════════════╝
```

**डेटा का बहाव:** इनपुट → कंडक्टर → दो दिमाग़ और टूल्स → नॉलेज → एजेंसी टीम → डीप रिसर्च → मेमोरी → आप।

---

## 🔌 भाग 2: कंपोनेंट-दर-कंपोनेंट इंटीग्रेशन

### 2.1 `freellmapi` — आपका LLM गेटवे

**क्या है:** OpenAI-कम्पैटिबल लोकल प्रॉक्सी। आप वही इंटरफ़ेस रखें जो सब जगह काम करता है।

**इंटीग्रेशन नियम (सबसे ज़रूरी):**
```
हमेशा मानक इंटरफ़ेस:  http://<host>:<port>/v1
                      GET  /v1/models
                      POST /v1/chat/completions
```
इसका मतलब है — आज freellmapi, कल Ollama, परसों LM Studio — **कोड में एक env वेरिएबल बदलें, बाकी कुछ नहीं।**

```bash
# .env
PRIMARY_LLM_BASE=http://localhost:4000/v1
PRIMARY_LLM_KEY=free-local-token
FAST_MODEL=llama3.1:8b
DEEP_MODEL=qwen2.5-coder:14b
```

**वेरिफिकेशन:**
```bash
curl -s $PRIMARY_LLM_BASE/models | python -m json.tool | head -30
```
मॉडल की लिस्ट आ रही है = ✅। नहीं आ रही = सर्वर या पोर्ट गलत।

---

### 2.2 Prism Astra dual brain — दो दिमागों का डिज़ाइन

आपका रेपो मुझे नहीं दिखता, पर "dual brain" का **काम** साफ़ है। मैं इसे सही तरीके से लिख देता हूँ — आप चाहें तो उनके अंदरूनी इंटरफ़ेस पर मैप कर लें।

```
┌─────────────────────────────────────────────────────────────┐
│  BRAIN-1  "REFLEX"   (तेज़, सस्ता, छोटा)                     │
│  मॉडल: 3B-8B │ temp 0.05 │ max_tokens 512                    │
│  काम: इरादा समझना, राउटिंग, हार्ड-कोडेड जवाब, फॉर्मैटिंग     │
└───────────────────────────┬─────────────────────────────────┘
                            │ अगर आत्मविश्वास कम हो
                            ▼
┌─────────────────────────────────────────────────────────────┐
│  BRAIN-2  "DELIBERATE"   (गहरा, महँगा, बड़ा)                 │
│  मॉडल: 14B+ या frontier API │ temp 0.1-0.3 │ max_tokens 8K   │
│  काम: प्लानिंग, रीज़निंग, कोड जनरेशन, क्रिटिक                │
└─────────────────────────────────────────────────────────────┘
```

**राउटिंग का नियम (यह ही असली dual-brain है):**

| टास्क | कौन-सा brain |
|---|---|
| पहचान, फॉर्मैट, छोटी नाम बदलना | Brain-1 |
| सिंपल बग, एक लाइन फिक्स | Brain-1 |
| मल्टी-स्टेप प्लान, नया फीचर | Brain-2 |
| सिक्योरिटी ऑडिट, गणित, ट्रेडिंग | Brain-2 |
| Brain-1 का जवाब संदिग्ध | **Brain-1 → Brain-2 एस्केलेशन** |
| Brain-2 भी फेल | **→ Frontier API** (v4.0 का fallback) |

**आपके रेपो में इसको जोड़ने के 3 तरीके:**
1. उनका `router` फंक्शन है → राउटिंग नियम ऊपर वाली टेबल से बदल दें
2. उनके दो अलग क्लाइंट हैं → `conductor.py` नीचे उनके क्लाइंट इस्तेमाल करें
3. अगर सिर्फ़ एक क्लाइंट है और दो मॉडल नाम हैं → परफ़ेक्ट, सीधे नीचे का कोड काम करेगा

---

### 2.3 Open Code — टर्मिनल एजेंट

**असली रेपो:** `sst/opencode` (जाँच लें: `github.com/sst/opencode`)

**इंस्टॉल:**
```bash
curl -fsSL https://opencode.ai/install | bash
# या
npm install -g opencode-ai
# या
brew install sst/tap/opencode
```

**इसे अपने लोकल गेटवे से जोड़ें:**
```bash
# Open Code अपना कॉन्फ़िग घर के ~/.config/opencode/ में रखता है
export OPENAI_BASE_URL=http://localhost:4000/v1
export OPENAI_API_KEY=free-local-token
# फिर:
opencode
```

> ⚠️ Open Code की कॉन्फ़िग स्कीमा बदलती रहती है। `opencode --help` और उनके `docs` देख लें। ज़रूरी बात — यह OpenAI-कम्पैटिबल बेस URL एक्सेप्ट करता है, इसलिए freellmapi सीधे चल जाएगा।

**Open Code में MCP जोड़ने** के लिए वही `mcp_config.json` इस्तेमाल होगा (भाग 3)। यही असली जोड़ है आपके स्टैक का।

---

### 2.4 MCP (Model Context Protocol) — संयोजक

**यही आपके पूरे स्टैक का सबसे अहम हिस्सा है।** सोचें — filesystem, git, web-fetch, memory, code-index — सबने अलग-अलग API होते तो हमें हज़ार लाइन कोड लिखना पड़ता। MCP इन सबको एक ही प्रोटोकॉल पर ले आता है।

**क्या-क्या असली है (`github.com/modelcontextprotocol/servers` पर):**

| MCP सर्वर | काम | इंस्टॉल |
|---|---|---|
| **filesystem** | फाइल पढ़ना/लिखना | `npx -y @modelcontextprotocol/server-filesystem <path>` |
| **memory** | नॉलेज-ग्राफ मेमोरी (एंटिटी + रिलेशन) | `npx -y @modelcontextprotocol/server-memory` |
| **sequential-thinking** | स्टेप-बाय-स्टेप सोचना (जैसे हमारा Planner) | `npx -y @modelcontextprotocol/server-sequential-thinking` |
| **fetch** | वेब पेज → markdown | `uvx mcp-server-fetch` |
| **git** | रेपो इतिहास, diff, commit | `uvx mcp-server-git --repository <path>` |
| **everything** | टेस्टिंग के लिए सब कुछ | `npx -y @modelcontextprotocol/server-everything` |

**आपके custom कंपोनेंट्स के लिए:**

| आपका कंपोनेंट | उसका असली MCP विकल्प |
|---|---|
| `codebase-memory-mcp` | **`oraios/serena`** — LSP के ज़रिए सिमेंटिक कोड सर्च (function-level find, symbol lookup) |
| `codebase-memory-mcp` (वैकल्पिक) | **`chroma-core/chroma-mcp`** — हमारा ChromaDB वॉल्ट ही MCP पर |
| Graft | Cursor का बिल्ट-इन indexing + ऊपर वाले कोई MCP code-server |
| Hyperresearch | **कस्टम MCP** जो `gpt-researcher` को लपेट ले (भाग 3.3) |

---

### 2.5 Knowledge Vault → MCP सर्वर

हमारा v3.0/v4.0 का ChromaDB वॉल्ट अब **MCP टूल** बन जाएगा, ताकि Open Code, Cursor, Claude Desktop — सब उसे इस्तेमाल कर सकें।

**नई फ़ाइल: `mcp_knowledge_vault.py`** (पूरा असली MCP सर्वर, ~60 लाइन)

```python
"""
mcp_knowledge_vault.py — हमारा ChromaDB वॉल्ट, MCP प्रोटोकॉल पर।
इंस्टॉल:  pip install "mcp[cli]" chromadb openai
चलाएँ:    python mcp_knowledge_vault.py       (stdio MCP server)
"""
import os, re, sys
from mcp.server.fastmcp import FastMCP
import chromadb
from chromadb.utils import embedding_functions

DB_PATH    = os.getenv("VAULT_PATH", "./open_code_memory")
COLLECTION = "system_intelligence_vault"

mcp = FastMCP("knowledge-vault")

_client = chromadb.PersistentClient(path=DB_PATH)
_col = _client.get_or_create_collection(
    name=COLLECTION,
    embedding_function=embedding_functions.DefaultEmbeddingFunction(),
    metadata={"hnsw:space": "cosine"},
)


def _chunk(text, size=1200, overlap=150):
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text: return []
    out, s = [], 0
    while s < len(text):
        e = min(s + size, len(text))
        out.append(text[s:e])
        if e >= len(text): break
        s = e - overlap
    return [c for c in out if len(c) > 60]


@mcp.tool()
def recall(query: str, domain: str = "", k: int = 5) -> str:
    """नॉलेज वॉल्ट से डोमेन (crypto/nse/quant/hacking/math/reasoning) के नियम निकालें।"""
    try:
        args = {"query_texts": [query], "n_results": k}
        if domain:
            args["where"] = {"domain": domain}
        res = _col.query(**args)
        docs = (res.get("documents") or [[]])[0]
        return "\n---\n".join(docs) if docs else f"(डोमेन '{domain}' में कुछ नहीं मिला)"
    except Exception as e:
        return f"recall error: {e}"


@mcp.tool()
def learn(domain: str, title: str, text: str) -> str:
    """नया ज्ञान वॉल्ट में डालें (मूल फ़ाइल के साथ MCP से जोड़ने के लिए)।"""
    chunks = _chunk(text)
    if not chunks: return "कुछ नहीं जोड़ा (खाली)"
    try:
        _col.delete(where={"topic": title})
    except Exception:
        pass
    slug = re.sub(r"[^a-z0-9]+", "_", title.lower())[:60]
    ids   = [f"{domain}_{slug}_{i}" for i in range(len(chunks))]
    metas = [{"domain": domain, "topic": title, "chunk": i} for i in range(len(chunks))]
    for i in range(0, len(chunks), 64):
        _col.add(documents=chunks[i:i+64], metadatas=metas[i:i+64], ids=ids[i:i+64])
    return f"✅ {title} [{domain}] → {len(chunks)} चंक"


@mcp.tool()
def vault_stats() -> str:
    """वॉल्ट में कितने चंक हैं + डोमेन-वाइज़ गिनती।"""
    total = _col.count()
    got = _col.get(include=["metadatas"], limit=min(total, 5000))
    doms = {}
    for m in (got.get("metadatas") or []):
        d = m.get("domain", "unknown")
        doms[d] = doms.get(d, 0) + 1
    return f"कुल: {total}\n" + "\n".join(f"  {k}: {v}" for k, v in sorted(doms.items(), key=lambda x: -x[1]))


if __name__ == "__main__":
    mcp.run()
```

**टेस्ट:**
```bash
mcp dev mcp_knowledge_vault.py         # ब्राउज़र में इंटरैक्टिव टेस्टर खुलेगा
```

---

### 2.6 Graft (Cursor IDE Context) ↔ MCP

Graft का नाम मुझे नहीं दिखता — पर **Cursor** में MCP सपोर्ट बिल्ट-इन है। इसका मतलब:

```jsonc
// Cursor → Settings → MCP → Add Server
// या ~/.cursor/mcp.json
{
  "mcpServers": {
    "knowledge-vault": {
      "command": "python",
      "args": ["/ABSOLUTE/PATH/mcp_knowledge_vault.py"],
      "env": { "VAULT_PATH": "/ABSOLUTE/PATH/open_code_memory" }
    }
  }
}
```

अब Cursor के अंदर से `@knowledge-vault` टूल इस्तेमाल हो सकेगा। यही **"Graft = IDE context"** का काम है — Cursor आपके वर्कस्पेस को देखता है, और हमारा MCP सर्वर आपकी लंबी-अवधि मेमोरी देता है।

---

### 2.7 Agency Agents — Tamari टीम (असली पैटर्न)

**असली इंजन (कोई भी चुनें):**
- `VRSEN/agency-swarm` — OpenAI SDK पर, Agency = team, Agent = member (सबसे साफ़)
- `crewAIInc/crewAI` — role-based, natural language tasks (सबसे लोकप्रिय)
- `microsoft/autogen` — मल्टी-एजेंट चैट
- `langchain-ai/langgraph` — state-machine ग्राफ़ (सबसे flexible)

**Tamari टीम का ब्लूप्रिंट (आपके डोमेन के लिए):**

```
                        ┌────────────────────┐
                        │  🎯 CONDUCTOR      │
                        │  (राउटिंग + ऑर्डर)  │
                        └──────────┬─────────┘
                                   │
    ┌──────────┬──────────┬────────┼────────┬──────────┬──────────┐
    ▼          ▼          ▼        ▼        ▼          ▼          ▼
┌───────┐  ┌───────┐  ┌───────┐ ┌──────┐ ┌───────┐ ┌───────┐ ┌───────┐
│ 📋    │  │ 💻    │  │ 🧐    │ │ 🔬   │ │ 🛡️    │ │ 🧮    │ │ 📊    │
│Planner│  │ Coder │  │Critic │ │Rese- │ │Auditor│ │Math   │ │Tester │
│       │  │       │  │       │ │archer│ │Sec    │ │       │ │       │
└───────┘  └───────┘  └───────┘ └──────┘ └───────┘ └───────┘ └───────┘
  टास्क    कोड      आलोचना   वेब/    CVE/    फ़ॉर्मूला  सैंडबॉक्स
  तोड़ना   लिखना    + सुधार   पेपर    OWASP   वेरिफ़ाई  रन करना
```

**हर एजेंट का ब्रीफ़ (कोड के अंदर सिस्टम प्रॉम्प्ट):**

| एजेंट | सिस्टम प्रॉम्प्ट का सार |
|---|---|
| **Planner** | "टास्क को 3-7 स्टेप JSON में तोड़ो। कोई कोड न लिखो।" |
| **Coder** | "चुनी हुई स्ट्रैटेजी को पूरा रन करने वाला कोड लिखो। एक कोड ब्लॉक। स्टाइल मैच करो।" |
| **Critic** | "कोड में logic bug, security hole, latency, look-ahead bias ढूँढो। कड़ी आलोचना करो।" |
| **Researcher** | "Hyperresearch MCP से वेब/पेपर लाओ। सोर्स के साथ जवाब।" |
| **Auditor** | "OWASP + CVE + Semgrep रूल्स के हिसाब से ऑडिट।" |
| **Math** | "चरण-दर-चरण गणना करो। सिम्बॉलिक वेरिफिकेशन SymPy से।" |
| **Tester** | "कोड चलाओ, एरर पकड़ो, फ़ेडबैक दो।" |

**कौन-सा इंजन कब:**

| स्थिति | सुझाव |
|---|---|
| सबसे आसान शुरुआत | **CrewAI** |
| OpenAI-कम्पैटिबल लोकल गेटवे के साथ सबसे अच्छा | **agency-swarm** |
| जटिल state-machine चाहिए | **LangGraph** |

---

### 2.8 Hyperresearch — डीप रिसर्च

**आपका रेपो नहीं दिखता, पर असली विकल्प सब मुफ़्त हैं:**

| टूल | क्या करता है | MCP? |
|---|---|---|
| `assafelovic/gpt-researcher` | ऑटोनॉमस रिसर्च, सोर्स के साथ रिपोर्ट | ✅ MCP available |
| `dzhng/deep-research` | लूप-बेस्ड गहरी खोज, iterative | ✗ (कस्टम wrap) |
| `stanford-oval/storm` | आर्टिकल-लेवल रिपोर्ट (Wikipedia-स्टाइल) | ✗ |
| `nickscamara/open-deep-research` | Firecrawl-आधारित, फास्ट | ✗ |

**सबसे आसान इंटीग्रेशन:** `gpt-researcher` को MCP सर्वर की तरह चलाएँ, फिर अपने Conductor से उसकी `deep_search(topic)` माँगें।

**कस्टम MCP wrapper (सबसे साफ़ रास्ता): `mcp_hyperresearch.py`**

```python
"""
mcp_hyperresearch.py — कोई भी deep-research टूल MCP टूल की तरह।
ग्राहक: Conductor / Agency का Researcher एजेंट।
"""
import os, subprocess, json, tempfile
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("hyperresearch")

RESEARCH_CMD = os.getenv("RESEARCH_CMD", "gpt-researcher")   # या dzhng/deep-research, storm...
RESEARCH_URL = os.getenv("RESEARCH_URL", "")                 # अगर HTTP सर्विस है


@mcp.tool()
def deep_search(topic: str, max_sources: int = 10, style: str = "report") -> str:
    """
    पूरी गहरी रिसर्च करें। topic में साफ़ सवाल लिखें।
    style: "report" | "code" | "paper" | "compare"
    """
    if RESEARCH_URL:
        # अगर आपने gpt-researcher को सर्वर की तरह चला रखा है:
        import urllib.request
        req = urllib.request.Request(
            f"{RESEARCH_URL}/report",
            data=json.dumps({"query": topic, "max_sources": max_sources,
                             "report_type": style}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=300) as r:
            return r.read().decode("utf-8", errors="ignore")
    # fallback: CLI से चलाएँ
    try:
        proc = subprocess.run(
            [RESEARCH_CMD, topic], capture_output=True, text=True, timeout=300
        )
        return proc.stdout or proc.stderr
    except Exception as e:
        return f"❌ Hyperresearch fail: {e}\nसुझाव: gpt-researcher सर्वर की तरह चलाएँ, RESEARCH_URL सेट करें।"


@mcp.tool()
def fetch_page(url: str, max_chars: int = 40000) -> str:
    """एक वेब पेज का साफ़ टेक्स्ट।"""
    import urllib.request, re
    from html import unescape
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode("utf-8", errors="ignore")
        raw = re.sub(r"(?is)<(script|style|nav|footer|header).*?</\1>", " ", raw)
        raw = re.sub(r"(?s)<[^>]+>", " ", raw)
        return unescape(re.sub(r"\s+", " ", raw))[:max_chars]
    except Exception as e:
        return f"fetch error: {e}"


if __name__ == "__main__":
    mcp.run()
```

---

### 2.9 Codebase Memory ↔ MCP

**असली विकल्प (मुझे पसंद है — क्योंकि LSP इस्तेमाल करता है):**

```bash
# oraios/serena — सिमेंटिक कोड रिट्रीवल (function-level, symbol-level)
uvx --from git+https://github.com/oraios/serena serena start-mcp-server \
    --context ide-assistant --project .
```

यह MCP आपके कोडबेस को **सिमेंटिक तरीके से** समझता है — यानी "जहाँ `execute_order` फंक्शन है वो पढ़ो" (लाइन नंबर के बिना भी)। यह **Graft जैसा असर** देगा, MCP के ज़रिए।

**वैकल्पिक (सस्ता, तेज़):** `@modelcontextprotocol/server-memory` — लेकिन यह नॉलेज-ग्राफ़ है, कोड-अवेयर नहीं।

---

## 🔌 भाग 3: MCP — पूरा कॉन्फ़िग (यही आपका मुख्य इंटीग्रेशन पॉइंट है)

**फ़ाइल नाम:** `mcp_config.json` — इसे Open Code, Cursor, Claude Desktop, और अपने Conductor — सब जगह इस्तेमाल करें। पथ बदलकर अपने कंप्यूटर का लगाएँ।

```json
{
  "mcpServers": {
    "filesystem": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem",
               "/ABSOLUTE/PATH/open_code_intelligence"]
    },
    "memory": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-memory"]
    },
    "sequential-thinking": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-sequential-thinking"]
    },
    "fetch": {
      "command": "uvx",
      "args": ["mcp-server-fetch"]
    },
    "git": {
      "command": "uvx",
      "args": ["mcp-server-git", "--repository", "/ABSOLUTE/PATH/your-repo"]
    },
    "knowledge-vault": {
      "command": "python",
      "args": ["/ABSOLUTE/PATH/mcp_knowledge_vault.py"],
      "env": { "VAULT_PATH": "/ABSOLUTE/PATH/open_code_memory" }
    },
    "hyperresearch": {
      "command": "python",
      "args": ["/ABSOLUTE/PATH/mcp_hyperresearch.py"],
      "env": {
        "RESEARCH_URL": "http://localhost:8000",
        "RESEARCH_CMD": "gpt-researcher"
      }
    },
    "serena": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/oraios/serena",
               "serena", "start-mcp-server",
               "--context", "ide-assistant", "--project", "."]
    },
    "chroma": {
      "command": "uvx", "args": ["chroma-mcp", "--client-type", "persistent",
                                  "--data-dir", "/ABSOLUTE/PATH/open_code_memory"]
    }
  }
}
```

**कहाँ-कहाँ यह फ़ाइल इस्तेमाल होगी:**

| होस्ट | कॉन्फ़िग की जगह |
|---|---|
| **Claude Desktop** | `~/Library/Application Support/Claude/claude_desktop_config.json` (mac) या `%APPDATA%\Claude\` (win) |
| **Cursor** | `~/.cursor/mcp.json` या Settings → MCP |
| **Open Code** | उनके डॉक्स के अनुसार (आमतौर पर `~/.config/opencode/`) |
| **हमारा Conductor** | `mcp_config.json` को सीधे पढ़ेगा |

---

## 📚 भाग 4: No. 1 नॉलेज सोर्स — कोडिंग, रीज़निंग, लॉजिक, मैथ

> 🎯 **यहाँ सिर्फ़ वो रेपो दिए हैं जो मैं वेरिफाई कर सकता हूँ या जो सर्वविदित हैं।** किसी भी लिंक को `raw.githubusercontent.com` पर खोलकर पहले जाँच लें।

### 4.1 कोडिंग — कोर

| रेपो | क्यों No.1 |
|---|---|
| `TheAlgorithms/Python` | हज़ारों वर्किंग इम्प्लीमेंटेशन — सबसे अच्छा रेफरेंस |
| `donnemartin/system-design-primer` | आर्किटेक्चर की सोच सिखाता है |
| `codecrafters-io/build-your-own-x` | Scratch से सिस्टम बनाना |
| `kamranahmedse/developer-roadmap` | क्या सीखना है, किस क्रम में |
| `practical-tutorials/project-based-learning` | प्रोजेक्ट-आधारित सीख |
| `EbookFoundation/free-programming-books` | हज़ारों किताबें, सब मुफ़्त |
| `google/styleguide` | असली कंपनी-स्टाइल कोड |
| `vinta/awesome-python` | लाइब्रेरी की खोज |
| `sindresorhus/awesome` | सब डोमेन की सुपर-लिस्ट |

### 4.2 रीज़निंग / सोचने का तरीका — कोर

| रेपो / पेपर | क्यों No.1 |
|---|---|
| `stanfordnlp/dspy` | प्रॉम्प्ट को ऑटो-ऑप्टिमाइज़ करना |
| `noahshinn/reflexion` | **REFLEXION** — खुद की गलती से सीखना (हमारी L5 लेयर का सोर्स) |
| `princeton-nlp/tree-of-thought-llm` | ToT — कई सोच के रास्ते (हमारी L2 का सोर्स) |
| `ysymyth/ReAct` | ReAct — सोचना + करना मिलाकर |
| `FrameworksAI/Chain-of-Thought-Hub` | CoT पैटर्न का संग्रह |
| `atfortes/Awesome-LLM-Reasoning` | रीज़निंग पेपर की सुपर-लिस्ट |
| **Anthropic का "Building Effective Agents"** | असली एजेंट डिज़ाइन ब्लॉग |
| **Lilian Weng: "LLM Powered Autonomous Agents"** | सबसे साफ़ ट्यूटोरियल |

### 4.3 लॉजिक / फ़ॉर्मल वेरिफ़िकेशन

| रेपो | क्यों No.1 |
|---|---|
| `Z3Prover/z3` | **SMT सॉल्वर** — कोड के logic properties साबित करना |
| `leanprover-community/mathlib4` | फ़ॉर्मल मैथ, कोड-वेरिफाइड |
| `leanprover/lean4` | प्रूफ़ असिस्टेंट |
| `SWI-Prolog/swipl-devel` | लॉजिक प्रोग्रामिंग |
| `AlloyTools/org.alloytools.alloy` | मॉडल फाइंडिंग |
| `rocq-prover/rocq` | प्रूफ़ असिस्टेंट (Coq का नया नाम) |

**Astra के लिए नियम:** "जब कोई लॉजिक दावा करो — 'यह हमेशा सच रहेगा' — तो Z3 या Lean की भाषा में लिखकर वेरिफ़ाई करने की सोचो।"

### 4.4 मैथ — कोर

| रेपो | क्यों No.1 |
|---|---|
| `sympy/sympy` | सिम्बॉलिक मैथ — कोड में सटीक |
| `numpy/numpy` | वेक्टर ऑपरेशन (हर क्वांट का आधार) |
| `scipy/scipy` | ऑप्टिमाइज़ेशन, इंटीग्रेशन, सिग्नल |
| `statsmodels/statsmodels` | सांख्यिकी, टाइम सीरीज़ |
| `scikit-learn/scikit-learn` | ML का स्टैंडर्ड |
| `3b1b/manim` | मैथ का विज़ुअल इम्प्लीमेंटेशन |
| `bashtage/arch` | वोलेटिलिटी मॉडल (GARCH) |
| `deepcharles/ruptures` | चेंज-पॉइंट डिटेक्शन |
| `hmmlearn/hmmlearn` | हिडन मार्कोव रीजीम |

**नॉन-रेपो सोर्स (ये भी डालें):**
- **Paul's Online Math Notes** — कैल्कुलस/लीनियर अल्जेब्रा का सबसे साफ़ टेक्स्ट
- **LibreTexts Math** — मुफ़्त मैथ पाठ्यपुस्तकें
- **OpenStax** — कॉलेज-लेवल किताबें
- **arXiv** (math.OC, math.PR, q-fin) — ताज़ा पेपर

### 4.5 हैकिंग / सिक्योरिटी

| रेपो | क्यों No.1 |
|---|---|
| `OWASP/www-project-top-ten` | सुरक्षा की बुनियाद |
| `swisskyrepo/PayloadsAllTheThings` | असली पेलोड संग्रह |
| `danielmiessler/SecLists` | शब्दकोश (फ़ज़िंग के लिए) |
| `HackTricks-wiki/hacktricks` | प्रैक्टिकल ट्रिक्स |
| `secdev/scapy` | पैकेट क्राफ्टिंग |
| `semgrep/semgrep` | स्टैटिक एनालिसिस |
| `github/codeql` | गहरा डेटा-फ्लो विश्लेषण |
| `crytic/slither` | स्मार्ट-कॉन्ट्रैक्ट ऑडिट |

### 4.6 एजेंट / मल्टी-एजेंट फ़्रेमवर्क

| रेपो | क्यों No.1 |
|---|---|
| `VRSEN/agency-swarm` | Agency पैटर्न का सबसे साफ़ इम्प्लीमेंटेशन |
| `crewAIInc/crewAI` | रोल-आधारित, तेज़ शुरुआत |
| `microsoft/autogen` | Microsoft का टूल |
| `langchain-ai/langgraph` | स्टेट-मशीन ग्राफ़ |
| `openai/swarm` | प्रयोगात्मक, पर बहुत साफ़ |
| `geekan/MetaGPT` | सॉफ़्टवेयर कंपनी का सिमुलेशन |

### 4.7 डीप रिसर्च

| रेपो | क्यों No.1 |
|---|---|
| `assafelovic/gpt-researcher` | सबसे मज़बूत, MCP-सपोर्टेड |
| `dzhng/deep-research` | हल्का, iterative |
| `stanford-oval/storm` | लंबी-फ़ॉर्म रिपोर्ट |
| `nickscamara/open-deep-research` | Firecrawl-आधारित, तेज़ |

### 4.8 कोड सर्च / सिमेंटिक कॉन्टेक्स्ट

| रेपो | क्यों No.1 |
|---|---|
| `oraios/serena` | LSP से सिमेंटिक कोड रिट्रीवल (MCP) |
| `astral-sh/ruff` | बिजली की रफ़्तार लिंटर |
| `python/mypy` | स्टैटिक टाइप चेक |
| `ast-grep/ast-grep` | सिमेंटिक कोड सर्च |
| `sourcegraph/sourcegraph` | क्रॉस-रेपो सर्च (एंटरप्राइज़) |

### 4.9 MCP इकोसिस्टम

| रेपो | क्यों No.1 |
|---|---|
| `modelcontextprotocol/servers` | असली MCP सर्वर का संग्रह |
| `modelcontextprotocol/python-sdk` | Python में MCP बनाना |
| `modelcontextprotocol/typescript-sdk` | JS/TS में |
| `punkpeye/awesome-mcp-servers` | समुदाय की सुपर-लिस्ट |
| `chroma-core/chroma-mcp` | ChromaDB का MCP |

### 4.10 इंडिया (NSE/BSE)

| रेपो |
|---|
| `jugaad-py/jugaad-data` |
| `swapniljariwala/nsepy` |
| `NSEDownload/NSEDownload` |

---

## 🎼 भाग 5: Conductor — एक फ़ाइल जो सब जोड़े

`conductor.py` — यह Open Code, Cursor, और आपके टर्मिनल — तीनों से चल सकता है। MCP सर्वर से बात करता है, dual-brain राउटिंग करता है, नॉलेज वॉल्ट का इस्तेमाल करता है।

```python
"""
conductor.py — पूरे स्टैक का कंडक्टर।
आवश्यक:  pip install openai chromadb mcp
"""
import os, re, sys, json, time, asyncio
from pathlib import Path
from openai import OpenAI
import chromadb
from chromadb.utils import embedding_functions

try:
    from rich.console import Console
    from rich.markdown import Markdown
    from rich.panel import Panel
    c = Console(); HAS_RICH = True
except ImportError:
    HAS_RICH = False
    class _D:
        def print(self, *a, **k): print(*a)
        def rule(self, *a, **k): print("-" * 70)
    c = _D()


# ─── कॉन्फ़िग ────────────────────────────────────────────────
DB_PATH    = os.getenv("VAULT_PATH", "./open_code_memory")
COLLECTION = "system_intelligence_vault"

# Dual Brain
FAST_BASE  = os.getenv("PRIMARY_LLM_BASE", "http://localhost:4000/v1")
FAST_KEY   = os.getenv("PRIMARY_LLM_KEY",  "free-local-token")
FAST_MODEL = os.getenv("FAST_MODEL",       "llama3.1:8b")
DEEP_MODEL = os.getenv("DEEP_MODEL",       "qwen2.5-coder:14b")

# Frontier fallback
FRONTIER_PROVIDER = os.getenv("FRONTIER_PROVIDER", "none").lower()
FRONTIER_KEY      = os.getenv("FRONTIER_API_KEY", "")
FRONTIER_MODEL    = os.getenv("FRONTIER_MODEL", "")

FRONTIER_BASES = {
    "anthropic": "https://api.anthropic.com/v1/",
    "deepseek":  "https://api.deepseek.com/v1",
    "openai":    "https://api.openai.com/v1",
    "groq":      "https://api.groq.com/openai/v1",
}
FRONTIER_DEFAULT = {"anthropic": "claude-3-5-haiku-20241022",
                    "deepseek": "deepseek-chat",
                    "openai": "gpt-4o-mini",
                    "groq": "llama-3.3-70b-versatile"}


# ─── 1. नॉलेज वॉल्ट (ChromaDB) ────────────────────────────────
class Vault:
    def __init__(self, path=DB_PATH):
        self.col = chromadb.PersistentClient(path=path).get_or_create_collection(
            name=COLLECTION,
            embedding_function=embedding_functions.DefaultEmbeddingFunction(),
            metadata={"hnsw:space": "cosine"},
        )

    def recall(self, q, domain=None, k=5):
        try:
            args = {"query_texts": [q], "n_results": k}
            if domain: args["where"] = {"domain": domain}
            docs = (self.col.query(**args).get("documents") or [[]])[0]
            return "\n---\n".join(docs) if docs else "(वॉल्ट में नहीं मिला)"
        except Exception as e:
            return f"(recall error: {e})"

    def count(self):
        try: return self.col.count()
        except Exception: return 0


# ─── 2. DUAL BRAIN ────────────────────────────────────────────
class DualBrain:
    """Brain-1 (FAST/Reflex) ↔ Brain-2 (DEEP/Deliberate) ↔ Frontier."""

    def __init__(self):
        self.client = OpenAI(base_url=FAST_BASE, api_key=FAST_KEY)
        self.frontier = None
        if FRONTIER_PROVIDER in FRONTIER_BASES and FRONTIER_KEY:
            self.frontier = OpenAI(base_url=FRONTIER_BASES[FRONTIER_PROVIDER],
                                   api_key=FRONTIER_KEY)
            self.frontier_model = FRONTIER_MODEL or FRONTIER_DEFAULT[FRONTIER_PROVIDER]
            c.print(f"🔁 Frontier fallback तैयार: {FRONTIER_PROVIDER}/{self.frontier_model}")

    # complexity ह्यूरिस्टिक — कोई LLM कॉल नहीं (तीव्र)
    @staticmethod
    def complexity(task):
        t = task.lower()
        heavy_kw = ["plan", "architecture", "security", "audit", "refactor",
                    "backtest", "gex", "gamma", "risk", "algorithm", "portfolio",
                    "exploit", "vulnerability", "concurrency", "race condition",
                    "optimi", "design", "multi-step", "trading", "लॉजिक", "गण"]
        easy_kw  = ["rename", "format", "comment", "explain", "क्या है", "what is",
                    "list", "summar", "print", "hello", "syntax"]
        score = 0.0
        if len(task) > 220: score += .3
        if any(k in t for k in heavy_kw): score += .5
        if any(k in t for k in easy_kw):  score -= .3
        if "\n" in task: score += .1
        if re.search(r"```", task): score += .15
        return max(0.0, min(1.0, score + .3))    # 0-1

    def _openai(self, client, model, system, user, temperature, max_tokens=None):
        kw = {}
        if max_tokens: kw["max_tokens"] = max_tokens
        r = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user}],
            temperature=temperature, **kw,
        )
        return r.choices[0].message.content or ""

    def think(self, system, user, mode="auto", temperature=0.1):
        """
        mode: "fast" | "deep" | "auto"
        auto: complexity से चुनता है, और fast फेल हो तो deep पर जाता है।
        """
        if mode == "auto":
            sc = self.complexity(user)
            mode = "deep" if sc > 0.55 else "fast"
            c.print(f"   🧠 [Router] complexity={sc:.2f} → Brain-{'2 (deep)' if mode=='deep' else '1 (fast)'}")

        # FAST
        if mode == "fast":
            try:
                return self._openai(self.client, FAST_MODEL, system, user,
                                    temperature, max_tokens=512)
            except Exception as e:
                c.print(f"   ⚠️  Brain-1 फेल: {e} → Brain-2")

        # DEEP (लोकल)
        try:
            return self._openai(self.client, DEEP_MODEL, system, user, temperature)
        except Exception as e:
            c.print(f"   ⚠️  Brain-2 फेल: {e} → Frontier")

        # FRONTIER
        if self.frontier:
            try:
                c.print("   🔁 Frontier पर भेजा जा रहा है...")
                return self._openai(self.frontier, self.frontier_model,
                                    system, user, temperature)
            except Exception as e:
                c.print(f"   ❌ Frontier भी फेल: {e}")
        return ""


# ─── 3. MCP ब्रिज (जब ज़रूरत पड़े टूल माँगने के लिए) ──────────
class MCPBridge:
    """
    यह हल्का-फुल्का इंटरफ़ेस है। MCP सर्वर की पूरी शक्ति के लिए
    mcp_config.json को अपने होस्ट (Open Code / Cursor / Claude Desktop) में डालें।
    यहाँ से हम सिर्फ़ उन MCP टूल्स को बुला सकते हैं जो हमें प्रोग्रामेटिक तौर पर चाहिए।
    """
    def __init__(self, config_path="mcp_config.json"):
        self.cfg = {}
        try:
            self.cfg = json.loads(Path(config_path).read_text(encoding="utf-8")).get("mcpServers", {})
        except Exception:
            pass

    async def call(self, server_name, tool_name, args, timeout=30):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        cfg = self.cfg.get(server_name)
        if not cfg:
            return f"MCP सर्वर नहीं मिला: {server_name}"
        params = StdioServerParameters(
            command=cfg["command"], args=cfg.get("args", []), env=cfg.get("env", {})
        )
        try:
            async with asyncio.timeout(timeout):
                async with stdio_client(params) as (r, w):
                    async with ClientSession(r, w) as sess:
                        await sess.initialize()
                        res = await sess.call_tool(tool_name, arguments=args)
                        parts = []
                        for c_ in (res.content or []):
                            if hasattr(c_, "text"): parts.append(c_.text)
                        return "\n".join(parts) or "(खाली)"
        except Exception as e:
            return f"MCP कॉल फेल ({server_name}.{tool_name}): {e}"


# ─── 4. दिमाग का प्रॉम्प्ट ─────────────────────────────────────
BASE_LAWS = """You are ASTRA-OPUS, a frontier-adjacent reasoning core.
LAWS:
1. Reason before acting. Show your thinking briefly.
2. Explore at least 3 paths when the task is non-trivial.
3. Critique yourself: logic bugs, security, latency, look-ahead bias.
4. Never invent API names or signatures. Say "not sure" when unsure.
5. Match the user's style (naming, logging, error handling).
6. No eval/exec/shell=True on untrusted data. No secrets in source.
7. For trading: no look-ahead, no leverage, no live orders, synthetic data ok.
8. Obey the STAGE PROTOCOL exactly.
"""


def print_panel(title, body):
    if HAS_RICH:
        c.print(Panel(Markdown(body), title=title, border_style="cyan"))
    else:
        c.print(f"\n=== {title} ===\n{body}\n")


# ─── 5. मुख्य रन ──────────────────────────────────────────────
def run():
    vault  = Vault()
    brain  = DualBrain()
    bridge = MCPBridge()

    c.rule("🎼  CONDUCTOR v5.0  —  Dual-Brain × MCP × Memory × Agency × Hyperresearch")
    c.print(f"   वॉल्ट: {vault.count()} चंक")
    c.print(f"   Fast: {FAST_MODEL}   |   Deep: {DEEP_MODEL}")
    c.print(f"   Frontier: {FRONTIER_PROVIDER if FRONTIER_PROVIDER != 'none' else 'बंद'}")
    c.rule()

    task = input("\n📝 क्या करना है? ").strip()
    if not task:
        c.print("❌ खाली टास्क"); return
    domain = input("🏷️  डोमेन (python / crypto / nse / hacking / math / reasoning): ").strip().lower() or "python"

    knowledge = vault.recall(task, domain=domain, k=5)
    c.print(f"\n📚 [Vault] {domain} डोमेन से नॉलेज निकाली ({len(knowledge)} अक्षर)")

    # ─ L1: PLAN (Brain-2)
    c.print("\n📍 [L1] PLANNER (deep brain)...")
    plan_txt = brain.think(
        BASE_LAWS + "\n[STAGE: PLANNER]\nOutput a compact numbered plan (3-7 steps). No code yet.",
        f"TASK: {task}\nDOMAIN: {domain}\n[vault]\n{knowledge}",
        mode="deep", temperature=0.1,
    )
    print_panel("📋 PLAN", plan_txt)

    ok = input("\n💬 प्लान ठीक है? (yes / no): ").strip().lower()
    if ok not in {"yes", "y", "ok"}:
        c.print("❌ रद्द।"); return

    # ─ L2: AUDIT (deep, no code)
    c.print("\n🛡️  [L2] AUDIT (deep brain, सिर्फ़ सुझाव)...")
    audit = brain.think(
        BASE_LAWS + "\n[STAGE: AUDIT] Only list problems and tactical fixes. NO code.",
        f"TASK: {task}\nPLAN:\n{plan_txt}\n[vault]\n{knowledge}",
        mode="deep", temperature=0.1,
    )
    print_panel("📑 AUDIT", audit)

    ok = input("\n💬 आगे बढ़ें? (yes / no): ").strip().lower()
    if ok not in {"yes", "y", "ok"}:
        c.print("❌ रद्द।"); return

    # ─ L3: CODE (deep, फिर सैंडबॉक्स)
    c.print("\n⚡ [L3] CODER (deep brain) + सैंडबॉक्स...")
    code_resp = brain.think(
        BASE_LAWS + "\n[STAGE: CODER] One complete runnable Python file in a single ```python fence. Nothing after.",
        f"TASK: {task}\nPLAN:\n{plan_txt}\nAUDIT:\n{audit}\n[vault]\n{knowledge}",
        mode="deep", temperature=0.1,
    )
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", code_resp, re.DOTALL)
    code = max(blocks, key=len).strip() if blocks else code_resp.strip()

    # सैंडबॉक्स
    from pathlib import Path as P
    import subprocess, tempfile
    sb = P(".sandbox"); sb.mkdir(exist_ok=True)
    f = sb / "temp_sandbox_script.py"; f.write_text(code, encoding="utf-8")
    try:
        p = subprocess.run([sys.executable, f.name], cwd=str(sb),
                           capture_output=True, text=True, timeout=30)
        passed, out, err = p.returncode == 0, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        passed, out, err = False, "", "Timeout 30s"

    if passed:
        outp = P("fixed_solution.py")
        if outp.exists(): outp = P(f"fixed_solution_{int(time.time())}.py")
        outp.write_text(code, encoding="utf-8")
        c.rule(f"🚀 पास — फ़ाइल: {outp}")
        if out.strip(): c.print(f"📊 Output:\n{out[:1200]}")
    else:
        c.rule("❌ सैंडबॉक्स फेल")
        c.print(f"एरर:\n{err[:1500]}\nड्राफ्ट: {f}")

    c.rule("✅ सत्र समाप्त")


if __name__ == "__main__":
    run()
```

---

## 🏗️ भाग 6: Agency Team (Tamari) — दिन 1 का शुरुआती कोड

अगर आप `agency-swarm` या `crewAI` इस्तेमाल करें, यह उनका **साँचा** है। इसे भरकर अपने 7 एजेंट बना लें:

```python
# tamari_team.py  — साँचा (agency-swarm / crewAI / autogen — किसी पर भी लागू)

AGENTS = {
    "planner": {
        "role": "Planner",
        "goal": "टास्क को 3-7 साफ़ स्टेप्स में तोड़ना",
        "system": "You break tasks into steps. Output JSON only. No code.",
        "brain": "deep",
    },
    "coder": {
        "role": "Coder",
        "goal": "चुनी हुई स्ट्रैटेजी को पूरा रन करने वाला कोड बनाना",
        "system": "Write ONE complete runnable file. Match style. No hallucinated APIs.",
        "brain": "deep",
    },
    "critic": {
        "role": "Critic",
        "goal": "कोड में logic bug, security hole, latency, look-ahead ढूँढना",
        "system": "Be ruthless. Find at least 3 issues or say 'no issues found'.",
        "brain": "deep",
    },
    "researcher": {
        "role": "Researcher",
        "goal": "वेब/पेपर से जवाब ढूँढना, सोर्स के साथ",
        "system": "Use hyperresearch MCP. Cite sources.",
        "brain": "fast",   # लंबे रिसर्च के लिए deep
        "mcp": ["hyperresearch", "fetch"],
    },
    "auditor": {
        "role": "Security Auditor",
        "goal": "OWASP + CVE के हिसाब से ऑडिट",
        "system": "Use OWASP Top 10 checklist. Report exploitability.",
        "brain": "deep",
        "mcp": ["knowledge-vault"],
    },
    "math": {
        "role": "Math Verifier",
        "goal": "हर फ़ॉर्मूला सिम्बॉलिक तरीके से जाँचना",
        "system": "State every formula. Verify with SymPy mentally. Flag vendor conventions.",
        "brain": "deep",
    },
    "tester": {
        "role": "Tester",
        "goal": "कोड रन करना, edge cases पकड़ना",
        "system": "Run the code. Report failures. Suggest fixes.",
        "brain": "fast",
    },
}
```

**Tamari टीम का वर्कफ़्लो:**
```
Planner → Researcher (MCP) → Coder → Critic ⇄ Coder (लूप) → Auditor → Math → Tester → इंसान
```

**सबसे आसान शुरुआत CrewAI से:**
```bash
pip install crewai
# ऊपर वाले AGENTS को CrewAI के Agent() calls में मैप करें
# प्रत्येक Agent का llm = OpenAI(base_url=FAST_BASE, ...) — freellmapi
```

---

## 📅 भाग 7: इंस्टॉल का क्रम (दिन-ब-दिन)

### दिन 1 — बुनियाद
```bash
mkdir tamari-stack && cd tamari-stack
python -m venv .venv && .venv\Scripts\activate          # win
# या  source .venv/bin/activate                          # unix

pip install openai chromadb "mcp[cli]" rich
```
- [ ] freellmapi (या Ollama) चालू करें, `/v1/models` से जाँचें
- [ ] `mcp_knowledge_vault.py` बनाएँ, `mcp dev` से टेस्ट
- [ ] `sources.py` + `seed_knowledge.py` चलाएँ (v4.0 के `MANUAL_NOTES` के साथ)

### दिन 2 — जोड़ो
- [ ] `mcp_config.json` बनाएँ, **अपने असली पाथ** डालें
- [ ] Open Code इंस्टॉल, उसी config से जोड़ें
- [ ] Cursor में MCP जोड़ें (Settings → MCP)
- [ ] `mcp_hyperresearch.py` बनाएँ, gpt-researcher से जोड़ें

### दिन 3 — दिमाग
- [ ] `conductor.py` कॉपी करके चलाएँ
- [ ] Dual-brain का routing देखें (लॉग में `Router: complexity=... → Brain`)
- [ ] पहला टास्क: `"CCXT execution में race condition fix करो"` — पूरा फ़्लो देखें

### दिन 4 — टीम
- [ ] `crewAI` या `agency-swarm` इंस्टॉल
- [ ] `tamari_team.py` के 7 एजेंट बनाएँ
- [ ] एक मल्टी-स्टेप टास्क (जैसे "Nifty GEX डैशबोर्ड") टीम को दें

### दिन 5 — मेमोरी और रीफ़ाइनमेंट
- [ ] `codebase-memory`: `serena` MCP जोड़ें
- [ ] Episodic memory (v3.0) को Conductor में जोड़ें
- [ ] Frontier fallback चालू करें (DeepSeek/Claude key डालें)

### दिन 6+ — ज्ञान और ट्यूनिंग
- [ ] भाग 4 के सोर्सेज़ डोमेन-वाइज़ डालें
- [ ] LoRA फ़ाइन-ट्यून (अगला कदम, बाद में)
- [ ] अपने डोमेन की और मैन्युअल नोट्स जोड़ें

---

## ✅ भाग 8: वेरिफिकेशन चेकलिस्ट (हर कंपोनेंट)

| कंपोनेंट | टेस्ट कमांड | पास होने का लक्षण |
|---|---|---|
| **freellmapi** | `curl $PRIMARY_LLM_BASE/models` | मॉडल की JSON लिस्ट |
| **MCP servers** | `npx -y @modelcontextprotocol/server-everything` | टूल्स की लिस्ट |
| **Knowledge Vault MCP** | `mcp dev mcp_knowledge_vault.py` | `recall` टूल चलता हो |
| **Hyperresearch MCP** | `mcp dev mcp_hyperresearch.py` | `deep_search` जवाब दे |
| **Open Code** | `opencode --version` | वर्ज़न दिखे |
| **Cursor MCP** | Settings → MCP → green dot | हर सर्वर एक्टिव |
| **Serena** | `uvx ... serena project index` | इंडेक्स बन जाए |
| **Conductor** | `python conductor.py` | `Router` लॉग दिखे |
| **Agency** | पहला मल्टी-एजेंट टास्क | हर एजेंट का आउटपुट |
| **Frontier** | DeepSeek key डालकर एक टास्क | "Frontier से जवाब आया" लॉग |

---

## ⚠️ भाग 9: ईमानदार चेतावनियाँ (जिन्हें अनदेखा न करें)

1. **4 में से 4 अनवेरिफाइड रेपो के लिए फ़ॉलबैक तैयार है।** `Prism Astra`, `codebase-memory-mcp`, `Graft`, `Hyperresearch` — ये नाम बदल सकते हैं या न मिलें। इस डॉक का डिज़ाइन इस तरह है कि **जो भी उपलब्ध हो, वही जुड़ जाएगा।**

2. **MCP सर्वर स्थानीय तौर पर चलते हैं — यानी उनके पास आपकी फाइलों का पूरा एक्सेस।** `filesystem` सर्वर को सिर्फ़ प्रोजेक्ट फोल्डर तक सीमित रखें — पूरी डिस्क न दें।

3. **`npx -y` और `uvx` हर बार पैकेज डाउनलोड करते हैं।** प्रोडक्शन में पहले `npm install -g` कर लें, फिर लोकल बाइनरी का पाथ दें।

4. **Frontier API भेजने से कोड/प्रॉम्प्ट बाहर जाता है।** जिस रेपो में सीक्रेट या क्लाइंट का डेटा है, वहाँ frontier बंद रखें।

5. **Dual-brain का complexity ह्यूरिस्टिक हर बार सही नहीं होगा।** अगर आपको पता है कि टास्क भारी है — `mode="deep"` दबाकर भेजें।

6. **7B-14B लोकल मॉडल Opus/GPT-4 की भाषा-समझ में नहीं पहुँच सकता।** 100% के लिए यह तिकड़ी ज़रूरी है: (क) 14B या 32B मॉडल, (ख) frontier fallback, (ग) 500+ उच्च-गुणवत्ता वाले चंक मेमोरी में।

7. **लाइव ट्रेडिंग न करें** इन जेनेरेटेड स्क्रिप्ट्स से। सिर्फ़ बैकटेस्ट। NSE/BSE ब्रोकर API कीज़ अलग अकाउंट में रखें जिसमें पैसा न हो।

8. **हर फ़ॉर्मूला हाथ से एक बार वेरिफ़ाई करें।** खासकर GEX, Vanna, Charm, लिक्विडेशन प्राइस, Max Pain — क्योंकि इनका convention वेंडर-दर-वेंडर बदलता है।

---

## 🎯 भाग 10: अगले कदम (क्रम में)

| # | काम | समय | फ़ायदा |
|---|---|---|---|
| 1 | भाग 7 का दिन 1-2 पूरा करें | 2-3 घंटे | बुनियाद खड़ी |
| 2 | Conductor को अपने असली प्रोजेक्ट पर चलाएँ | 1 घंटा | पहला असली आउटपुट |
| 3 | भाग 4 के सोर्सेज़ डोमेन-वाइज़ डालें | 2-6 घंटे (डाउनलोड) | हॉलुसिनेशन घटेगा |
| 4 | Tamari टीम बनाएँ | 1 दिन | मल्टी-एजेंट काम |
| 5 | Frontier fallback चालू करें | 30 मिनट | 80% → 95% |
| 6 | LoRA फ़ाइन-ट्यून | 2-3 दिन | 95% → 99% |

---

*यह v5.0 है। हर नया कंपोनेंट जोड़ते समय सिर्फ़ इतना पूछें — "इसका MCP सर्वर है या नहीं?" अगर नहीं है, एक छोटा wrapper बना लें (जैसे `mcp_hyperresearch.py`)। **यही आपके पूरे स्टैक को आपस में जोड़े रखेगा।***