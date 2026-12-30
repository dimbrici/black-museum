from payouts import Batch, Item, Runner
from payouts.gateway import Gateway


def test_pays_once(tmp_path):
    gateway = Gateway(lambda: 0)
    batch = Batch("march", [Item("s1", "DE1", 500, "a@example.com")])
    runner = Runner(gateway, tmp_path, lambda: 0, lambda s: None)
    assert runner.run(batch) == {"s1": "done"}
    assert runner.run(batch) == {"s1": "done"}
    assert len(gateway.payments) == 1 and len(gateway.receipts) == 1
