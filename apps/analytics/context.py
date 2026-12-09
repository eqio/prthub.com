import contextvars

# (session_id, user_id) of the request being handled, so model signals can attribute record changes.
current = contextvars.ContextVar("prthub_analytics", default=None)
