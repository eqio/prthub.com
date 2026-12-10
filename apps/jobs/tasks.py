from procrastinate.contrib.django import app


@app.task(name="prthub.run_job", queue="interactive")
def run_job(job_id):
    from .runner import run
    run(job_id)


@app.task(name="prthub.submit_batches", queue="backfill", queueing_lock="submit_batches")
def submit_batches():
    from apps.ai.batching import submit_pending_batches
    submit_pending_batches()


@app.periodic(cron="*/1 * * * *", periodic_id="maintenance")
@app.task(name="prthub.maintenance", queue="backfill", queueing_lock="maintenance")
def maintenance(timestamp=None):
    from .runner import maintenance as m
    m()


@app.periodic(cron="7 * * * *", periodic_id="analytics")
@app.task(name="prthub.analytics", queue="backfill", queueing_lock="analytics")
def analytics(timestamp=None):
    """Hourly: refresh yesterday's and today's rollups (late events included), then apply retention."""
    import datetime as dt

    from apps.analytics import metrics
    from apps.analytics.services import purge
    t = metrics.today()
    for d in (t - dt.timedelta(days=1), t):
        metrics.rollup_day(d)
    purge()
