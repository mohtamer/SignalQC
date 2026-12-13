"""UTC interval matching shared by component-level downstream checks."""
import math

from engines.acceptreject.utc_alignment import plan, utc_ns as _utc_ns


def utc_ns(value):
    """Accept timezone-aware timestamps or UTC metadata written without a suffix."""
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    return _utc_ns(value)


def component_sets(intervals):
    """Yield (row indices, ambiguous) within a single instrument/location identity.

    Intervals have inclusive UTC endpoints in ns. A linked series of overlaps
    with no common instant, or multiple candidates for one channel, does not
    establish which traces belong together. Never pick the first arbitrarily.
    """
    block = []
    end = None
    for start, last, channel, index in sorted(intervals):
        if block and start > end:
            yield _classify(block)
            block = []
        end = max(end, last) if block else last
        block.append((start, last, channel, index))
    if block:
        yield _classify(block)


def _classify(block):
    channels = {item[2] for item in block}
    ambiguous = len(channels) != len(block) or block[-1][0] > min(item[1] for item in block)
    return [item[3] for item in block], ambiguous


def common_samples(start1, start2, size1, size2, dt1, dt2):
    """Return offsets in samples and count on the later trace's UTC grid."""
    if not (dt1 > 0 and dt2 > 0 and math.isclose(dt1, dt2, rel_tol=1e-9, abs_tol=1e-12)):
        raise ValueError("Sampling intervals differ")
    overlap = plan([start1, start2], [size1, size2], dt1)
    count = overlap['count']
    if count < 10:
        raise ValueError("Fewer than 10 overlapping UTC samples")
    return overlap['offsets'][0] / dt1, overlap['offsets'][1] / dt1, count
