# MailMind: Full-Stack AI Email Assistant 🚀

MailMind is a production-ready AI email client that connects directly to your real Gmail inbox via Google OAuth. It uses multi-agent workflows to summarize threads, draft replies, and extract tasks into a Kanban board.

## ✨ Features
- **Secure Gmail OAuth:** Read and send real emails safely.
- **AI Summaries:** LangGraph + Groq (Llama-3) generated executive summaries.
- **RAG Replies:** Tone-matched email drafting based on past sent emails.
- **Task Extraction:** Pydantic structured outputs to generate actionable to-dos with deadlines.
- **Premium UI:** Next.js 16 App Router, Tailwind v4, and Shadcn UI.

## 🛠️ Tech Stack
- **Frontend:** Next.js, React, TypeScript, Tailwind CSS, React Query
- **Backend:** Python, FastAPI, Pydantic
- **AI Engine:** LangGraph, LangChain, Groq API
- **Integrations:** Google Cloud Console, Gmail API

## 🚀 Getting Started

### 1. Backend Setup (`mailmind-api`)
\`\`\`bash
cd mailmind-api
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
\`\`\`
Create a `.env` file with your `GROQ_API_KEY`, `GOOGLE_CLIENT_ID`, and `GOOGLE_CLIENT_SECRET`.
Run the server:
\`\`\`bash
uvicorn main:app --reload --port 8000
\`\`\`

### 2. Frontend Setup (`mailmind-web`)
\`\`\`bash
cd mailmind-web
npm install
\`\`\`
Create a `.env.local` file with `NEXT_PUBLIC_API_URL=http://localhost:8000`.
Run the app:
\`\`\`bash
npm run dev
\`\`\`

## 📸 Screenshots
*(Add your screenshots here!)*
