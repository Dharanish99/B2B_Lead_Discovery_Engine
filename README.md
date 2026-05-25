# 🚀 B2B Lead Discovery & Harvesting Engine

An enterprise-grade, platform-aware B2B Lead Discovery and Harvesting Engine. The application accepts direct company URLs or B2B directories (e.g., IndiaMART, Tradeindia, Tracxn), harvests relevant business profiles using an intelligent 3-tier search chain, deep-scrapes target websites using Playwright, extracts rich business signals, and uses Groq AI models to compute highly accurate buying intent scores.

---

## 🌟 Key Features

*   **Platform-Aware Input Routing**: Automatically detects direct URLs vs. major B2B platforms.
*   **3-Tier Resilient Search Fallback**:
    $$\text{SerpAPI (Primary)} \longrightarrow \text{Google Custom Search (Secondary)} \longrightarrow \text{DuckDuckGo HTML (Tertiary)}$$
*   **Playwright Asynchronous Scraping**: Multi-page deep crawler with dynamic JS rendering, safety rate limits, and PDF extraction.
*   **Multi-Dimensional Signal Extraction**: Detects phone numbers, emails, export certifications, machinery scale, employee size, and tech-stack signals.
*   **Fast, High-Precision AI Scoring**: Powered by Groq LLM to instantly analyze buying fit and intent.
*   **Real-time Observability**: Granular job pipeline states (`detecting`, `searching`, `harvesting`, `filtering`, `scraping`, `scoring`, `completed`) and dedicated debugging endpoints.
*   **Cost-Efficient UI Badging**: Auto-detects disabled platforms (e.g., Google Maps) and warns the user gracefully instead of failing.

---

## 🏗️ Architecture & Flow

```mermaid
graph TD
    A[User Input URL + Product] --> B{Platform Detector}
    
    B -->|B2B Platform: IndiaMART/Tradeindia| C[Directory Harvester]
    B -->|Direct Company Website| D[Deep Scraper]
    B -->|Disabled Platform: Google Maps| E[Frontend Warning Badge]
    
    C --> F[Unified Fallback Search Chain]
    F -->|1. SerpAPI| G[Extract Companies]
    F -->|2. Google CSE| G
    F -->|3. DuckDuckGo HTML| G
    
    G --> H[Non-Destructive Pre-Filter]
    H -->|High/Medium Relevance| D
    H -->|Low Relevance| I[Filtered Out]
    
    D --> J[Playwright Crawler & BeautifulSoup]
    J --> K[Signal Extractor]
    K --> L[Groq AI Scorer]
    L --> M[SQLAlchemy Async SQLite DB]
    M --> N[Interactive Dashboard]
```

---

## 🛠️ Tech Stack

### Backend
*   **Core**: FastAPI (Asynchronous, High-Performance)
*   **Database**: SQLite (via `aiosqlite`) & SQLAlchemy 2.0 (Async)
*   **Web Crawling**: Playwright (Headless Chromium) & BeautifulSoup4
*   **LLM Inference**: Groq API (High-speed Llama 3)
*   **Search integration**: SerpAPI & Google Custom Search

### Frontend
*   **Framework**: React 18, TypeScript, Vite
*   **State Management**: Zustand
*   **Styling**: Tailwind CSS & Lucide Icons

---

## 🚀 Installation & Setup

### Prerequisites
*   Python 3.10+
*   Node.js 18+ (for frontend and Playwright binary management)

### 1. Backend Setup
1.  Navigate to the backend directory:
    ```bash
    cd backend
    ```
2.  Create and activate a virtual environment:
    ```bash
    python -m venv myenv
    # On Windows:
    myenv\Scripts\activate
    # On macOS/Linux:
    source myenv/bin/activate
    ```
3.  Install dependencies:
    ```bash
    pip install -r requirements.txt
    ```
4.  Install Playwright browser binaries:
    ```bash
    playwright install chromium
    ```
5.  Configure environment variables:
    ```bash
    cp .env.example .env
    ```
    Open `.env` and fill in your keys:
    *   `GROQ_API_KEY`: Required for AI relevance scoring.
    *   `SERPAPI_KEY`: Primary search API.
    *   `GOOGLE_CSE_KEY` & `GOOGLE_CSE_ID`: Secondary fallback.

### 2. Frontend Setup
1.  Navigate to the frontend directory:
    ```bash
    cd ../frontend
    ```
2.  Install dependencies:
    ```bash
    npm install
    ```

---

## 🏃 Running the Application

### Start the Backend
From the `backend` directory:
```bash
uvicorn app.main:app --reload
```
*   **API Docs**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
*   **API Health**: [http://127.0.0.1:8000/](http://127.0.0.1:8000/)

### Start the Frontend
From the `frontend` directory:
```bash
npm run dev
```
*   **URL**: [http://localhost:5173](http://localhost:5173)

---

## 📊 Pipeline Observability & Debugging

If you need to analyze how many companies were harvested, filtered out, or scraped during a running job, you can make a GET request to the dedicated debugging endpoint:
```http
GET http://127.0.0.1:8000/api/v1/jobs/{job_id}/debug
```

### Response Example:
```json
{
  "job_id": "e59f4296-6e9f-43b6-96a1-f3b174ac4c1d",
  "status": "completed",
  "target_url": "https://www.indiamart.com",
  "product": "CNC Machines",
  "platform_mode": true,
  "metrics": {
    "harvested_count": 28,
    "pre_filtered_out": 12,
    "scraped_success": 16,
    "leads_saved": 16
  }
}
```
