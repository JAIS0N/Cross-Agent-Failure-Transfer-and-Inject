"""Step C analysis: the exact sign-flip test against brute force."""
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
