"""Every matching weight and threshold, in one place.

Scores are on a 0-100 scale. They are *heuristic* scores that rank evidence;
they are NOT calibrated probabilities. Do not change these values to hit an
expected match count; propose changes with evidence first.
"""

# Signal weights (sum to 100).
WEIGHTS: dict[str, int] = {
    "participant": 35,  # same named external person in both systems
    "time": 30,         # meetings are defined by when they happen
    "title": 15,        # free text, worded differently: supporting only
    "owner": 10,        # the same few owners appear on most meetings
    "location": 10,     # free text, mixed specificity, often missing
}
TOTAL_WEIGHT = sum(WEIGHTS.values())

# Score bands (half-open, non-overlapping):
#   high: score >= 85 | medium: 70 <= score < 85 | possible: 45 <= score < 70 | below: score < 45
HIGH_SCORE = 85.0
MEDIUM_SCORE = 70.0   # also the minimum score for automatic matching
POSSIBLE_SCORE = 45.0  # minimum score for a same-date "meaningful candidate"

MIN_COVERAGE = 60.0   # % of total weight that must be available for automatic matching
MIN_MARGIN = 10.0     # best candidate must beat the runner-up by at least this many points

# Time proximity: (max gap in minutes, inclusive) -> signal value. Gaps above the
# last bound score 0 and block automatic matching.
TIME_BUCKETS: tuple[tuple[float, float], ...] = (
    (5, 1.0), (15, 0.9), (30, 0.75), (60, 0.5), (180, 0.25),
)
MAX_AUTO_MATCH_GAP_MINUTES = 180.0
STRICT_GAP_MINUTES = 15.0        # internal / multi-party / unknown-identity records
LINK_GAP_MINUTES_NO_CLIENT = 60.0  # link rule for records without a client identity

STRONG_TITLE = 0.80     # title value treated as strong supporting evidence
STRONG_LOCATION = 0.80  # location value treated as strong (exact or containment)

# CRM-classified *internal* meetings also need this minimum title similarity for
# AUTOMATIC matching. Weaker titles may still form possible-match links when the
# existing link rules pass. Heuristic only — not statistically calibrated. Does
# not apply to client or multi-party records, nor to CRM records whose
# classification is unknown.
INTERNAL_AUTO_MATCH_MIN_TITLE = 0.50


# Location signal values.
LOCATION_EXACT = 1.0
LOCATION_CONTAINED = 0.8
LOCATION_SIMILAR = 0.6
LOCATION_SIMILAR_MIN_RATIO = 80.0  # RapidFuzz token_set_ratio
LOCATION_MODALITY_ONLY = 0.5

# Participant signal values.
PARTICIPANT_FULL_NAME = 1.0
PARTICIPANT_COMPANY_DOMAIN = 0.5  # weak and unverified: never enough on its own

# Company <-> email-domain hint: company words this short or this generic are ignored.
COMPANY_TOKEN_MIN_LENGTH = 4
GENERIC_COMPANY_WORDS = frozenset({
    "the", "and", "group", "capital", "partners", "holdings", "advisors", "advisory",
    "investments", "investment", "investors", "ventures", "wealth", "fund", "funds",
    "management", "global", "international", "company", "corporation", "institutional",
    "inc", "llc", "ltd", "corp",
})
