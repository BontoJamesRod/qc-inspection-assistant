# QC Inspection Assistant (RAG)

An AI assistant that answers quality-inspection questions from company documents, with page-level sources.

> 🚧 Work in progress. Being built step by step.

## Progress
- [x] Setup: folders, libraries, local LLM, sample documents
- [ ] 1. Load documents
- [ ] 2. Chunk
- [ ] 3. Embed
- [ ] 4. Store (ChromaDB)
- [ ] 5. Retrieve
- [ ] 6. Generate (Ollama)
- [ ] 7. Show sources
- [ ] 8. Interface (Streamlit)
- [ ] 9. Evaluation
- [ ] 10. Final README and demo

## Tech stack
Python · sentence-transformers · ChromaDB · Ollama (llama3.2:3b) · Streamlit

## Sample data
`data/sample_docs/` contains fictional inspection documents (garments, AQL sampling, electronics, packaging) written for this project. They contain no real company data.
