# Evaluating Ask HomeBase

Three things are measured, and they are kept apart:

| | Question | Language model | Status |
| --- | --- | --- | --- |
| Retrieval | Are the right listings found? | No | Measured, below |
| Answers without a model | How good is the service with no API key? | No | Measured, below |
| Answers from the model | Is the answer correct, supported and cited? | Yes, paid | **Not run yet** |

Run everything from `ai-service/`. [DATASET-REVIEW.md](DATASET-REVIEW.md) lists what is wrong or doubtful in the data.

## Development and held-out questions

| File | Questions | Use |
| --- | --- | --- |
| `queries.jsonl`, `answers.jsonl` | 30 and 40 | Development. They were read while the feature was built, so their scores are optimistic |
| `queries_heldout.jsonl` | 32 | Held out. Committed before the filter code was written, and run without later changes to the filters |
| `answers_heldout.jsonl` | 24 | **No longer clean.** The scorer was corrected after their first run |
| `answers_unseen.jsonl` | 25 | Written after the service and the scorer were frozen |

`frozen.json` holds the hash of every question file, the scorer, the prompt and the seed listings. CI fails, and a paid
run refuses to start, if one of them changed. `original-2026-12-26/` keeps the first labels and baseline results.

## Retrieval

The first version ranked listings by similarity only. Now price, type, bedrooms, bathrooms, size and neighbourhood are
read from the question with rules and applied in SQL, and similarity ranks what is left.

all-MiniLM-L6-v2, the model the service uses, on 20 listings, from
[this CI run](https://github.com/beaprogram/Homebase/actions/runs/52055213452):

| Metric | Development, before | after | Held-out, before | after |
| --- | --- | --- | --- | --- |
| Recall@3 | 0.87 | 0.91 | 0.56 | **0.93** |
| Recall@5 | 0.94 | 0.98 | 0.62 | **0.97** |
| MRR@5 | 0.83 | 0.88 | 0.62 | **0.96** |
| Precision@5 | 0.28 | 0.55 | 0.20 | **0.68** |
| Returned listings that break a stated condition | 61% | 0% | 74% | **0%** |
| Returns nothing when nothing fits | no such questions | | 0 of 7 | **6 of 7** |

The held-out set asks for more conditions on purpose, so filtering helps it more. It is not a sample of real visitors.
Questions without conditions did not improve: the four in the held-out set stay at 0.83.

**Speed.** With PostgreSQL 16 and pgvector on one machine, the median search went from 6.3 to 7.2 ms (310 searches,
connection included, made-up vectors). Embedding the question takes about 8 ms on top, before and after.

**Why some questions scored 0.56 before.** An earlier version of this page blamed price limits. That was too broad. The
group had three questions: one price limit, one listing type and one number of bedrooms. All three fail for the same
reason: an embedding places similar texts together, but it cannot compare numbers or exclude a type.

**What still fails.** "Place with a swimming pool" returns listings although none has a pool, because no rule covers
amenities. "Utilities included in the rent" and "chef or gourmet kitchen" miss one of their listings in the top five.

## Answers without a model

An answer is correct only if it has the facts, names the right listings and, when the question asks which ones, no wrong
ones. These numbers use word matching, so they can be repeated offline. CI also prints them with MiniLM.

| | Development (40) | Held-out, not clean (24) | **Unseen (25)** |
| --- | --- | --- | --- |
| Before: three titles | 0.00 | 0.00 | 0.08 |
| Quote the best matching listing | 0.55 | 0.42 | 0.36 |
| After: list what matched the filters | 0.45 | 0.50 | **0.44** |

These are floors for the model to beat, not results of the product with a model. With 25 questions, the 95% interval for
0.44 is 0.27 to 0.63, so the difference to 0.36 proves nothing.

**What the unseen questions found.** "$1,700 or less" is not read as a limit. Street names are not matched unless the
similarity finds them. Both stay unfixed until the model has been evaluated, because a fix would change frozen code.

**About the unseen set.** It had 30 questions at first. After the first run, five were removed because they repeated a
development question. That was decided by comparing the texts. The last row scored 0.43 before and 0.44 after.

**About the held-out set.** The last row first scored 0.46. The scorer then read "three bedrooms" in a question and "3
bedrooms" in the answer as an unsupported number. Correcting that gave 0.50.

An earlier report gave the first row 0.20 on the development questions. It counted an answer as correct when it named the
right listing among wrong ones.

## Running the model (paid)

Run it on your own computer, so the key stays there. Use Python 3.12 and start in `ai-service/`.

| Step | Command | What to expect |
| --- | --- | --- |
| 1 | `git pull` | The latest `main` |
| 2 | `python3.12 -m venv .venv` | |
| 3 | `source .venv/bin/activate` | |
| 4 | `pip install -r requirements.txt` | A large download, because of PyTorch |
| 5 | `python -m eval.freeze` | "Nothing changed since the freeze." If not, stop |
| 6 | `python -m eval.answer_eval --arms fallback extractive rules grounded legacy --set all --model claude-sonnet-4-6` | The expected cost. Sends nothing |
| 7 | `read -rs ANTHROPIC_API_KEY && export ANTHROPIC_API_KEY` | Paste the key and press Enter. It is not shown and not saved in the shell history |
| 8 | The command of step 6 with `--confirm-paid --max-usd 1` | The paid run. Never raise the limit to finish a stopped run without deciding it |
| 9 | `unset ANTHROPIC_API_KEY` | |
| 10 | `python -m eval.compare eval/results/answers-claude-sonnet-4-6-minilm-all.json --review review.md` | The results for each set, and the answers to read |

`grounded` runs before `legacy`, so a run that reaches the limit still has the service's own answers. The baselines are in
the same report, so every arm gets the same questions.

`compare.py` keeps the development, held-out and unseen questions apart. For each it prints correctness with an interval,
groundedness, citation precision and recall, unsupported numbers, abstention accuracy, delay, tokens and cost, and on how
many questions only the model or only a baseline was right.

**Before publishing:** read `review.md`. The scorer cannot see a false statement without a number, a listing or a listed
phrase. Publish the unseen result first, also when it is bad. Do not change a label, the prompt or the scorer after the
run and then run it again on the same questions.

`legacy` is the first prompt with similarity search. `grounded` is the service's own code: filters, structured listing
facts, checks and at most one correction. Before each request the script adds the highest possible cost of that request
to what was spent, and stops if the total could pass `--max-usd`. A failed request counts at its highest cost, corrections
are counted as requests of their own, and the client never retries by itself. Reports keep every answer, tokens, delay and cost.

It sends the 89 questions and the 20 synthetic listings to the Anthropic API, and no personal data.

## Limits

- An AI assistant drafted the questions, labels, parser and scorer. Nobody independent has reviewed them.
- 20 synthetic listings are few. High recall here says little about thousands of real ones.
- The parser covers English phrases that were thought of. Anything else falls back to similarity.
- The scorer cannot see a wrong statement that has no number, listing or listed phrase. Read the answers too.
