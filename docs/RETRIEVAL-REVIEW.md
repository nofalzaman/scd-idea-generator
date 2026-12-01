# Human retrieval review — required input

Nofal: q01–q10. Aoun: q11–q20. Write at least twenty distinct questions in your own words after reading the indexed public cards. They must not be AI-written questions relabelled as human work.

1. Open [the review catalog](../eval/retrieval/catalog.md). Its links point to the actual public sources. Use a range of topics and all three platforms; include both product-name and paraphrased problem/use-case queries.
2. Copy `eval/retrieval/human-queries.template.jsonl` to `eval/retrieval/human-queries.jsonl`.
3. Each line is one question. Fill `question`, list the relevant `expected_card_ids` from the catalog, explain why those sources answer it in `rationale`, and check `author`. Add more than one gold card when several are relevant. Set `authorship` to `human` only for a question you actually wrote yourself.
4. Independently check each other's expected cards against the linked source. Do not pick expected results by copying the system's ranking; that would hide retrieval failures.
5. Send the completed file path. The evaluation command will reject blank/template/generated declarations, fewer than twenty questions, duplicate questions/IDs and gold cards outside the indexed snapshot.

Example field meanings (not a benchmark question): `id` is the worksheet row, `expected_card_ids` contains identifiers such as `ycombinator:airbnb`, and `rationale` explains the relevant source passage. Do not enter credentials or personal student data.

Run locally after seeding the offline embedding artifact and ingesting the snapshot:

```powershell
python -m jobs.retrieval_benchmark --record-baseline
```

This creates `eval/retrieval/baseline.json`; commit it with the genuine questions. A later candidate runs `python -m jobs.retrieval_benchmark` against that baseline; Recall@5 must not drop below that baseline. Reports also include Recall@3, MRR, nDCG@5, coverage and p50/p95 latency. Human baseline and hosted regression evidence remain FILL until the real questions have been supplied and measured. The three AI-generated smoke queries are never included in that benchmark.

## Supplied worksheet

The twenty student-declared human questions are now in `eval/retrieval/human-queries.jsonl`. The initial measured baseline is `eval/retrieval/baseline.json`; see [the measurement and limitations](evidence/retrieval/HUMAN-BASELINE.md). Do not rerun `--record-baseline` over it. Use `python -m jobs.retrieval_benchmark` for subsequent comparisons.
