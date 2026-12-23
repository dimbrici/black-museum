shutdown busy-polls the pool state with sleep, although workers already notify the condition variable on every change.
Wait on self._cv until the queue is empty and no task is running.
