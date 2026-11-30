# Knowledge base and retrieval

M6/M6i maintains separate `kb_*` SQL tables: cards, content-addressed chunks and a snapshot record. Native testing uses SQLite; deployment requires Postgres. Each ingestion is a transactional full reconciliation: embeddings are validated before replacement, unchanged content reuses vectors and failures preserve the previous snapshot. Duplicate canonical URLs and normalized text are removed. This is exact deduplication, not a claim that every differently worded mention of the same company has been entity-resolved.

Chunking uses 220 words with 40-word overlap and a 10,000-character safety cap. Citation IDs combine the immutable source record ID with a chunk-content digest. The snapshot hashes source metadata, embedding version and chunk configuration; versions must match for queries to be served.

The CPU model is `BAAI/bge-small-en-v1.5`, using the Qdrant ONNX artifact at revision `aa8f8b060edb00e03bfdd08813a2949946c8ba55`. It produces 384 dimensions. The five model/tokenizer files are hashed together (`5c3a5c6cd05440e40f541a03b4bf8a967a2fefaf042a411f6165a741edd87ff4`); runtime loading is offline and inference batches are bounded to sixteen. Weights are not committed. Nofal supplies the container/model artifact and deployment.

Retrieval computes normalized dense cosine and BM25, combines ranks using RRF (constant 60), then reranks candidates with an explicit blend: 60% normalized fusion score, 30% nonnegative cosine and 10% query-term coverage. This is a deterministic feature reranker, not a cross-encoder. Results include individual score components and distinct-card citations. Source, topic tag and crawl-freshness filters apply before ranking. Crawl freshness is not the same as the date of a market event.

Observed native evidence is in `docs/evidence/retrieval/`: 2,963 real indexed cards, 3,003 chunks and three platforms. Ingestion took 122.53 seconds after limiting batches. The smoke queries are AI-generated and carry no Recall@5 quality claim. Read [the human review instructions](RETRIEVAL-REVIEW.md) for the genuine twenty-query baseline. Retrieval regression integration remains pending that input; empty/generated benchmark files fail rather than silently passing.

Internal authenticated endpoints are POST `/ingest`, POST `/search` and GET `/snapshot`. `/health` is process liveness; `/ready` requires a populated index. Public student requests go through the gateway/workflows, not directly to the index. Published source text is untrusted evidence and must never become system instructions.
