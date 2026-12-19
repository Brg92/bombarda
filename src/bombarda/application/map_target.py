# SPDX-License-Identifier: Apache-2.0
"""Map an app that is installed on the device (ADR-0052)."""

import asyncio
import errno
import logging
import shutil
import tempfile
from pathlib import Path

from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.artifact import AppArtifact
from bombarda.domain.errors import AnalysisFailed, CaptureFailed
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.ports import DeviceDriver, StaticAnalyzer

_logger = logging.getLogger(__name__)


async def map_installed_app(
    driver: DeviceDriver,
    analyzer: StaticAnalyzer,
    device: DeviceId,
    app: PackageName,
    *,
    scratch_root: Path | None = None,
) -> AppMetadata:
    """Pull the installed files of `app` and read them with the static analyzer.

    The whole set goes to the analyzer, the base and every split: the native libraries of a split
    app are in its ABI split only (S-02). The files are the user's app, so they are copied into a
    private directory (under `scratch_root`, else `TMPDIR`) that is removed before this returns,
    whether the analysis succeeded, failed or was cancelled. Errors of the driver and of the
    analyzer pass through unchanged.

    Raises `AnalysisFailed` when the files are those of another package than `app`.
    """
    # Not in a thread: one `mkdir`, and a cancelled `await` would leave the directory behind.
    scratch = Path(tempfile.mkdtemp(prefix="bombarda-pull-", dir=scratch_root))
    try:
        artifact = await _pull(driver, device, app, scratch)
        count, size = await asyncio.to_thread(_measure, artifact)
        _logger.info("pulled %d files, %d bytes, into %s", count, size, scratch.name)
        metadata = await analyzer.analyze(artifact)
        if metadata.package != app:
            raise AnalysisFailed(
                f"the files pulled for {app.value} are those of {metadata.package.value}"
            )
        return metadata
    finally:
        await _remove(scratch)


async def _pull(
    driver: DeviceDriver, device: DeviceId, app: PackageName, scratch: Path
) -> AppArtifact:
    try:
        return await driver.fetch_artifact(device, app, scratch)
    except CaptureFailed as error:
        if _disk_full(error):
            _logger.warning(
                "the disk is full: the files of the app are copied into %s; "
                "point TMPDIR to a folder with more room",
                scratch,
            )
        raise


def _disk_full(error: BaseException) -> bool:
    """Whether a full disk is in the chain of causes: the text of a message is never read."""
    cause = error.__cause__
    while cause is not None:
        if isinstance(cause, OSError) and cause.errno == errno.ENOSPC:
            return True
        cause = cause.__cause__
    return False


def _measure(artifact: AppArtifact) -> tuple[int, int]:
    files = (artifact.base, *artifact.splits)
    return len(files), sum(file.stat().st_size for file in files)


async def _remove(scratch: Path) -> None:
    """Delete the directory. A failure is logged: it must not hide what is being raised."""
    try:
        await asyncio.to_thread(shutil.rmtree, scratch)
    except OSError as error:
        _logger.warning("the pulled files were not all removed from %s: %s", scratch, error)
