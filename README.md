# Intelligent SQL Agent

**Intelligent SQL Agent** is a safety-first, human-governed AI system that converts natural-language questions into SQL queries, validates them rigorously, optionally routes them through human approval, executes them securely, and returns clear results — both as structured tables and natural-language explanations.

It is built as a structured workflow using **LangGraph** (orchestration), **FastAPI** (backend API), and **Next.js** (chat UI), designed for real-world environments where **accuracy, safety, and governance matter**.

---

## 🚀 What This Project Solves

Traditional NL-to-SQL systems generate queries but often:

* hallucinate schema
* execute unsafe SQL
* lack validation layers
* provide no human control
* fail in production environments

Intelligent SQL Agent fixes this by introducing:

✔ Multi-stage validation
✔ Schema-aware query generation
✔ Human-in-the-loop approval (Developer mode)
✔ Auto-approval after validation (User mode)
✔ Safe, read-only execution boundaries
✔ Session-scoped turn limits and Excel export

This makes it suitable for **enterprise data access and production analytics tools**.

---

## 🧠 Core Capabilities

### Natural Language → SQL

Translate user questions into database queries using LLM reasoning (Gemini by default, with optional Claude support).

### Schema-Aware Intelligence

Introspects the connected database schema and grounds generation in real tables/columns to avoid hallucination.

### Multi-Layer Safety Validation

* SQL injection detection
* Syntax validation via `sqlparse`
* Schema validation against the introspected database
* Destructive operation blocking (DROP, DELETE, UPDATE, etc.)
* Read-only enforcement at the execution layer
* Query timeout (default 30s) and row limit (default 1000)

### Two Workflow Modes

* **User mode** — auto-approves SQL after validation, instant results
* **Developer mode** — pauses on every query for review/edit/reject before execution

### Intelligent Result Rendering

Responses are typed (`oneliner`, `small_table`, `medium_table`, `large_table`, `empty`, `error`) so the UI can pick the right format — stat card, inline table, modal preview, or Excel export.

---

## 🏗 Architecture Overview

The system is implemented as a **LangGraph workflow pipeline** orchestrated from `backend/workflow.py`:

```
start
  ↓
input_validation
  ↓
database_check
  ↓
schema_retrieval
  ↓
sql_generation
  ↓
sql_validation
  ↓
┌─────────────────────────────┐
│ Developer mode:             │
│   prepare_review            │
│   → interrupt (human review)│
│   → process_decision        │
│ User mode:                  │
│   auto_approve              │
└─────────────────────────────┘
  ↓
query_execution
  ↓
result_processing
  ↓
END
```

Each node updates a shared `AgentState` (`backend/state.py`) so routing is deterministic and execution can be resumed from a LangGraph checkpoint after the human-review interrupt.

---

## 🔒 Safety Design Principles

* No SQL execution without validation
* Read-only queries enforced by default
* SQL-injection pattern detection at the input stage
* Schema-grounded query generation
* Human approval required in Developer mode
* Session turn-limits prevent runaway usage (default 5 questions/session)
* Per-session in-memory state isolation

---

## 🧰 Tech Stack

**Backend**

* **LangGraph** — workflow orchestration & checkpointing
* **LangChain** — prompt and embedding management
* **FastAPI** — REST API surface
* **SQLAlchemy** — database abstraction
* **sqlparse** — SQL syntax validation
* **Gemini** (Google AI) — primary LLM; **Claude** (Anthropic) optional
* **Python 3.10+**

**Frontend**

* **Next.js (App Router)**
* **React + TypeScript**
* **Tailwind CSS v4**
* **Context + reducer** state management

**Supported Databases**

* PostgreSQL
* MySQL
* SQLite
* Microsoft SQL Server

---

## 📂 Project Structure

```
Intelligent SQL Agent/
├── backend/
│   ├── main.py                       # FastAPI app + endpoints
│   ├── workflow.py                   # LangGraph state machine
│   ├── state.py                      # AgentState TypedDict
│   ├── session_manager.py            # Session lifecycle
│   ├── session_store.py              # In-memory session store
│   ├── start_node.py
│   ├── input_validation_node.py
│   ├── database_check_node.py
│   ├── schema_retrieval_node.py
│   ├── sql_generation_node.py
│   ├── sql_validation_node.py
│   ├── human_review_node.py
│   ├── query_execution_node.py
│   └── result_processing_node.py
│
├── frontend/
│   ├── app/                          # Next.js App Router entry
│   │   ├── layout.tsx
│   │   ├── page.tsx
│   │   └── globals.css
│   ├── components/
│   │   ├── ModeSelectScreen.tsx      # User vs Developer
│   │   ├── DbConnectScreen.tsx       # DB connection entry
│   │   ├── ChatLayout.tsx            # Main chat UI
│   │   ├── Sidebar.tsx               # Session info + history
│   │   ├── MessageBubble.tsx         # Per-turn rendering
│   │   ├── ReviewPanel.tsx           # Developer-mode SQL approval
│   │   └── TableModal.tsx            # Result preview
│   └── lib/
│       ├── api.ts                    # API client
│       └── store.tsx                 # App state (reducer)
│
├── data/                             # Sample SQLite databases
├── databasetesting.py                # Connectivity smoke test
├── test_schema_retrieval_only.py
├── test_sql_generation.py
├── requirements.txt
├── CLAUDE.md
└── README.md
```

---

## ⚙️ Setup & Installation

### 1. Clone the repository

```bash
git clone https://github.com/your-username/intelligent-sql-agent.git
cd "Intelligent SQL Agent"
```

### 2. Configure environment variables

Create a `.env` file in the project root:

```env
GOOGLE_API_KEY=your_gemini_api_key          # required
ANTHROPIC_API_KEY=your_anthropic_api_key    # optional
API_PORT=8000                                # backend port
FRONTEND_URL=http://localhost:3000           # CORS origin
```

### 3. Backend setup (Python)

```bash
# Create and activate a virtual environment (recommended)
python -m venv .venv

# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
# macOS / Linux
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# (Optional) verify your DB connectivity
python databasetesting.py

# Start the API server
cd backend
uvicorn main:app --reload --port 8000
```

The backend will be available at `http://localhost:8000`.

### 4. Frontend setup (Next.js)

In a new terminal:

```bash
cd frontend
npm install
npm run dev
```

The frontend will be available at `http://localhost:3000`.

### 5. Use the app

1. Open `http://localhost:3000` in your browser.
2. Pick **User** or **Developer** mode.
3. Paste a SQLAlchemy connection string (e.g. `sqlite:///./data/movie.sqlite`).
4. Ask questions in natural language. In Developer mode, approve/edit/reject the generated SQL before execution.

### 6. Running tests

```bash
pytest test_sql_generation.py -v
pytest test_schema_retrieval_only.py -v
```

### 7. Production build (frontend)

```bash
cd frontend
npm run build
npm start
```

---

## 🌐 API Reference

| Method | Path | Purpose |
|--------|------|---------|
| POST   | `/session/start`                                | Create session, connect to DB |
| POST   | `/session/{id}/query`                           | Submit NL query; returns result or review-pending |
| POST   | `/session/{id}/review`                          | Submit human review decision (approve / reject / edit) |
| GET    | `/session/{id}/status`                          | Inspect current session/workflow state |
| POST   | `/session/{id}/change-database`                 | Switch DB mid-session |
| DELETE | `/session/{id}`                                 | End and clean up session |
| GET    | `/session/{id}/export/{execution_id}`           | Download results as Excel |

---

## 🎯 Intended Use Cases

* AI-powered analytics assistants
* Internal data copilots
* Business-intelligence interfaces
* Secure NL-to-SQL systems
* Governed data-access tools
* Enterprise data platforms

---

## 🧪 Example Query

**Input**

```
Show me the top 5 products by total sales last quarter
```

**Agent Output**

* Validated, schema-grounded SQL
* (Developer mode) human-approval step before execution
* Tabular execution result + Excel export option for large result sets
* Natural-language explanation of insights

---

## 🛣 Roadmap

* Persistent session storage (Redis / Postgres)
* Role-based approval policies
* Query performance optimization hints
* Multi-database federation
* Query caching layer
* Visualization generation
* Audit-logging dashboard

---

## 👤 Author

Built by **Malya Patel**

If this project helps you, consider starring the repository.
