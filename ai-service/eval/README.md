# Evaluating Ask HomeBase

Two questions, measured separately:

| Step | Question | Command | Costs money |
| --- | --- | --- | --- |
| Retrieval | Are the right listings found? | `python -m eval.retrieval_eval` | No |
| Answer | Is the answer correct, supported and cited, and does it decline when the listings do not say? | `python -m eval.answer_eval` | Only the model arms |

Run both from `ai-service/`.

## Answer evaluation

`answers.jsonl` holds 40 labelled questions about the 20 seeded listings: 28 that the listings answer and
12 that they do not. The labels name the facts and listings a correct answer needs.

| Arm | What it is | Model |
| --- | --- | --- |
| `fallback` | What the service returns today without an API key | None |
| `extractive` | Quotes the best matching listing, or says "not stated" | None |
| `closed_book` | The question without any listings | Claude |
| `current` | The prompt the service uses today | Claude |
| `structured` | A candidate prompt: JSON, citations, told to decline | Claude |

### Results so far

**No language model has been evaluated yet.** These are the two free baselines, with plain word matching (BM25) as
the retriever. They set the bar that the model has to beat.

| Arm | Correct | Answerable questions (28) | Declines when it should (12) | Citation precision | Citation recall |
| --- | --- | --- | --- | --- | --- |
| `fallback` | 0.20 | 0.29 | 0.00 | 0.33 | 0.81 |
| `extractive` | 0.53 | 0.57 | 0.42 | 0.61 | 0.61 |

Every baseline answer is grounded, because both only repeat listing text. Neither can compare or add up prices.
With 40 questions the 95% interval on the 0.53 is 0.38 to 0.67. Reports with every answer are in `results/`.

### What building it showed

- The production prompt never tells the model what to do when the listings do not contain the answer. The
  `structured` arm tests whether saying so helps.
- The model is not given the number of bedrooms or bathrooms, or the square footage, although the database has them.
  Questions e07 and e08 cover this.
- With BM25, 4 of the 28 answerable questions never reach the model with all the listings they need. Three of them
  are price limits. A better prompt cannot fix that; a price filter before the search could.

### Running the model arms

```bash
python -m eval.answer_eval --arms closed_book current structured --retriever minilm                  # prints the cost
python -m eval.answer_eval --arms closed_book current structured --retriever minilm --confirm-paid   # runs it
```

Estimates on December 26, 2026 for 120 calls: $0.54 with `claude-sonnet-4-6` (the service's default), $0.36 with
`claude-sonnet-5-6` and $0.02 with `claude-haiku-5-5`. A run stops when its measured cost passes `--max-usd`
(default 1). Reports also record latency, tokens and measured cost.

### Limits

- The questions and labels are synthetic. They were drafted with an AI assistant together with the scorer, and the
  price labels were checked against the seed data by script. Nobody independent has reviewed them.
- Checks are deterministic. A wrong statement without a number or a listing title is not caught, so read the
  answers in the report before quoting a score.
- 40 questions show large differences only.
