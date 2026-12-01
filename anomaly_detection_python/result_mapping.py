"""Canonical call-result classifications shared by Python consumers."""

CONNECTED_RESULTS = frozenset({"ANSWERED", "CALLBACK_REQUESTED", "NOT_INTERESTED"})
TECHNICAL_FAILURE_RESULTS = frozenset({
    "503_CONGESTION",
    "500_SERVER_ERROR",
    "504_GATEWAY_TIMEOUT",
    "429_TOO_MANY_REQUESTS",
    "408_REQUEST_TIMEOUT",
})


def is_connected(result_code: str | None) -> bool:
    return result_code in CONNECTED_RESULTS


def is_technical_failure(result_code: str | None) -> bool:
    return result_code in TECHNICAL_FAILURE_RESULTS
