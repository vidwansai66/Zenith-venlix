"""Ask one or more questions using the offline 6-gate RAG Assistant.

Usage (from FULL_CODE/):
    python -m scripts.ask "3rd ANC kab hota hai?" "baby ko jhatke aa rahe hai" [--no-llm]
"""

import sys

from ai.pipeline import Assistant


def main() -> int:
    args = sys.argv[1:]
    use_llm = "--no-llm" not in args
    questions = [a for a in args if a != "--no-llm"]
    if not questions:
        print("Pass at least one question.")
        return 1
    bot = Assistant(use_llm=use_llm)
    for q in questions:
        r = bot.ask(q)
        print(f"[{r['category']} | urgency={r['urgency']}] cite={r['source_ids']} {r['latency_ms']} ms")
        print(f"  {r['answer']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
