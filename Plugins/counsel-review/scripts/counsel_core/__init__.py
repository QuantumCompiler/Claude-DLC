"""counsel-review's helper: everything precise the review needs, with no model calls."""

LEVELS = ('critical', 'medium', 'low')
LEVEL_RANK = {name: i for i, name in enumerate(LEVELS)}
LEVEL_LABEL = {'critical': 'Critical', 'medium': 'Medium', 'low': 'Low'}
LEVEL_ICON = {'critical': '🔴', 'medium': '🟠', 'low': '🟡'}
MODES = ('self', 'peer')
OUTPUTS = ('session', 'md', 'pr')
