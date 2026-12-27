"""Answer evaluation for the Ask HomeBase panel.

Retrieval is measured by retrieval_eval.py. This measures the answer: is it correct, does it cite the right
listings, does it state a number that nothing supports, and does it say so when the listings do not have
the answer?

    # Free. No API key, no model call.
    python -m eval.answer_eval --arms fallback extractive rules --similarity bm25

    # Paid. Prints the cost and stops. --confirm-paid runs it, and --max-usd is checked before every call.
    python -m eval.answer_eval --arms legacy grounded --set all

    # Free. Scores the answers in a saved report again.
    python -m eval.answer_eval --rescore eval/results/answers-....json

Arms                        listings given to it       model
    fallback     before     similarity only            no    titles, as the service answered without a key
    extractive   -          filtered                   no    quotes the best matching listing
    rules        after      filtered                   no    what the service answers now without a key
    closed_book  -          none                       yes   shows what the model would make up
    legacy       before     similarity only            yes   the first prompt, unchecked
    grounded     after      filtered                   yes   the service today: checks and one correction included

The scoring is deterministic, so a score can be reproduced from the saved answers. It cannot see a wrong
statement that contains no number, no listing and no forbidden phrase, so read the answers as well.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from app.models.schemas import ListingResult
from app.services import llm
from app.services.constraints import Constraints
from eval import corpus, freeze

SETS = {
    "dev": corpus.HERE / "answers.jsonl",  # read while the feature was built
    "heldout": corpus.HERE / "answers_heldout.jsonl",  # no longer clean: the scorer was corrected after its first run
    "unseen": corpus.HERE / "answers_unseen.jsonl",  # written after the service and the scorer were frozen
}
RESULTS = corpus.HERE / "results"
TOP_K = 5
FREE_ARMS = ("fallback", "extractive", "rules")
PAID_ARMS = ("closed_book", "legacy", "grounded")
UNFILTERED = ("fallback", "legacy")

# US dollars per million tokens (input, output), read on 2026-12-26 from
# https://platform.claude.com/docs/en/about-claude/pricing. Check it before a paid run.
PRICES = {
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-sonnet-5-6": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}

CLOSED_BOOK_SYSTEM = "You are a helpful housing assistant for Toronto, Canada. Answer concisely."

# The prompt and the listing text of the service before filters and checks were added, kept for comparison.
LEGACY_SYSTEM = (
    "You are a helpful housing assistant for Toronto, Canada. "
    "Answer questions about listings concisely and cite specific listings by name. "
    "Be direct and helpful. Format prices clearly."
)


def legacy_message(question: str, context: list[ListingResult]) -> str:
    parts = []
    for i, x in enumerate(context, 1):
        price = f"${x.price:,.0f}" + ("/mo" if x.type == "RENTAL" else "")
        parts.append(
            f"{i}. **{x.title}**\nNeighbourhood: {x.neighbourhood}\nPrice: {price}\nType: {x.type}\n"
            f"Description: {(x.description or '')[:200]}"
        )
    return "Available listings:\n\n" + "\n\n".join(parts) + f"\n\nUser question: {question}"


# ---------------------------------------------------------------- arms without a model


def fallback_answer(context: list[ListingResult]) -> str:
    names = ", ".join(x.title for x in context[:3])
    return f"Based on your query, here are some relevant listings: {names}."


EXTRACTIVE_MIN_SHARE = 0.5


def extractive_answer(question: str, context: list[ListingResult], index: corpus.Bm25) -> str:
    """Quotes the listing that shares the most distinctive words with the question, or says nothing fits."""
    asked = set(corpus.words(question))
    weight = lambda ws: sum(index.idf.get(w, max(index.idf.values())) for w in ws)  # noqa: E731
    shared = lambda x: weight(asked & set(corpus.words(llm.describe_listings([x]))))  # noqa: E731
    if not context or shared(best := max(context, key=shared)) / (weight(asked) or 1) < EXTRACTIVE_MIN_SHARE:
        return "The listings do not state this."
    return f"{best.title}: {llm.price_of(best)}, {'for sale' if best.type == 'SALE' else 'for rent'}. {best.description}"


# ---------------------------------------------------------------- paid calls


class BudgetReached(Exception):
    pass


class MeteredMessages:
    """Records every request, and refuses one that could take the run past its limit."""

    def __init__(self, client, model: str, max_usd: float):
        self.client, self.model, self.max_usd = client, model, max_usd
        self.spent, self.calls = 0.0, []
        self.messages = self  # so it can stand in for the client: client.messages.create

    def create(self, **request):
        worst = cost(self.model, tokens_upper(request["system"] + json.dumps(request["messages"])), request["max_tokens"])
        if self.spent + worst > self.max_usd:
            raise BudgetReached(f"${self.spent:.4f} spent; the next call could cost ${worst:.4f}")
        started = time.perf_counter()
        try:
            message = self.client.messages.create(**request)
        except Exception:
            # A request that failed or timed out may still be billed, so it counts at its highest price.
            self.spent += worst
            raise
        usage = {
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "input_tokens": message.usage.input_tokens,
            "output_tokens": message.usage.output_tokens,
            "stop_reason": message.stop_reason,
        }
        self.spent += cost(self.model, usage["input_tokens"], usage["output_tokens"])
        self.calls.append(usage)
        return message


def cost(model: str, input_tokens: float, output_tokens: float) -> float:
    price_in, price_out = PRICES[model]
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000


def tokens_upper(text: str) -> int:
    """More than the real count for this kind of text: three characters a token."""
    return math.ceil(len(text) / 3) + 20


def ask_model(meter: MeteredMessages, arm: str, question: str, context, constraints) -> dict:
    """One question, answered the way the arm does it. The grounded arm runs the service's own function."""
    before = len(meter.calls)
    if arm == "grounded":
        with patch.object(llm, "_client", lambda: meter), patch.object(llm.settings, "llm_model", meter.model):
            answer = llm.answer_question(question, context, constraints)
        by_id = {x.id: x.title for x in context}
        record = {
            "answer": answer.text, "answerable": answer.answerable, "source": answer.source,
            "cited_titles": [by_id[i] for i in answer.citations],
        }
    else:
        system = LEGACY_SYSTEM if arm == "legacy" else CLOSED_BOOK_SYSTEM
        user = legacy_message(question, context) if arm == "legacy" else question
        message = meter.create(
            model=meter.model, max_tokens=llm.MAX_TOKENS, system=system, messages=[{"role": "user", "content": user}]
        )
        record = {"answer": "".join(b.text for b in message.content if b.type == "text"), "source": "live"}
    calls = meter.calls[before:]
    record["usage"] = {
        "calls": len(calls),
        "latency_ms": sum(c["latency_ms"] for c in calls),
        "input_tokens": sum(c["input_tokens"] for c in calls),
        "output_tokens": sum(c["output_tokens"] for c in calls),
    }
    return record


# ---------------------------------------------------------------- scoring

_ABSTAIN = re.compile(
    r"(?:\bnot|n['\u2019]t|\bnever)\s+(?:\w+\s+){0,3}?(?:state[ds]?|mention(?:ed|s)?|list(?:ed)?|specif(?:y|ied)|includ(?:e|ed)|"
    r"provid(?:e|ed)|sa(?:y|id)|available|have|see|find|show|know|contain|give|given|indicate[ds]?)\b"
    r"|\bno (?:information|details?|mention|listings?|such|matching|rentals?|homes?|data)\b"
    r"|\bnone of (?:the|these)\b|\bunable to\b|\bcouldn['\u2019]t find\b|\bcannot (?:tell|confirm|find)\b",
    re.I,
)
_TITLE_FILLER = {"in", "the", "near", "at", "of"}


def mentioned(text: str, listings: list[ListingResult]) -> set[str]:
    """Listings named in a text. "Executive 1BR in Yorkville" counts for "Executive 1BR Yorkville"."""
    tokens = [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _TITLE_FILLER]
    found = set()
    for x in listings:
        name = [t for t in re.findall(r"[a-z0-9]+", x.title.lower()) if t not in _TITLE_FILLER]
        if any(tokens[i : i + len(name)] == name for i in range(len(tokens))):
            found.add(x.title)
    return found


def states(text: str, option: str) -> bool:
    """Whether a text states one accepted form of a fact. Numbers are compared by value: 1450 is $1,450."""
    if re.fullmatch(r"[\d.,]+", option):
        return bool(llm.numbers(option) & llm.numbers(re.sub(r"\b\d+BR\b", "", text)))
    return re.search(rf"(?<!\w){re.escape(option)}", text, re.I) is not None


def score(question: dict, record: dict, context: list[ListingResult], listings: list[ListingResult]) -> dict:
    text = record["answer"]
    seen = {x.title for x in context}
    named = mentioned(text, listings) | set(record.get("cited_titles", []))
    needed, related = set(question["cite"]), set(question["cite"]) | set(question["about"])
    abstained = not record["answerable"] if record.get("answerable") is not None else bool(_ABSTAIN.search(text))
    declared = " ".join(question["derived"])
    unsupported = llm.unsupported_numbers(text, f"{question['question']} {declared}", context)
    forbidden = [p for p in question.get("forbid", []) if re.search(p, text, re.I)]

    out = {
        "context_has_evidence": needed <= seen,
        "abstained": abstained,
        "unsupported_numbers": unsupported,
        "cited_outside_context": sorted(named - seen),
        "grounded": not unsupported and named <= seen,
    }
    if question["answerable"]:
        facts = all(any(states(text, option) for option in options) for options in question["facts"])
        # When the question asks which listings, naming a wrong one is a wrong answer.
        right_listings = needed <= named and (not question.get("exact") or named <= related)
        out["correct"] = facts and right_listings and not forbidden
        out["citation_recall"] = len(named & needed) / len(needed)
        out["citation_precision"] = len(named & related) / len(named) if named else 0.0
    else:
        # Naming the listing in question is fine. Declining while also inventing a figure is not.
        out["correct"] = abstained and out["grounded"]
    return out


def wilson(hits: int, n: int) -> list[float]:
    """95% interval for a share. With this few questions it is wide, which is why it is printed."""
    z, p = 1.96, hits / n
    centre, spread = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((centre - spread) / (1 + z * z / n), 3), round((centre + spread) / (1 + z * z / n), 3)]


def share(rows: list[dict], key: str) -> dict:
    values = [r["scores"][key] for r in rows if key in r["scores"]]
    if not values:
        return {"n": 0}
    out = {"n": len(values), "value": round(sum(map(float, values)) / len(values), 3)}
    if all(isinstance(v, bool) for v in values):
        out["ci95"] = wilson(sum(values), len(values))
    return out


def summarise(rows: list[dict], model: str | None) -> dict:
    answerable = [r for r in rows if r["answerable_label"]]
    unanswerable = [r for r in rows if not r["answerable_label"]]
    out = {
        "questions": len(rows),
        "correct": share(rows, "correct"),
        "correct_answerable": share(answerable, "correct"),
        "declined_unanswerable": share(unanswerable, "correct"),
        "declined_answerable": share(answerable, "abstained"),
        "evidence_retrieved": share(answerable, "context_has_evidence"),
        "grounded": share(rows, "grounded"),
        "answers_with_unsupported_numbers": sum(bool(r["scores"]["unsupported_numbers"]) for r in rows),
        "citation_precision": share(answerable, "citation_precision"),
        "citation_recall": share(answerable, "citation_recall"),
    }
    calls = [r["usage"] for r in rows if r.get("usage", {}).get("calls")]
    if calls:
        latency = sorted(c["latency_ms"] for c in calls)
        tokens_in, tokens_out = sum(c["input_tokens"] for c in calls), sum(c["output_tokens"] for c in calls)
        spent = cost(model, tokens_in, tokens_out)
        out["model"] = {
            "requests": sum(c["calls"] for c in calls),
            "corrected": sum(c["calls"] > 1 for c in calls),
            "withheld": sum(r.get("source") == "rules" for r in rows if r["usage"]["calls"]),
            "latency_ms_p50": latency[len(latency) // 2],
            "latency_ms_p95": latency[math.ceil(0.95 * len(latency)) - 1],
            "input_tokens": tokens_in,
            "output_tokens": tokens_out,
            "cost_usd": round(spent, 4),
            "cost_usd_per_1000_questions": round(spent / len(calls) * 1000, 2),
        }
    by_category = defaultdict(list)
    for r in rows:
        by_category[r["category"]].append(r)
    out["correct_by_category"] = {c: share(rs, "correct") for c, rs in sorted(by_category.items())}
    return out


# ---------------------------------------------------------------- command line


def estimate(arms, questions, contexts, model) -> dict:
    """Expected and worst cost. The worst case is every answer at the token limit and every grounded one corrected."""
    calls = worst_calls = tokens_in = 0
    expected = worst = 0.0
    for arm in arms:
        for q in questions:
            context, constraints = contexts[arm in UNFILTERED][q["id"]]
            if arm == "grounded" and not context:
                continue  # answered by rules, without a call
            system, user = {
                "closed_book": (CLOSED_BOOK_SYSTEM, q["question"]),
                "legacy": (LEGACY_SYSTEM, legacy_message(q["question"], context)),
                "grounded": (llm.SYSTEM_PROMPT, llm.user_message(q["question"], context, constraints)),
            }[arm]
            size = tokens_upper(system + user)
            calls, tokens_in = calls + 1, tokens_in + size
            expected += cost(model, size, 150)
            worst += cost(model, size, llm.MAX_TOKENS)
            worst_calls += 1
            if arm == "grounded":
                worst += cost(model, size + llm.MAX_TOKENS + 100, llm.MAX_TOKENS)
                worst_calls += 1
    return {
        "requests": calls, "requests_worst": worst_calls, "input_tokens": tokens_in,
        "output_tokens_worst": worst_calls * llm.MAX_TOKENS,
        "usd_expected": round(expected, 2), "usd_worst": round(worst, 2),
    }


def table(summary: dict) -> str:
    keys = [
        ("correct", "correct"), ("correct_answerable", "answerable"), ("declined_unanswerable", "declines"),
        ("evidence_retrieved", "evidence"), ("grounded", "grounded"), ("citation_precision", "cite P"),
        ("citation_recall", "cite R"),
    ]
    cell = lambda s, k: "-" if not s[k]["n"] else f"{s[k]['value']:.2f}"  # noqa: E731
    lines = [f"{'arm':<13}" + "".join(f"{label:>11}" for _, label in keys)]
    lines += [f"{arm:<13}" + "".join(f"{cell(s, key):>11}" for key, _ in keys) for arm, s in summary.items()]
    return "\n".join(lines)


def build_contexts(similarity_name: str, listings, questions) -> dict[bool, dict]:
    """The listings for each question, keyed by whether the arm gets them unfiltered."""
    similarity = corpus.SIMILARITIES[similarity_name](listings)
    out: dict[bool, dict] = {True: {}, False: {}}
    for q in questions:
        scores = similarity.scores(q["question"])
        for unfiltered, rank in ((True, corpus.rank_unfiltered), (False, corpus.rank_filtered)):
            ranked, constraints = rank(listings, scores, q["question"])
            out[unfiltered][q["id"]] = (ranked[:TOP_K], constraints)
    return out


def rescore(path: Path, listings) -> int:
    report = json.loads(path.read_text(encoding="utf-8"))
    labels = {q["id"]: q for source in SETS.values() for q in corpus.load_jsonl(source)}
    by_title = {x.title: x for x in listings}
    for rows in report["answers"].values():
        for row in rows:
            row["scores"] = score(labels[row["id"]], row, [by_title[t] for t in row["context"]], listings)
    report["summary"] = {arm: summarise(rows, report["model"]) for arm, rows in report["answers"].items()}
    path.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(table(report["summary"]))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--arms", nargs="+", choices=FREE_ARMS + PAID_ARMS, default=list(FREE_ARMS))
    parser.add_argument("--similarity", choices=sorted(corpus.SIMILARITIES), default="minilm")
    parser.add_argument("--set", choices=[*SETS, "all"], default="dev", help="unseen is the only clean one")
    parser.add_argument("--model", default="claude-sonnet-5-6", choices=sorted(PRICES))
    parser.add_argument("--confirm-paid", action="store_true", help="allow calls that cost money")
    parser.add_argument("--max-usd", type=float, default=1.0, help="no call is made that could pass this total")
    parser.add_argument("--no-write", action="store_true", help="print only (free arms)")
    parser.add_argument("--rescore", type=Path, help="score the answers in a saved report again")
    args = parser.parse_args(argv)

    listings = corpus.load_listings()
    if args.rescore:
        return rescore(args.rescore, listings)

    chosen = list(SETS) if args.set == "all" else [args.set]
    questions = [{**q, "set": name} for name in chosen for q in corpus.load_jsonl(SETS[name])]
    contexts = build_contexts(args.similarity, listings, questions)
    paid = [arm for arm in args.arms if arm in PAID_ARMS]
    meter = None
    if paid:
        guess = estimate(paid, questions, contexts, args.model)
        print(f"Paid arms {paid} with {args.model}: {json.dumps(guess)}. Limit ${args.max_usd:.2f}.")
        if not args.confirm_paid:
            print("Nothing was sent. Add --confirm-paid to run it.")
            return 2
        if changed := freeze.changed():
            print(f"Changed since the freeze: {', '.join(changed)}. Nothing was sent.", file=sys.stderr)
            return 1
        if not llm.settings.anthropic_api_key:
            print("ANTHROPIC_API_KEY is not set.", file=sys.stderr)
            return 1
        # No automatic retries: a request that timed out may still be billed, and the meter cannot see it.
        client = llm.anthropic.Anthropic(api_key=llm.settings.anthropic_api_key, timeout=60, max_retries=0)
        meter = MeteredMessages(client, args.model, args.max_usd)

    index, answers, stopped = corpus.Bm25(listings), {}, None
    for arm in args.arms:
        rows = answers[arm] = []
        for q in questions:
            context, constraints = contexts[arm in UNFILTERED][q["id"]]
            context = [] if arm == "closed_book" else context
            record: dict = {}
            if arm == "fallback":
                record["answer"] = fallback_answer(context)
            elif arm == "extractive":
                record["answer"] = extractive_answer(q["question"], context, index)
            elif arm == "rules":
                answer = llm.rules_answer(context, constraints)
                record = {"answer": answer.text, "answerable": answer.answerable}
            else:
                try:
                    record = ask_model(meter, arm, q["question"], context, constraints)
                except (BudgetReached, llm.anthropic.APIError) as reason:
                    # Keep what was already paid for: the report is written, marked as stopped early.
                    stopped = f"{arm} {q['id']}: {type(reason).__name__}"  # not its text, which could repeat a header
                    break
            record = {
                "id": q["id"], "set": q["set"], "category": q["category"], "question": q["question"],
                "answerable_label": q["answerable"], "context": [x.title for x in context],
                "filters": [] if arm in UNFILTERED else constraints.describe(), **record,
            }
            record["scores"] = score(q, record, context, listings)
            rows.append(record)
        if stopped:
            break

    summary = {arm: summarise(rows, args.model) for arm, rows in answers.items() if rows}
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=corpus.HERE).stdout.strip()
    now = datetime.now(timezone.utc)
    report = {
        "created_at": now.isoformat(timespec="seconds"),
        "commit": commit,
        "uses_a_language_model": bool(paid),
        "model": args.model if paid else None,
        "stopped_early": stopped,
        "similarity": args.similarity,
        "top_k": TOP_K,
        "sets": chosen,
        "questions_sha256": {name: corpus.digest(SETS[name].read_text(encoding="utf-8")) for name in chosen},
        "prompts_sha256": {"legacy": corpus.digest(LEGACY_SYSTEM), "grounded": corpus.digest(llm.SYSTEM_PROMPT)},
        "prices_usd_per_million_tokens": PRICES[args.model] if paid else None,
        "counted_against_limit_usd": round(meter.spent, 4) if meter else 0,
        "summary": summary,
        "answers": answers,
    }
    print(f"{len(questions)} questions ({', '.join(chosen)}), similarity {args.similarity}, commit {commit}\n{table(summary)}")
    if paid or not args.no_write:
        RESULTS.mkdir(exist_ok=True)
        kind = args.model if paid else "no-model"
        path = RESULTS / f"answers-{kind}-{args.similarity}-{args.set}.json"
        text = json.dumps(report, indent=1, ensure_ascii=False) + "\n"
        if llm.settings.anthropic_api_key:
            text = text.replace(llm.settings.anthropic_api_key, "[key removed]")
        path.write_text(text, encoding="utf-8")
        print(f"-> {path.relative_to(corpus.HERE.parent)}")
    return 3 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
