# Personal ChatGPT Web App v2

A feature-rich AI chat web app built with FastAPI + HTML/JS frontend, upgraded to v2 with long-term memory, multimodal input, auto model routing, tool use, and MCP integration.

## v2 Highlights

- Chat export
  - Export room chat as Markdown
  - Export room chat as JSON
- Token usage statistics
  - Input/output/total token estimation from backend stream metadata
  - Frontend token usage indicator with high-usage warning
- Enhanced memory panel
  - Add memory with tags
  - Filter by tag
  - Filter by time range (7 days / 30 days / all)
  - Batch delete selected memories
- Long-term memory
  - Per-user memory vault in data/memories
  - Keyword-based retrieval and prompt context injection
- Multimodal support
  - Document parsing: txt, md, csv, json, pdf, docx
  - Image analysis
  - Audio analysis/transcription
- Auto routing
  - Auto choose model by intent, message characteristics, and attachment type
- Tools and MCP
  - Built-in tools: calculator, current_time, memory_search
  - MCP tools via stdio server: read_file, list_directory, fetch_url, write_file
- Authentication
  - Register/login and per-user scoped data

## Tech Stack

- Backend: FastAPI
- Frontend: HTML/CSS/Vanilla JavaScript
- LLM APIs: Groq-compatible OpenAI SDK + Gemini API
- Protocol: MCP (Model Context Protocol) via stdio

## Project Structure

- main.py: FastAPI backend
- mcp_server.py: MCP tool server
- index.html: main web UI
- auth.html: login/register UI
- requirements.txt: dependencies
- data/users.json: user records
- data/memories: per-user memory files

## Quick Start

1) Create and activate virtual environment

- Linux/macOS
  - python -m venv .venv
  - source .venv/bin/activate

2) Install dependencies

- pip install -r requirements.txt

3) Configure environment variables in .env

- GROQ_API_KEY=your_key
- OPENAI_API_KEY=your_key_optional
- GEMINI_API_KEY=your_key_optional

4) Start server

- python main.py

5) Open app

- http://localhost:8000

## API Endpoints (v2)

- GET /api
- GET /api/version
- GET /api/health
- GET /api/models
- POST /api/chat
- GET /api/tools
- POST /api/tools/execute
- POST /api/upload
- POST /api/export/chat
- POST /api/export/backup
- POST /api/import/backup
- GET /api/memory/{username}
- POST /api/memory/{username}
- PUT /api/memory/{username}/{memory_id}
- DELETE /api/memory/{username}/{memory_id}
- GET /api/memory/{username}/search
- POST /api/memory/{username}/batch-delete

## Version

Current backend version: 2.0.0
