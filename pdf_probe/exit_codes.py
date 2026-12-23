"""The CLI's exit codes (D-008), in one place.

`--help`, the README and the wiki's Exit-Codes page all state these, and
`nox -s consistency` checks that they agree with this module.
"""

EXIT_OK = 0
# Findings at or above the fail threshold; reserved until detection lands (P002).
EXIT_FINDINGS = 1
EXIT_USAGE = 2
EXIT_NOT_ANALYSED = 3
