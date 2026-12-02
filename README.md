# SecureFolio AI

SecureFolio AI is a permission-aware personal portfolio and Gemini 4 Hydrogen-powered assistant. It
filters portfolio records through four deterministic visibility tiers before rendering them
or passing them to the language model.

## Features

- Public, signed-in, selected-visitor, and owner-only data tiers
- Permission-scoped visitor Q&A using Google AI Studio
- Pre-LLM Unicode, hidden-comment, length, and prompt-injection checks
- Owner workflow: upload notes, sanitize, draft, preview, approve, and publish
- Supabase email/password authentication with identity-based access\n- Per-user persistent conversations with row-level security\n- Context-aware chat history and automatic scrolling


## Local setup (Windows 11)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Copy `.env.example` to the ignored `.env` file and configure Google AI Studio plus Supabase:

```dotenv
GEMINI_API_KEY=your_key_here
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_ANON_KEY=your_publishable_anon_key
OWNER_EMAIL=van.lam@cstu.edu
```

In the Supabase dashboard, open **SQL Editor** and run `supabase/schema.sql` once. This
creates the conversation tables and row-level security policies, so users can read and write
only their own history. In **Authentication > URL Configuration**, add the Cloud Run URL:

```text
https://securefolio-ai-1044435984300.us-west1.run.app/
```

Run the app:

```powershell
streamlit run app.py
```

Use `selected@example.com` in the selected-visitor preview to see the sample selected-tier
record.


## Cloud Run configuration

Set `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `OWNER_EMAIL`, and `GEMINI_API_KEY` on the
Cloud Run service. Redeploy the branch after the Supabase schema has been applied. Never put
the Supabase service-role key in this application; the publishable/anon key plus RLS is the
intended configuration.
