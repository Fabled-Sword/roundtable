"""Deferred work: one durable queue, several kinds of job.

`queue.py` owns everything about being a job — claiming, backing off, giving up
visibly. The handlers live with the subject they are about (`links/backfill.py`
unfurls, `media/` will transcode) and register themselves here.
"""
