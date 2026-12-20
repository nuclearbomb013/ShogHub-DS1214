def retryable(status, kind):
    return status == 429 or status == 503
