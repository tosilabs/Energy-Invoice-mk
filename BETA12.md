# Beta 12 — Home/EV daily-history recovery only

Grid billing, its configuration and migrations are unchanged. The dashboard is unchanged.

Home/EV continues to prefer verified Utility Meter last_period values and monotonic hourly states. If an affected day cannot be reconstructed this way, the fallback uses Home Assistant Recorder's reset-adjusted hourly sum, only for a currently verified daily total_increasing Utility Meter. The opening and closing midnight buckets and every intermediate hourly sum must exist and be nondecreasing. These recovered readings are marked estimates in consumer_breakdown.history_estimated and history_source. Today is added once from the live daily state. Existing allocation checks still reject consumers exceeding Grid consumption. A genuine erroneous reset or corrupted Recorder statistic can still affect estimates; missing/invalid history is not filled with zero. No old statistics or archive records are deleted.

No new helpers, entities or dashboard configuration. Test in the real installation after upgrading.
