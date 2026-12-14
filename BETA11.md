# Beta 11 — targeted Grid recovery hotfix

Beta 10 attempted migration only at startup. Beta 11 retries the exact known Daily Grid selection every two minutes if the original cumulative pair is not ready. The original meters must be total_increasing, have valid nondecreasing readings, and must not have a reported reset within the existing period. Opening readings come only from a verified earlier invoice of the same original pair and period, Recorder midnight boundaries, or earlier valid invoice states in Recorder. The verified openings are persisted for the reload; no zero substitution or subtraction from an unverified stale invoice. The active dates, tariffs, consumer configuration and historical archives are retained.

If no trustworthy opening can be located, billing remains needs_attention. The bill exposes grid_migration_status and consumer entity configuration even when Grid is invalid. No dashboard changes or new entities; use the Beta 10 dashboard. Home/EV remain optional. Old graph samples are not rewritten.

Regression tests added. Live Recorder data and full HA runtime must still be verified.
