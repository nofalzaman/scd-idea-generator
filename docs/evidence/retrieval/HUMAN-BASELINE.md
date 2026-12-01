# Human-query retrieval baseline

The students supplied twenty questions: ten by Nofal and ten by Aoun Muhammad. Authorship is declared by the students; the AI performed schema/source checks, not independent human authorship verification. The import record preserves the original file hash and the user-approved q06 correction. Only Amplitude was removed from q06 expected cards because the question requires open-source tools. Original question wording and rationales are retained.

Measured on the committed 2,963-card / 3,003-chunk snapshot with the pinned offline BGE artifact. The live cluster's 2,966-card refreshed corpus is a separate snapshot, not silently substituted for the reproducible baseline.

- Recall@3: 0.5250
- Recall@5: 0.6333
- MRR: 0.6767
- nDCG@5: 0.5997
- Queries with at least one expected card in the top five: 16/20
- Native p50 / p95 retrieval latency: 0.911s / 1.010s (includes query embedding; hardware/load dependent)

No expected card reached the top five for: q06, q16, q17, q18. Per-query rankings and gold cards remain visible in `eval/retrieval/baseline.json`. These misses are not hidden or removed. A no-drop regression gate protects this baseline; it does not establish perfect retrieval or an absolute product-quality target. Broad questions may have relevant cards beyond the students' supplied gold labels. Multiple platform listings for one product remain separate card-level golds, not independent companies.

The initial uncorrected q06 measurement was retained locally under ignored outputs, then the corrected first baseline was measured. No committed baseline was overwritten. Subsequent candidates must use the identical corrected query hash and must not reduce Recall@5. New gold-label changes require an explicit reviewed rebaseline, not ranking-driven edits.

For manual screenshots, show the hosted retrieval job's completed benchmark step and its uploaded retrieval-results artifact, including the score and query count. Human cross-review/signatures remain human work; this record does not claim them.
