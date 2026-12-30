# payouts

Pays a batch of suppliers and emails each one a receipt.

    python -m payouts.cli run march.csv --state-dir state/
    python -m payouts.cli summary march --state-dir state/

The batch file has the columns `id,account,amount,email`; the file name without
`.csv` is the batch id. Operations fix mistakes by editing the file and running
it again.
