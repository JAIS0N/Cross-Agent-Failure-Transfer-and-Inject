"""Step C analysis: the exact sign-flip test against brute force."""
import json
import itertools
import random
from fractions import Fraction

from pfti.eval.stepC_analyze import exact_signflip_p


def brute(vals):
    obs = abs(sum(vals))
    n = 0
    for signs in itertools.product((1, -1), repeat=len(vals)):
        if abs(sum(s * v for s, v in zip(signs, vals))) >= obs:
            n += 1
    return n / 2 ** len(vals)


def test_exact_matches_brute_force():
    rng = random.Random(1)
    for _ in range(30):
        k = rng.randint(1, 12)
        vals = [Fraction(rng.randint(-9, 9), 9) for _ in range(k)]
        assert abs(exact_signflip_p(vals) - brute(vals)) < 1e-12


def test_extremes():
    assert exact_signflip_p([Fraction(0)] * 5) == 1.0
    assert exact_signflip_p([Fraction(1)] * 10) == 2 / 2 ** 10


def test_side_comparison_is_separate_and_labelled(tmp_path):
    from pfti.eval.stepC_analyze import full_report
    def write(d, rows):
        d.mkdir()
        (d / "results.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    st = {"obstacle": "full_volume", "error_source": "environment", "cost": "low"}
    main = [dict(model="m", mode=md, scenario=f"T{i}", seed=11, success=False, stratum=st,
                 held_tp=0, held_fp=0, missed=0) for md in ("off", "pfti4") for i in range(2)]
    side = [dict(model="m", mode="pfti4_vol", scenario=f"T{i}", seed=11, success=True,
                 stratum=st, held_tp=1, held_fp=0, missed=0) for i in range(2)]
    write(tmp_path / "main", main)
    write(tmp_path / "side", side)
    text = full_report([tmp_path / "main"], [tmp_path / "side"])
    main_part, side_part = text.split("## Exploratory side comparison")
    assert "v2 corrected" not in main_part.split("## Descriptive")[0]   # never in H1/H2
    assert "cannot replace the main result" in side_part
    assert "| v2 corrected | 2/2 | 2 |" in side_part
