# Personal RAG Assistant

Chat with your own documents. Upload PDFs, Word files, notes or code and get streamed answers
with clickable source citations.

## Features
- Upload PDF, DOCX, TXT, MD, CSV and code files, or paste a note
- Hybrid retrieval: vector similarity + BM25 keyword search, merged with Reciprocal Rank Fusion
- Streaming answers with citations that open the exact source passage
- Search all documents or only the ticked ones
- Saved chat history and Markdown export
- Background indexing with progress, duplicate detection
- Password protection, light/dark theme, mobile layout
- Automatic fallback model when the main model is rate limited

## Architecture
    Browser (HTML/CSS/JS) -> FastAPI
      upload:  extract text -> chunk -> embed (Gemini Embedding 2) -> PostgreSQL / SQLite
      ask:     embed question -> vector + BM25 search -> RRF -> prompt -> Gemini (streamed)

## Deploy on Render (about 15 minutes, all free)

### 1. Get a Gemini API key
Go to https://aistudio.google.com/apikey, sign in, click **Create API key**, copy it.

### 2. Create a free database
Go to https://neon.com, sign up, create a project (pick the Singapore region),
click **Connect** and copy the connection string (starts with `postgresql://`).
Without this, uploads are erased every time the free Render server sleeps.

### 3. Put the code on GitHub
1. Unzip the download.
2. On github.com: **New repository** -> name it `personal-rag-assistant` -> Create.
3. Click **uploading an existing file**, then drag in everything *inside* the
   `personal-rag-assistant` folder (not the folder itself), and **Commit changes**.
   `render.yaml` must be visible at the top level of the repository.
   **If you ran it locally first, do not upload `.env`, `.venv` or `data`** (they hold your key and files).

### 4. Deploy
1. On https://dashboard.render.com: **New** -> **Blueprint** -> connect the repository.
2. Fill in the three values:
   - `GEMINI_API_KEY`: from step 1
   - `APP_PASSWORD`: any password you choose (you type it to open the app)
   - `DATABASE_URL`: from step 2
3. Click **Deploy Blueprint** and wait for the status to become **Live**.
4. Open the `https://...onrender.com` link.

## Run on your own computer (Python 3.11+)
Windows: double-click `run.bat`. Mac/Linux: `./run.sh`. Then open http://localhost:8000.

## Settings (environment variables)
| Name | Default | Purpose |
|---|---|---|
| GEMINI_API_KEY | required | Gemini API key |
| APP_PASSWORD | empty (no login) | Protects the app |
| DATABASE_URL | local SQLite | PostgreSQL connection string |
| CHAT_MODEL | gemini-3.8-flash | Main answer model |
| FALLBACK_MODEL | gemini-3.5-flash-lite | Used if the main model is busy |
| EMBED_MODEL | gemini-embedding-2 | Embedding model (re-upload files if changed) |
| MAX_FILE_MB | 10 | Upload limit |
| MAX_CHUNKS_PER_DOC | 400 | Roughly 150 pages |

## Troubleshooting
| Problem | Fix |
|---|---|
| First load takes about a minute | Normal: free Render services sleep after 15 idle minutes |
| "rate limit reached" | Wait a minute. Upload large files one at a time |
| "rejected the API key" | Re-copy the key in Render -> Environment |
| "model not found" | Google retired a model: set CHAT_MODEL / FALLBACK_MODEL to current names |
| PDF has no readable text | It is a scanned image; OCR is not supported |
| Forgot the password | Change APP_PASSWORD in Render -> Environment |

## Tests
    pip install -r requirements-dev.txt
    pytest
Tests use a fake Gemini server, so they need no API key.

## Limits
Built for one user. Vector search runs in memory, which suits a few thousand chunks.
On Google's free tier your content may be used to improve their products,
so do not upload Aadhaar, bank or other sensitive documents.
