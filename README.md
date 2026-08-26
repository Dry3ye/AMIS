# AMIS — Automated Market Intelligence System

A full-stack trading platform architecture with deterministic execution engine, AI research assistant, and hypothesis-first research protocol.

## Architecture

```
AMIS/
├── backend/          # FastAPI + SQLAlchemy + Pydantic
│   ├── atos/         # Automated Trading Operating System
│   │   ├── ai/       # AI research assistant (LM Studio client)
│   │   ├── engine/   # Deterministic trading engine
│   │   ├── data/     # Market data ingestion
│   │   └── strategies/ # Strategy families
│   └── requirements.txt
├── frontend/         # React + Vite + TypeScript
│   └── atos-frontend/
├── Architecture/     # System architecture docs
├── Decision Records/ # ADRs (Architecture Decision Records)
├── Engine-Research/  # Research documentation
├── Glossary/         # Domain terminology
└── Master-Prompts/   # AI agent prompts
```

## Tech Stack

- **Backend:** FastAPI, SQLAlchemy 2.0, Pydantic 2, PyYAML, NumPy, Pandas, Statsmodels
- **Frontend:** React 18, Vite, TypeScript, React Router
- **AI Integration:** LM Studio local LLM client
- **Testing:** pytest

## Key Principles (from ATOS Constitution)

1. **AI is not the trader** — AI assists research; deterministic engine executes
2. **Hypothesis-first research** — Every strategy starts with a falsifiable hypothesis
3. **Deterministic execution** — Same inputs always produce same outputs
4. **Strategy families over single strategies** — Diversify across uncorrelated families
5. **Event-sourced architecture** — Canonical event schema for auditability

## Getting Started

```bash
# Backend
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn atos.main:app --reload

# Frontend
cd frontend/atos-frontend
npm install
npm run dev
```

## Documentation

- [ATOS Constitution](ATOS-Constitution.md) — Core principles
- [Architecture Overview](Architecture/Architecture-ATOS-Overview.md)
- [Decision Records](Decision%20Records/) — ADR log
- [Glossary](Glossary/) — Domain terminology

## License

Private — All rights reserved.
