herdr 0.9.1 CLI output, unedited except user and host in terminal titles (USER@HOST). Captured 2026-12-15 from a throwaway
named session (headless server), so no real tabs or panes were involved.
All four commands print JSON by default; no extra flag.

Setup:
  herdr --session bm-fixtures-tmp server &
  herdr --session bm-fixtures-tmp workspace create --cwd /private/tmp --label bm-fixtures --no-focus
  herdr --session bm-fixtures-tmp pane rename w1:p1 worker-a
  herdr --session bm-fixtures-tmp tab create --workspace w1 --cwd /private/tmp --no-focus
  # Synthetic agent: no real agent process ran in the pane.
  herdr --session bm-fixtures-tmp pane report-agent w1:p1 --source fixture --agent pi --state idle

Captures:
  herdr --session bm-fixtures-tmp tab list        > tab-list.json
  herdr --session bm-fixtures-tmp pane list       > pane-list.json
  herdr --session bm-fixtures-tmp pane get w1:p1  > pane-get.json
  herdr --session bm-fixtures-tmp agent list      > agent-list.json

Teardown:
  herdr session stop bm-fixtures-tmp
  herdr session delete bm-fixtures-tmp
