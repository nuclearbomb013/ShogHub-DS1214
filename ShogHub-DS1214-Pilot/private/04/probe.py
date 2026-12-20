from retry import retryable
assert retryable(429,'quota') is False
