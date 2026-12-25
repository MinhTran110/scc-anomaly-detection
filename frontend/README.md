# SCC React monitoring preview

This is a parallel, read-only React/TypeScript preview. The existing Streamlit dashboard remains at `http://localhost:8501`.

## Ports

- Streamlit: `8501` (existing, unchanged)
- React preview: `5173`

The current UI uses clearly marked demo values until a read-only API adapter is approved. It does not write SQL, Redis, Bytewax, incidents, alerts or Telegram messages.

```bash
npm install
npm run dev
```
