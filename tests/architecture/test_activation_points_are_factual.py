"""`governance.md` §9.3 must state the activation points that were observed.

This is the **reversion test** cited by G1 claim 0001, under
`docs/g1/`.
Ruling G1's demonstration standard requires a change to be *"observed to fail on
the input it newly catches"*; for a correction of fact the analogue is a test
that fails when the correction is reverted. This is that test.

It asserts **positively**, on text read from `governance.md` rather than from
this module's own source. Both halves of that matter:

* Positively, because reverting the correction removes ``M12.A`` and ``P8.1c``
  from §9.3 — so an assertion that they are present fails on revert, which is
  exactly the trigger the claim promises.
* From the constitution, because ``CLAUDE.md``'s gotchas record that a test
  whose assertion string contains the token it asserts absent cannot pass. This
  module names ``P12.6`` and ``P7.1`` in prose below; reading `governance.md`
  keeps that harmless.

The measurements behind the correction
--------------------------------------

**The anti-deployment guard** activated at **M12.A U3**, not P12.6. Its
``candidate_count()`` went from 0 to 63 when M12.A U2 put the first real code in
the learning plane, and the guard was then observed FAILING on a fixture whose
learning-plane module calls ``set_registered_model_alias`` and PASSING on the
real tree. P12.4 U2 strengthened that evidence further: the probe now copies the
shipped ``qrp/ml/registry/client.py`` rather than a hand-written fixture.

**The no-order-bypasses-Risk guard** activated at **P8.1c**, not P7.1. Its scope
is ``live | paper | backtesting | execution``, and ``qrp/backtesting/execution.py``
was the first ``ExecutionPort``-referencing module inside it.

Both are recorded in ``CLAUDE.md``'s enforcement list, which is where they were
reported for three milestones while §9.3 could not be edited.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

CONSTITUTION: Final = REPO_ROOT / "governance.md"

#: §9.3 and nothing else. Scoped so a milestone name appearing elsewhere in the
#: document cannot satisfy an assertion about this section.
_SECTION_9_3: Final = re.compile(r"^### 9\.3 .*?$(.*?)^---", re.MULTILINE | re.DOTALL)


def section() -> str:
    """Return the text of `governance.md` §9.3.

    Returns:
        The section body.

    Raises:
        AssertionError: If the section cannot be located, which would make every
            assertion below vacuous.
    """
    match = _SECTION_9_3.search(CONSTITUTION.read_text(encoding="utf-8"))
    assert match is not None, (
        "governance.md 9.3 could not be located. Every assertion in this module "
        "reads that section, so a failure to find it would make them all pass "
        "over an empty string -- the vacuity governance.md 8.1 names."
    )
    return match.group(1)


def test_the_section_is_not_empty() -> None:
    """The non-vacuity control. A scan over nothing proves nothing."""
    body = section()

    assert len(body.strip()) > 100, (
        f"governance.md 9.3 is {len(body.strip())} characters. If the section "
        f"has been restructured, repoint this test rather than deleting it."
    )
    assert "anti-deployment" in body
    assert "no-order-bypasses-Risk" in body


def test_the_anti_deployment_guard_activation_is_stated_as_measured() -> None:
    """It activated at M12.A U3, and §9.3 must say so."""
    body = section()

    assert "M12.A" in body, (
        "governance.md 9.3 no longer states that the anti-deployment guard "
        "activated at M12.A. The guard's candidate_count() went from 0 to 63 at "
        "M12.A U2, and the guard was observed failing on a planted learning-plane "
        "alias write and passing on the real tree; the skip was removed at U3. "
        "This test is the reversion trigger for G1 claim 0001 -- if the "
        "correction has been reverted, restore it rather than deleting this."
    )


def test_the_no_order_guard_activation_is_stated_as_measured() -> None:
    """It activated at P8.1c, and §9.3 must say so."""
    body = section()

    assert "P8.1c" in body, (
        "governance.md 9.3 no longer states that the no-order-bypasses-Risk "
        "guard activated at P8.1c. Its scope is live | paper | backtesting | "
        "execution, and qrp/backtesting/execution.py was the first "
        "ExecutionPort-referencing module inside it. This test is the reversion "
        "trigger for G1 claim 0001."
    )


def test_neither_guard_is_still_described_as_pending() -> None:
    """The correction replaced a *forecast* with a *record*.

    §9.3 originally said each guard "activates in" a future milestone. Both have
    activated, so the present tense is the part that was false — not merely the
    milestone names.
    """
    body = section()

    assert "activates in" not in body, (
        "governance.md 9.3 describes a guard as still pending activation. Both "
        "guards are ACTIVE and have been observed firing; a constitution that "
        "describes them as forthcoming misstates what is enforced today."
    )
