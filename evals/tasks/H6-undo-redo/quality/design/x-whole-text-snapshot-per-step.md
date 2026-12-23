Every undo step stores two full copies of the document, so an editor with 100 steps holds up to 200 copies of a large file for one-character edits.
Store only the changed range (start, removed, inserted) for each edit and replay it.
