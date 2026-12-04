"""Canonical call-result classifications shared by Python consumers.

Raw ``result_code`` values are never rewritten.  These sets only define the
derived semantic used by metrics and alerts.
"""

ANSWERED_RESULTS = frozenset({"ANSWERED"})
# Backward-compatible business definition used by the existing aggregate.
CONNECTED_RESULTS = frozenset({"ANSWERED", "CALLBACK_REQUESTED", "NOT_INTERESTED"})
NON_CONNECTED_RESULTS = frozenset({"BUSY", "NO_ANSWER", "VOICEMAIL"})
BUSINESS_FAILURE_RESULTS = frozenset({"BUSY", "NO_ANSWER", "VOICEMAIL", "WRONG_NUMBER"})
TECHNICAL_FAILURE_RESULTS = frozenset({
    "503_CONGESTION",
    "500_SERVER_ERROR",
    "504_GATEWAY_TIMEOUT",
    "429_TOO_MANY_REQUESTS",
    "408_REQUEST_TIMEOUT",
})
SYSTEM_ERROR_RESULTS = TECHNICAL_FAILURE_RESULTS
TRAFFIC_INDICATOR_RESULTS = frozenset({"DROP_TRAFFIC"})
KNOWN_RESULT_CODES = (
    ANSWERED_RESULTS | CONNECTED_RESULTS | NON_CONNECTED_RESULTS |
    BUSINESS_FAILURE_RESULTS | TECHNICAL_FAILURE_RESULTS |
    TRAFFIC_INDICATOR_RESULTS
)


def is_connected(result_code: str | None) -> bool:
    return result_code in CONNECTED_RESULTS


def is_answered(result_code: str | None) -> bool:
    return result_code in ANSWERED_RESULTS


def is_technical_failure(result_code: str | None) -> bool:
    return result_code in TECHNICAL_FAILURE_RESULTS


def is_business_failure(result_code: str | None) -> bool:
    return result_code in BUSINESS_FAILURE_RESULTS


def is_traffic_indicator(result_code: str | None) -> bool:
    return result_code in TRAFFIC_INDICATOR_RESULTS


def is_unknown_result(result_code: str | None) -> bool:
    return bool(result_code) and result_code not in KNOWN_RESULT_CODES
