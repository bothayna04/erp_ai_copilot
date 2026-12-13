<p align="center"><img src="assets/banner.svg" alt="ERP AI Copilot — S2M internship project" width="100%"></p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-745A8F?style=for-the-badge&logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-4E766B?style=for-the-badge&logo=fastapi&logoColor=white">
  <img alt="Generative AI" src="https://img.shields.io/badge/Generative%20AI-925B78?style=for-the-badge">
  <img alt="Sage X3" src="https://img.shields.io/badge/ERP-Sage%20X3-745A8F?style=for-the-badge">
</p>

# ERP AI Copilot

**Software Engineering & AI Internship · S2M · July–August 2026**

A conversational ERP assistant developed during my internship at S2M to make structured business information and technical documentation easier to access through natural language.

The project combines local generative AI, query planning, semantic retrieval and ERP integration in a modular Python application, with a conversational Streamlit interface and business dashboards.

## Key capabilities

- Interpret natural-language requests and select a suitable data-access route.
- Build query specifications and compile SQL for structured data access with PostgreSQL.
- Connect to Sage X3 using SOAP/WSDL and SData interfaces.
- Retrieve relevant document passages through RAG with ChromaDB and local embeddings.
- Generate conversational answers using a local LLM through Ollama.
- Present business information with Streamlit dashboards and formatted responses.

## Architecture

```mermaid
flowchart TD
    U[Streamlit user interface] --> F[FastAPI]
    F --> A[Understand intent]
    A --> D[Decide route]
    D --> P[Plan and build query]
    P --> Q[SQL compiler]
    P --> S[SOAP / SData integration]
    P --> R[RAG retrieval]
    Q --> DB[(PostgreSQL)]
    S --> ERP[Sage X3]
    R --> C[(ChromaDB)]
    DB --> G[Response generation]
    ERP --> G
    C --> G
    G --> U
```

The five-stage logical pipeline separates understanding, route selection, query construction, execution and response generation. The RAG path indexes authorized documents and retrieves context for the local language model.

## Technology stack

| Layer | Technologies |
|---|---|
| Backend | Python, FastAPI |
| Frontend | Streamlit |
| Data access | SQL, PostgreSQL, SQLAlchemy, psycopg2 |
| ERP integration | Sage X3, SData, SOAP/WSDL, Zeep |
| Applied AI | Ollama, Llama 3, RAG, embeddings, ChromaDB |
| Infrastructure | Docker Compose, local development environment |

## Repository structure

```text
backend/
  app/
    api/              API endpoints and dashboard
    compilers/        SQL compilation
    domain/           Domain models, catalog and semantics
    infrastructure/   Database, Ollama, RAG and SOAP adapters
    pipeline/         Orchestration, planning and response logic
    presentation/     Cards and formatted results
    services/         Application services
    tools/            Integration tools
  requirements.txt
  test_*.py
frontend/
  components/          Chat, dashboard and interface components
  services/            API client
  styles/              UI styling
  streamlit_app.py
docs/                  Instructions for authorized RAG documents
docker-compose.yml
.env.example
```

## Local exploration

1. Use an isolated development environment and credentials issued for authorized synthetic/test systems. Copy `.env.example` to `.env`, populate new local credentials and set the environment variables for the Python process. Do not reuse any previously exposed secrets.
2. Optionally start the local PostgreSQL service with `docker compose up -d`. The original ERP tables and synchronization data are not provided; provision a compatible test schema before use.
3. Set up Ollama and the local model/embedding configuration.
4. Install backend dependencies from `backend/requirements.txt` and open the application from the backend directory, for example `uvicorn app.main:app --host 127.0.0.1 --port 8000`.
5. For the frontend, see [Streamlit setup](frontend/README.md). Install its dependencies and run `streamlit run streamlit_app.py` from the frontend directory.
6. For retrieval, supply only permitted synthetic or appropriately licensed documents and rebuild the vector index locally. [RAG data guidance](docs/README.md).

No live Sage X3 access, end-to-end execution or production security audit was performed on the sanitized portfolio version.

## Portfolio snapshot and confidentiality

This is the advanced recovered internship source, prepared for professional portfolio review. Private connection defaults were moved to environment variables. The generated vector store, original document corpus, exported XML samples and index state are excluded from the current branch as a precaution. The application modules remain available. No internal ERP records or production credentials are required or provided for exploration.

The original system was developed in an enterprise context. Use only authorized test resources, and seek the appropriate authorization before reusing or distributing enterprise code or materials.

## Author

**Bothayna Akhdar-Idrissi**  
Software Engineering & AI intern at S2M — July to August 2026  
Final-year Information Systems and Communication Engineering student, ENSA El Jadida.

[GitHub](https://github.com/bothayna04) · [LinkedIn](https://www.linkedin.com/in/bothayna-akhdar-idrissi-55992328a/)
