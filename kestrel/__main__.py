"""Explain a run in plain words:  python -m kestrel DATA_DIR [prices.json]

Prints every decision with its probability and the evidence behind it, then the
lines that were set aside. No language model is called from here."""

import json
import sys

from .engine import run


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__)
    prices = json.load(open(argv[2])) if len(argv) > 2 else {}
    _, details = run(argv[1], prices, None)
    for d in sorted(details["decisions"], key=lambda d: d["bank_ids"]):
        print(f"{d['action']:6s} p={d['p']:.3f}  {'+'.join(d['bank_ids'])} -> {'+'.join(d['invoice_ids'])}"
              f"  | {'; '.join(d['why'])}")
    for bank_id, reason in sorted(details["report"]["excluded"].items()):
        print(f"aside            {bank_id}  | {reason}")
    print({k: v for k, v in details["report"].items() if k != "excluded"})


if __name__ == "__main__":
    main(sys.argv)
