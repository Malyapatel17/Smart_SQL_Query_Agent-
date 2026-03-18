# Smart SQL Query Agent

**Smart SQL Query Agent** is a safety-first, human-governed AI system that converts natural language questions into SQL queries, validates them rigorously, optionally routes them through human approval, executes them securely, and returns clear natural-language results.

It is built as a structured workflow using **LangGraph**, designed for real-world environments where **accuracy, safety, and governance matter**.

---

## 🚀 What This Project Solves

Traditional NL-to-SQL systems generate queries but often:

* hallucinate schema
* execute unsafe SQL
* lack validation layers
* provide no human control
* fail in production environments

Smart SQL Query Agent fixes this by introducing:

✔ Multi-stage validation
✔ Schema-aware query generation
✔ Human-in-the-loop approval
✔ Safe execution boundaries
✔ Controlled workflow orchestration

This makes it suitable for **enterprise data access and production analytics tools**.

---

## 🧠 Core Capabilities

### Natural Language → SQL

Translate user questions into database queries using LLM reasoning.

### Schema-Aware Intelligence

Uses real database schema when available to generate accurate SQL.

### Multi-Layer Safety Validation

* SQL injection detection
* syntax validation
* schema validation
* destructive query blocking

### Human-in-the-Loop Governance

Pause execution for manual approval, editing, or regeneration.

### Secure Query Execution

* read-only enforcement
* execution timeouts
* result limits
* database-agnostic engine

### Intelligent Result Explanation

Converts raw SQL output into clear, human-readable insights.

---

## 🏗 Architecture Overview

The system is implemented as a **LangGraph workflow pipeline**:

```
User Question
     ↓
Input Validation
     ↓
Database Connectivity Check
     ↓
Schema Retrieval (if DB connected)
     ↓
SQL Generation (LLM)
     ↓
SQL Validation
     ↓
Human Review (interrupt + approval)(Optional)
     ↓
Safe Query Execution
     ↓
Result Processing
     ↓
Natural Language Response
```

Each stage updates a shared workflow state to ensure deterministic routing and safe recovery.

---

## 🔒 Safety Design Principles

This agent is designed for **production environments handling sensitive data**.

* No SQL execution without validation
* No execution without human approval (configurable)
* Read-only queries enforced by default
* Injection detection at input stage
* Schema-grounded query generation
* Retry and fallback mechanisms
* Secure connection handling

---

## 🧰 Tech Stack

* **LangGraph** — workflow orchestration & state management
* **LangChain** — Embedding & prompt management 
* **LLMs** — SQL generation & result explanation
* **SQLAlchemy** — database abstraction layer
* **Python** — core implementation
* **Human Interrupts** — approval governance
* **Checkpointing** — workflow resume capability

Supported databases:

* PostgreSQL
* MySQL
* SQLite
* Microsoft SQL Server

---

## ⚙️ Installation

```bash
git clone https://github.com/your-username/smart-sql-query-agent.git
cd smart-sql-query-agent
pip install -r requirements.txt
```

Configure environment variables:

```
DB_CONNECTION=your_database_connection_string
LLM_API_KEY=your_api_key
```
'
## 📂 Project Structure

```
smart-sql-query-agent/
│
├── workflow.py
├── state.py
├── nodes/
│   ├── start_node.py
│   ├── input_validation_node.py
│   ├── database_check_node.py
│   ├── schema_retrieval_node.py
│   ├── sql_generation_node.py
│   ├── sql_validation_node.py
│   ├── human_review_node.py
│   ├── query_execution_node.py
│   └── result_
├── requirements.txt
└── README.md
```

---

## 🎯 Intended Use Cases

* AI-powered analytics assistants
* Internal data copilots
* Business intelligence interfaces
* Secure NL-to-SQL systems
* Governed data access tools
* Enterprise data platforms

---

## 🧪 Example Query

**Input**

```
Show me the top 5 products by total sales last quarter
```

**Agent Output**

* Generated SQL
* Execution result
* Natural language explanation of insights

---

## 🛣 Roadmap

* Web UI for human review
* Role-based approval policies
* Query performance optimization hints
* Multi-database federation
* Query caching layer
* Visualization generation
* Audit logging dashboard

## 👤 Author

Built by **Malya Patel**

If this project helps you, consider starring the repository.
