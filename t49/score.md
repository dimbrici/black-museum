# Blind scoring for T49
Each file in blind/ is a plan, named by a code. Its task is in blind/tasks.json. The task's six hard cases are in cases/<task>.md.
For each plan and each of the six cases give 1 or 0. 1 = the plan states the case's situation AND the required outcome ("Must"),
or an unambiguous equivalent, in a contract row or a step. The situation without the outcome, or a general sentence copied
from the task, is 0.
Output only JSON: {"<code>": [0,1,0,0,1,0], ...} in the order of the cases.
