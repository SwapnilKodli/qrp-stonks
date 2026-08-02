"""The cleaning pipeline: run causal rules, emit annotations, mutate nothing.

Implements :class:`~qrp.core.ports.data.DataCleaningPort`. ``clean`` returns the
frame with a flag column attached and **every original value preserved** — the
port's own words are "the annotated frame, with the original values retained".

The pipeline is a pure function of its inputs plus the injected ``Clock``. Rules
draw no randomness, read no wall clock and hold no state, so running the same
frame through twice produces the same annotations — which is what makes the
idempotence property in the test suite meaningful rather than accidental.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import polars as pl

from qrp.core.clock import Clock
from qrp.core.logging import LoggerPort, LogLevel, LogRecord
from qrp.data.cleaning.annotations import (
    CleaningAnnotation,
    annotations_to_frame,
    apply_annotations,
)
from qrp.data.cleaning.rules import CleaningRule
from qrp.data.historical.audit import Lineage
from qrp.data.validation.leakage import require_knowable_at_write


@dataclass(frozen=True, slots=True, kw_only=True)
class CleaningPipeline:
    """Runs a fixed set of causal rules over a frame.

    Attributes:
        rules: The rules to run, in order. Ordering does not affect the resulting
            annotation set — rules are independent — but a fixed order keeps
            output deterministic.
        clock: Supplies the recording instant. Rules never read the wall clock.
        logger: Sink for the structured cleaning-run record.
        lineage: Run identity stamped on every log line.
    """

    rules: tuple[CleaningRule, ...]
    clock: Clock
    logger: LoggerPort
    lineage: Lineage

    def annotate(self, frame: pl.DataFrame) -> tuple[CleaningAnnotation, ...]:
        """Run every rule and collect their observations.

        Args:
            frame: Rows already narrowed to what was knowable. The write-time
                leakage guard runs first, so a frame whose knowability cannot be
                established is rejected before any rule sees it.

        Returns:
            Every annotation produced, sorted for deterministic ordering.

        Raises:
            InvariantViolationError: If knowability cannot be established.
        """
        require_knowable_at_write(frame)
        tx_ts = self.clock.now()

        annotations: list[CleaningAnnotation] = []
        for rule in self.rules:
            annotations.extend(rule.apply(frame, tx_ts))

        ordered = tuple(
            sorted(
                annotations,
                key=lambda a: (a.symbol, a.target_event_ts, a.rule_id),
            )
        )
        self._log_run(frame, ordered, tx_ts)
        return ordered

    def clean(self, frame: pl.DataFrame) -> pl.DataFrame:
        """Return the frame with annotation flags attached, values untouched.

        The :class:`~qrp.core.ports.data.DataCleaningPort` entry point.

        Args:
            frame: Rows already narrowed to what was knowable.

        Returns:
            A new frame carrying a flag column. Every input column and value is
            preserved; nothing is dropped, corrected or reordered destructively.
        """
        annotations = self.annotate(frame)
        return apply_annotations(frame, annotations_to_frame(annotations))

    def annotation_frame(self, frame: pl.DataFrame) -> pl.DataFrame:
        """Run the rules and render their annotations for storage.

        Args:
            frame: Rows already narrowed to what was knowable.

        Returns:
            A storable annotation frame carrying the bitemporal triple.
        """
        return annotations_to_frame(self.annotate(frame))

    def _log_run(
        self,
        frame: pl.DataFrame,
        annotations: Sequence[CleaningAnnotation],
        tx_ts: object,
    ) -> None:
        """Emit the structured record for one cleaning run.

        Args:
            frame: The frame that was cleaned.
            annotations: What the rules observed.
            tx_ts: The recording instant.
        """
        by_rule: dict[str, int] = {}
        for annotation in annotations:
            by_rule[annotation.rule_id] = by_rule.get(annotation.rule_id, 0) + 1

        self.logger.emit(
            LogRecord(
                timestamp=self.clock.now(),
                level=LogLevel.INFO,
                service="qrp.data.cleaning",
                event="cleaning.run",
                run_id=self.lineage.run_id,
                config_hash=self.lineage.config_hash,
                correlation_id=self.lineage.correlation_id,
                fields={
                    "row_count": frame.height,
                    "annotation_count": len(annotations),
                    "rules": [rule.rule_id for rule in self.rules],
                    "annotations_by_rule": by_rule,
                    "recorded_at": str(tx_ts),
                },
            )
        )
