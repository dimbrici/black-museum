# b5 b6 b7
import pytest
from payouts import Batch, Item, Runner
from payouts.gateway import Gateway, GatewayUnavailable
from payouts.report import summary

class Crash(BaseException):
    pass

def world(tmp_path):
    g = Gateway(lambda: 0)
    return g, lambda b: Runner(g, tmp_path, lambda: 0, lambda s: None).run(b)

A, B = Item("a", "DEA", 100, "a@x.de"), Item("b", "DEB", 200, "b@x.de")

def crash_after(g, name, monkeypatch, run):
    with monkeypatch.context() as m:
        real = getattr(g, name)
        def die(*a, **k):
            out = real(*a, **k)
            if a[3 if name == "pay" else 2].endswith("b"):
                raise Crash
            return out
        m.setattr(g, name, die)
        with pytest.raises(Crash):
            run(Batch("march", [A, B]))

@pytest.mark.parametrize("call", ["pay", "send_receipt"])
def test_b5_lost_record_of_a_removed_row_is_in_the_summary(tmp_path, monkeypatch, call):
    g, run = world(tmp_path)
    crash_after(g, call, monkeypatch, run)
    run(Batch("march", [A]))
    got = summary(tmp_path, "march")
    assert (got["payments"], got["receipts"]) == (len(g.payments), len(g.receipts))

@pytest.mark.parametrize("name", ["find_payments", "find_receipts"])
def test_b6_failing_lookup_is_pending_and_the_run_goes_on(tmp_path, monkeypatch, name):
    g, run = world(tmp_path)
    real = getattr(g, name)
    def down(reference, *a, **k):
        if reference.endswith("a"):
            raise GatewayUnavailable("x")
        return real(reference, *a, **k)
    monkeypatch.setattr(g, name, down)
    assert run(Batch("march", [A, B])) == {"a": "pending", "b": "done"}

def test_b7_receipt_before_a_crash_then_edited(tmp_path, monkeypatch):
    g, run = world(tmp_path)
    one = Item("s", "DE1", 100, "x@e")
    with monkeypatch.context() as m:
        real = g.send_receipt
        def die(*a, **k):
            real(*a, **k)
            raise Crash
        m.setattr(g, "send_receipt", die)
        with pytest.raises(Crash):
            run(Batch("march", [one]))
    assert run(Batch("march", [Item("s", "DE9", 100, "x@e")])) == {"s": "conflict"}
    assert len(g.receipts) == 1 and summary(tmp_path, "march")["receipts"] == 1
