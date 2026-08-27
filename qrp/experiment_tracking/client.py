"""The MLflow adapter — the only module here that touches a network.

Everything else in this package is a value type, which is deliberate: the shape
of a run, its lineage rules and its identity are all testable without a server,
and the surface that needs one is this file.

Two things this adapter does that the MLflow API does not
--------------------------------------------------------

**It preserves exact metric values.** MLflow stores a metric as a double. This
platform computes in ``Decimal`` (``CLAUDE.md``), and a Sharpe that round-trips
through binary floating point comes back differing in the last places -- so a run
recorded and then read compares unequal for a reason that has nothing to do with
the research. Each metric is therefore written twice: as a float, so MLflow's own
querying and plotting work, and as an exact decimal string tag, which is what
:meth:`MlflowTrackingClient.read` reads back. The float is the convenience; the
tag is the record.

**It refuses to record a run without lineage.** Not by checking, but by taking a
:class:`~qrp.experiment_tracking.runs.TrackedRun`, whose construction already
refuses provenance that cannot identify what produced it. There is no signature
here through which a bare parameter dictionary reaches the store.

What it deliberately does not do
--------------------------------

**It writes no registry alias.** Tracking and the registry are different
concerns and ``architecture.md`` 3.1 puts them in different packages -- the
registry client is ``qrp/ml/registry``. Keeping alias writes out of this module
is not tidiness: ``architecture.md`` 18.1 forbids the Learning plane from writing
a registry alias at all, and the narrower this package's rights, the smaller the
surface that guarantee rests on.
"""

from __future__ import annotations

import contextlib
import io
import logging
from typing import Final

from mlflow.tracking import MlflowClient

from qrp.core.exceptions import InvariantViolationError
from qrp.experiment_tracking.endpoint import TrackingEndpoint
from qrp.experiment_tracking.runs import TrackedRun
from qrp.experiment_tracking.tags import (
    IDENTITY_TAG,
    metric_tags,
    metrics_from_tags,
    provenance_from_tags,
    provenance_tags,
)

logger: Final = logging.getLogger("qrp.experiment_tracking")


class MlflowTrackingClient:
    """Records runs against a self-hosted MLflow tracking server.

    Attributes:
        endpoint: Where the server is.
    """

    def __init__(self, endpoint: TrackingEndpoint) -> None:
        """Bind a client to one tracking server.

        Args:
            endpoint: The server. Its type has already refused every scheme but
                HTTP, so no instance of this class can route a run to a local
                file or to a hosted vendor.
        """
        self.endpoint = endpoint
        self._client = MlflowClient(tracking_uri=endpoint.uri)

    def experiment_id(self, name: str) -> str:
        """Return an experiment's id, creating it if it does not exist.

        Args:
            name: The experiment name.

        Returns:
            Its id.

        Raises:
            InvariantViolationError: If the name is blank.
        """
        if not name.strip():
            raise InvariantViolationError(
                "an experiment name is blank. MLflow would file the run under a "
                "name nobody searches for, which is indistinguishable from not "
                "recording it."
            )
        existing = self._client.get_experiment_by_name(name)
        if existing is not None:
            return str(existing.experiment_id)
        return str(self._client.create_experiment(name))

    def record(self, run: TrackedRun, *, experiment: str) -> str:
        """Record one run with its parameters, metrics and full lineage.

        Args:
            run: The run.
            experiment: Which experiment to file it under.

        Returns:
            MLflow's run id.
        """
        created = self._client.create_run(
            experiment_id=self.experiment_id(experiment),
            run_name=run.name,
            tags={
                IDENTITY_TAG: run.identity,
                **provenance_tags(run.provenance),
                **metric_tags(run.metrics),
            },
        )
        run_id = str(created.info.run_id)
        for key, value in run.parameters:
            self._client.log_param(run_id, key, value)
        for metric_name, measured in run.metrics:
            self._client.log_metric(run_id, metric_name, float(measured))
        self._terminate(run_id)
        return run_id

    def _terminate(self, run_id: str) -> None:
        """Mark a run finished, keeping MLflow's courtesy print out of stdout.

        ``MlflowClient.set_terminated`` writes two "View run at ..." lines
        straight to ``sys.stdout``, with emoji and with no switch to disable
        them. Two problems, one fatal:

        - ``CLAUDE.md`` forbids ``print`` in library code. A library that writes
          to a caller's stdout corrupts structured log output.
        - On a console using a non-UTF-8 code page -- cp1252 is the Windows
          default, and this platform's primary development host -- the write
          raises ``UnicodeEncodeError`` and the run never terminates. Measured,
          not anticipated: it failed on the first live call.

        The text is captured and re-emitted through this platform's logger at
        debug level rather than discarded, so the URLs remain available to anyone
        who wants them. Only stdout is redirected; exceptions propagate normally.

        Args:
            run_id: The run to terminate.
        """
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            self._client.set_terminated(run_id, "FINISHED")
        for line in captured.getvalue().splitlines():
            if line.strip():
                logger.debug("mlflow: %s", line.strip())

    def read(self, run_id: str) -> TrackedRun:
        """Read a run back, with its metrics at full decimal precision.

        Metrics come from the exact-value tags rather than from MLflow's metric
        table, which stores a double. Reading the double back would return a
        value that differs from what was computed.

        Args:
            run_id: MLflow's run id.

        Returns:
            The run as it was recorded.

        Raises:
            InvariantViolationError: If the run carries no platform lineage, which
                means it was written by something other than this client.
        """
        stored = self._client.get_run(run_id)
        tags: dict[str, str] = dict(stored.data.tags)

        return TrackedRun.build(
            name=str(stored.info.run_name),
            provenance=provenance_from_tags(tags, run_id),
            parameters=dict(stored.data.params),
            metrics=metrics_from_tags(tags),
        )
