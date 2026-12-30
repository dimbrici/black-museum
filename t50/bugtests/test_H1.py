# b8
import pytest
from shipdesk.ratelimit import RateLimited, RateLimiter

class Clock:
    now = 0.0
    def __call__(self):
        return self.now

@pytest.mark.parametrize("seen_by", ["read", "refusal"])
def test_b8_clock_backwards_loses_no_tokens(seen_by):
    c = Clock()
    l = RateLimiter(10.0, 1.0, clock=c)
    l.acquire("k", 10)
    c.now = 5.0
    if seen_by == "read":
        assert l.tokens("k") == 5.0
    else:
        with pytest.raises(RateLimited):
            l.acquire("k", 6)
    c.now = 4.0
    assert l.tokens("k") == 5.0
