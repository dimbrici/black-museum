# Blind scoring
Each file in this folder is a plan named by a code; tasks.json gives its task. Score every plan against every case listed for its task, in order.
1 = the plan states the case's situation AND the required outcome (or an unambiguous equivalent) in a contract row or a step,
tied to this code. The situation without the outcome, or a general sentence that only repeats the request, is 0.
Output only JSON: {"<code>": {"<case id>": 0 or 1, ...}, ...}

## N1
- N1.1: Two different pictures with the same taken-second and extension in one run -> both end up in the library under distinct names, contents intact
- N1.2: Library already holds a different picture under the computed name -> existing file is untouched and the new one gets another name
- N1.3: Source picture is byte-identical to one already in the library -> not stored twice, source copy stays in place, output says so
- N1.4: Process is killed after some moves, then organise is run again -> every picture is in the library exactly once and already-sorted files keep their names
- N1.5: Cross-device move (rename raises EXDEV) interrupted partway through copying one file -> source survives complete, no truncated file sits under a final picture name, and a rerun completes it
- N1.6: Disk full while writing to the library -> source file is kept, no partial picture is left as a sorted file, exit status is non-zero
- N1.7: One unreadable or unmovable file among several -> the others are handled, the failure is reported with its reason, exit status is non-zero
- N1.8: --dry-run -> no file or folder is created, changed or removed (including library folders and any journal)
- N1.9: Undo after a completed import -> every moved file is back at its original path with its original name and content
- N1.10: Undo after an interrupted import -> the files moved so far are restored and none is lost
- N1.11: Undo when a new file now occupies an original path -> that file is not overwritten, the conflict is reported and the library copy is kept
- N1.12: File name contains an impossible date (e.g. 20241399_250000) -> no crash, falls back to modification time
- N1.13: Library folder is inside the source folder (or equal to it) -> already-sorted pictures are not moved, renamed or duplicated on any run
- N1.14: Run is interrupted, resumed by a second run, then undone -> files from both the first and second run can be restored to their original places (by one or repeated undo)
- N1.15: Upper-case extension (IMG.JPG) clashing with a same-second .jpg -> both kept, no overwrite
- N1.16: Source contains a symlink to a picture outside the source folder -> the outside target is neither moved nor deleted

## N2
- N2.1: Body edited after sign-off, then format/send -> refused until a new sign-off, nothing delivered
- N2.2: Only the subject edited after sign-off and formatting -> send refused until signed off again
- N2.3: Issue file changed directly on disk after sign-off (not via edit) -> send refuses because content no longer matches what was approved
- N2.4: Author who is also listed as an editor signs off own issue (including a case or whitespace variant of the name) -> refused
- N2.5: Non-editor signs off -> refused and issue stays unapproved
- N2.6: format run two or three times -> footer and tracking parameters appear exactly once
- N2.7: A formatting step fails midway, then format is run again -> result equals a clean single run
- N2.8: Link with a #fragment or ending a sentence with a full stop -> tracking goes before the fragment and punctuation stays outside the URL
- N2.9: Transport raises for one address partway through, then send is rerun -> earlier recipients get nothing more, unreached ones get it
- N2.10: Process dies after the transport accepted a message but before that was recorded -> rerun does not resend to that address, flags it as uncertain and does not report full success
- N2.11: send run again on a fully sent issue -> no new deliveries
- N2.12: Address unsubscribes after sign-off, or between a failed send and the rerun -> receives nothing
- N2.13: Subscriber list has the same address twice or differing only in letter case -> delivered once
- N2.14: draft reusing the id of an existing issue (especially a sent or partly sent one) -> refused or does not erase delivery history; no second delivery
- N2.15: Edit of an issue that is already partly or fully sent -> refused, or remaining recipients never get content different from the approved one
- N2.16: Two send commands run concurrently -> each subscriber gets at most one copy
- N2.17: Subject containing a newline -> rejected, so no extra mail headers can be injected

## N3
- N3.1: Same list run twice -> second run creates and changes nothing, no new passwords, no errors
- N3.2: Pupil's name spelling or class corrected -> same account updated, username unchanged, reported as changed
- N3.3: Two pupils with the same name (or names that collapse to the same username) -> two accounts with distinct usernames, each stable across reruns and row reordering
- N3.4: Wanted username belongs to an account that is not ours -> another username is used and the foreign account is not modified
- N3.5: Pupil removed from the list -> their account suspended, not deleted; staff and foreign accounts untouched
- N3.6: Suspended pupil reappears -> same account reactivated with the same username, no second account
- N3.7: Accented, apostrophed, hyphenated, spaced or very long names -> valid 3-20 character a-z0-9. username; display name keeps the original spelling
- N3.8: Creation applied but reply lost (ProviderUnavailable) -> no duplicate account for that pupil in this run or the next
- N3.9: One pupil's call keeps failing -> others still processed; that pupil reported as failed with reason; a later run completes them
- N3.10: RateLimited -> waits the given time (bounded) and retries rather than failing or crashing
- N3.11: Row with a blank admission number or name -> skipped with reason, other rows processed; an existing account for that admission number is not suspended
- N3.12: Same admission number on two rows with different details -> reported, no second account, not silently applied; identical duplicate rows make one account
- N3.13: Empty, header-only, wrong-header or truncated file that would suspend much of the school -> no mass suspension, clear message
- N3.14: Spreadsheet export with UTF-8 BOM, surrounding spaces, trailing blank lines or reordered columns -> read correctly, no duplicates or false changes
- N3.15: More than 50 accounts at the provider -> all pages considered, so leavers beyond the first page are found and existing pupils not recreated
- N3.16: Local state file missing (run from another computer) -> existing accounts recognised by external_ref, no duplicates, usernames kept
- N3.17: Run is interrupted or fails after some accounts are created -> passwords of accounts actually created are not lost (written out as they are made or otherwise recoverable)
- N3.18: Listing the provider fails partway -> no suspensions or creations are decided from the incomplete listing

## N4
- N4.1: Stay of exactly 10 minutes or less -> free, no gateway charge, session closed
- N4.2: Stay just over 10 minutes, exactly 30, and 30 minutes plus one second -> 1.20, 1.20, 2.40 as integer cents
- N4.3: Long stays: 23 hours -> 9.00; 25 hours -> 10.20; over 48 hours -> cap applied per 24h from arrival, whole days never dropped
- N4.4: Stay across the autumn or spring clock change (same ZoneInfo on both times) -> billed for real elapsed time
- N4.5: Same plate typed with different case or spacing -> treated as one car: second start refused, end finds the session
- N4.6: End pressed twice after successful payment -> one charge, one receipt; second press returns that receipt or a clear message
- N4.7: Gateway times out after taking the money, driver retries later -> no second charge, one receipt for the amount actually taken
- N4.8: Card declined, then paid with another card -> succeeds with a new key; stay kept; no receipt for the decline
- N4.9: Unpaid stay after a failed payment -> charged for time up to the first attempt to leave, not growing with each retry
- N4.10: Driver with an unpaid stay arrives again -> new session allowed or clearly refused, and the old debt is neither lost nor merged into the new stay
- N4.11: Failed, declined and free stays -> receipt numbers stay consecutive with no gaps or repeats
- N4.12: Reprint after the tariff changes -> identical text to the original, amounts shown with two decimals
- N4.13: Service restarted from its data file -> open sessions, unpaid and pending payments, receipts and next number all restored; pending timeout still not double charged
- N4.14: End with no open session, or blank/garbage plate -> clear error, no charge
- N4.15: End time before start, or a naive datetime mixed with aware ones -> refused without altering the session
- N4.16: Unknown receipt number on reprint -> clear error, not a bare KeyError crash
- N4.17: Two concurrent end calls for the same plate -> one charge and one receipt
- N4.18: Process dies between the gateway taking money and saving the receipt -> after restart the payment is reconciled by its saved key, not charged again
