# stockroom

Inventory reservations for a small shop (standard library only).

* `Inventory` (`stockroom/inventory.py`): receive stock, hold it for a customer,
  confirm or cancel the hold.
* `Store` (`stockroom/store.py`): persistence, one JSON file.
* `replay_file` (`stockroom/replay.py`): apply a CSV export of events.
* `reports` and `audit`: read-only views used by the back office.

For every sku, `available + held + sold == received` at all times.

```
python -m stockroom.cli STORE.json replay events.csv
python -m stockroom.cli STORE.json stock
python -m stockroom.cli STORE.json audit
```
