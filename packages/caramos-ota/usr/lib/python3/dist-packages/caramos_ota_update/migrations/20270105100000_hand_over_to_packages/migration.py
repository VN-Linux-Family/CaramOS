"""The handover: a computer of CaramOS 1.x gets the CaramOS packages, which look after it from then on (design 4.5).

All of it is in caramos_ota_update/handover_step.py; caramos_ota/handover.py says what holds it up. A test keeps the
number from going out before its release (tests/test_handover.py, test_the_number).
"""

from __future__ import annotations

from caramos_ota_update import handover_step
from caramos_ota_update.context import MigrationContext

DESCRIPTION = "CaramOS moves to packages"
# The release that first brings this step, and the row of the rollout that lets a computer go. A handover that was
# stopped at 0% is fixed under a new number, that of the fix. A hotfix for something else never changes it. It is read
# without running this file (handover.release_of_step, tools/release/rollout_row.py): keep it a plain string.
HANDOVER_RELEASE = "1.7.0.2"


def run(context: MigrationContext) -> None:
    handover_step.run(context, HANDOVER_RELEASE)
