"""CLI для CI: python -m loghub.alerting.validate rules/"""

import sys

from pydantic import ValidationError

from .rules import load_rules

if __name__ == "__main__":
    try:
        rules = load_rules(sys.argv[1] if len(sys.argv) > 1 else "rules")
    except (ValueError, ValidationError) as exc:
        print(f"ПОМИЛКА: {exc}")
        sys.exit(1)
    for r in rules:
        print(f"OK  {r.id:<28} {r.query()}")
    print(f"Правил: {len(rules)}")
