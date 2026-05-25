# B2B Lead Discovery Engine - React Frontend Client

This is the React + TypeScript + TailwindCSS v4 frontend client for the **B2B Lead Discovery Engine**.

---

## 🛠️ Setup Instructions

### 1. Prerequisites
Ensure the FastAPI backend is initialized and executing locally:
- **Backend Host URL**: `http://localhost:8000`

### 2. Install Dependencies
Execute the standard package installation from this `frontend` directory:
```bash
npm install
```

### 3. Execution (Development Server)
Launch the local dev client matching Vite configurations:
```bash
npm run dev
```
Open [http://localhost:5173](http://localhost:5173) in your browser to interact with the Qualification dashboard.

### 4. Production Build
To compile the client environment for high-speed CDN deployments:
```bash
npm run build
```

---

## 🧭 Core Architectural Folders

- `src/api/client.ts`: Exposes standard `axios` REST calls (submitJob, getJob, exportLeads).
- `src/store/useAppStore.ts`: Leverages `zustand` to manage reactive polling checks and UI filter states.
- `src/components/`: Houses responsive table qualifiers (`LeadTable.tsx`), cards (`LeadCard.tsx`), and animations (`ScoreBar.tsx`).
