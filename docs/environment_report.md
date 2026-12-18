# Environment report

Generated 2026-12-17T22:45:22 by scripts/check_environment.py

- **OS:** Windows 11 (AMD64)
- **Python:** 3.13.14 at C:\Users\Lenovo\Documents\repos\Denial management chatbot\.venv\Scripts\python.exe
- **In virtual environment:** True
- **RAM:** 15.8 GiB total, 1.0 GiB available
- **CPU:** 4 cores / 8 threads
- **Free disk (project drive):** 150.4 GiB
- **CUDA GPU:** none detected (CPU inference)
- **Node.js:** v26.15.0
- **npm:** 11.21.3

## Python packages

- fastapi: 0.168.1
- uvicorn: 0.58.0
- pydantic: 2.14.4
- pydantic-settings: 2.16.4
- sqlalchemy: 2.1.10
- alembic: 1.20.1
- qdrant-client: 1.20.1
- rank-bm25: 0.2.2
- ollama: 0.6.5
- numpy: 2.5.5
- pandas: 3.1.2
- scipy: 1.18.1
- scikit-learn: 1.10.0
- torch: 2.16.0+cpu
- transformers: 5.27.1
- sentence-transformers: 6.3.0
- pymupdf: 2.2
- docling: 2.159.1
- openpyxl: 3.1.5
- python-docx: 1.2.0
- beautifulsoup4: 4.15.0
- lxml: 6.2.1
- requests: 2.34.2
- httpx: 0.29.0
- python-dotenv: 1.2.4
- pytest: 9.2.0
- python-multipart: 0.0.36

## Ollama

- **Ollama:** reachable at http://127.0.0.1:11434 (version 0.40.22)
- **Installed models:** bge-m3:latest, qwen3.5:4b, qwen3.5:2b
- **Chat model:** qwen3.5:4b: installed
- **Embedding model:** bge-m3: installed

## Configuration

- **ollama_chat_model:** qwen3.5:4b
- **ollama_embed_model:** bge-m3
- **ollama_num_ctx:** 4096
- **qdrant_mode:** local
- **database_url:** sqlite:///./data/local/denials.db
- **allow_real_phi:** False
- **allow_external_llm:** False
