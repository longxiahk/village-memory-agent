# Village Memory Agent

A personal agent that lives on a Fly.io Sprite and keeps a family's village stories alive: you tell it who remembered what, and when you ask, it answers only from those memories and quotes the storyteller back.

Semantic reranking runs through the Pinecone Sprites connector, so the API key never enters the Sprite — and with no connector attached it still answers from local matching, because a grandmother's story should never depend on a key.

## Run

```bash
python3 agent.py
# open http://localhost:8080
```

No LLM API key required. Seed memories are fictional examples.

## Endpoints
- `GET /` — ask / add a memory
- `POST /api/ask` — `{"question": "what happened in the flood year?"}`
- `GET|POST /api/memories`
- `GET /connected` — shows connector configured + that no raw API keys are in the environment

Built for Fly.io Hack-mas.
