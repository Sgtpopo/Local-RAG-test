# Local Desk chat UI

React 19 + Vite + Tailwind CSS v4 front end for the local RAG API in the parent folder.

```bash
npm install
npm run dev     # http://localhost:5173
npm run lint
npm run build
```

- Set `VITE_API_URL` in `chat-ui/.env` if the FastAPI backend is not on `http://localhost:8000`.
- All requests go through `src/api.js`, which adds the `X-Local-Desk: 1` header the backend requires.
- Citation parsing and matching live in `src/citations.js`.
- Fonts are bundled from `@fontsource`, so the UI makes no requests outside your machine.
