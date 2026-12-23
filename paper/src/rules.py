"""Independent switches for the comparisons in Tables 5, 7 and 8."""

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Rule:
    weighted: bool = True
    history: str = "mask"  # mask, none or all
    cap: bool = True
    budget: bool = False
    reserve: bool = False
    short: str = "off"  # off, reservation or all cold starts
    guard: bool = False
    aging_s: int = 0


RULES = {
    "H0-SRPT": Rule(weighted=False, history="none"),
    "H1": Rule(weighted=False),
    "H100": Rule(weighted=False, history="all"),
    "A1": Rule(cap=False),
    "A2": Rule(),
    "A3": Rule(budget=True),
    "A4": Rule(reserve=True),
    "A5": Rule(reserve=True, short="reservation"),
    "A6": Rule(reserve=True, short="reservation", guard=True),
    "A7": Rule(budget=True, reserve=True),
    "A8": Rule(budget=True, reserve=True, short="reservation"),
    "A9": Rule(budget=True, reserve=True, short="reservation", guard=True),
    "B1": Rule(weighted=False, history="none", short="all", guard=True),
    "B2": Rule(weighted=False, short="all", guard=True),
    "B3": Rule(short="all", guard=True),
    "B4": Rule(budget=True, reserve=True, short="all", guard=True),
    "B5": Rule(reserve=True, short="all", guard=True),
}
for minutes in (30, 60, 120):
    RULES[f"B6-{minutes}"] = Rule(aging_s=60 * minutes)
    RULES[f"B7-{minutes}"] = Rule(short="all", guard=True, aging_s=60 * minutes)
for name, arm in (("H0", "H0-SRPT"), ("FP", "A2"), ("LP-Orig", "A3"), ("LP-Full", "A9")):
    RULES[name] = RULES[arm]

# Cross the hard budget with removal of the ordinary contention cap.
for i, arm in enumerate(("A3", "A6", "A9", "B5", "B4"), 1):
    RULES[f"X{i}"] = replace(RULES[arm], cap=False)
