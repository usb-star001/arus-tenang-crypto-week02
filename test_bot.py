"""Unit tests: brakes, flatten decision, tagging, parsing, slicing. Run: python3 test_bot.py"""
import re
from datetime import datetime, timezone

from bot import BANK, STOP, decide, fnum, slice_notional, tag, target_gross

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
DEADLINE = datetime(2027, 1, 4, 21, 0, tzinfo=timezone.utc)

def check(name, cond):
    assert cond, name
    print("ok", name)

# tagging
check("tag format", re.fullmatch(r"mf1\.[0-9a-f]{8}\.\d+", tag("abcd1234", 42)))
# parsing venue decimal strings (the abs(str) failure class)
check("fnum str", fnum("-1234.5") == -1234.5)
check("fnum bad", fnum("nope", 7.0) == 7.0 and fnum(None) == 0.0)
# brakes
check("stop", decide(-STOP - 0.001, 0.0, 98000, 100000, False, NOW, True) == "flatten_halt_day")
check("bank", decide(BANK + 0.001, BANK, 102600, 102600, False, NOW, True) == "flatten_halt_day")
check("trail", decide(0.013, 0.021, 101300, 102100, False, NOW, True) == "flatten_halt_day")
check("hold in bracket", decide(0.01, 0.015, 101000, 101500, False, NOW, True) == "hold")
check("halted flat stays flat", decide(0.03, 0.03, 103000, 103000, True, NOW, False) == "hold")
check("halted with pos flattens", decide(0.0, 0.0, 100000, 100000, True, NOW, True) == "flatten_halt_day")
check("dd brake", decide(-0.01, 0.0, 93000, 100000, False, NOW, True) == "flatten_halt_24h")
check("deadline flatten", decide(0.01, 0.01, 101000, 101000, False, DEADLINE, True) == "flatten_deadline")
check("enter when flat", decide(0.0, 0.0, 100000, 100000, False, NOW, False) == "enter")
# sizing
check("slice capped 24%", slice_notional(100000, 0, 3.2) == 24000)
check("slice remainder", abs(slice_notional(100000, 300000, 3.2) - 20000) < 1e-9)
check("slice done", slice_notional(100000, 318000, 3.2) == 0.0)
check("profit lock gross", target_gross(108000, 3.2) == 1.2)
check("normal gross", target_gross(100000, 3.2) == 3.2)
check("adapted cap", target_gross(100000, 2.0) == 2.0)
check("dust slice skipped", slice_notional(1000, 3150, 3.2) == 0.0)
check("bad equity slice", slice_notional(0, 0, 3.2) == 0.0)
print("all tests passed")
