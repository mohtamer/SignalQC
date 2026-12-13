"""Common UTC sample grid shared by screening, filtering and downstream measures."""
from datetime import datetime, timezone
import math
import re
import numpy as np


def utc_ns(value):
    if isinstance(value, (int, np.integer)):
        return int(value)
    text = str(value).strip().replace(" ", "T")
    part = re.search(r"(?<=\d\d:\d\d:\d\d)\.(\d+)", text)
    fraction = 0
    if part:
        fraction = int(part.group(1)[:9].ljust(9, "0"))
        text = text[:part.start()] + text[part.end():]
    stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return int(stamp.timestamp()) * 1_000_000_000 + fraction


def plan(starts, counts, dt):
    """Return the closed intersection, counting only samples inside every trace."""
    starts = [utc_ns(v) for v in starts]
    counts = [int(v) for v in counts]
    dt = float(dt)
    if not starts or len(starts) != len(counts) or min(counts) <= 0 or not math.isfinite(dt) or dt <= 0:
        raise ValueError("Invalid UTC time grid")
    start = max(starts)
    offsets = [(start - s) / 1e9 for s in starts]
    count = min(n - math.ceil(offset / dt - 1e-7) for offset, n in zip(offsets, counts))
    if count < 2:
        raise ValueError("No usable common UTC interval")
    sec, ns = divmod(start, 1_000_000_000)
    stamp = datetime.fromtimestamp(sec, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    return dict(start=f"{stamp}.{ns:09d}Z", offsets=offsets, count=count)


def align_array(data, offset_samples, count):
    """Sample at offset + 0, 1, ... . Integer shifts are lossless slices.

    For sub-sample starts apply a symmetric windowed-sinc fractional delay.
    Normalize truncated kernels at the two ends and never extrapolate in UTC.
    """
    x = np.asarray(data, dtype=float).reshape(-1)
    offset = float(offset_samples)
    count = int(count)
    if not math.isfinite(offset) or offset < -1e-7 or count < 1 or offset + count > x.size + 1e-7:
        raise ValueError("Requested UTC samples lie outside the waveform")
    i = round(offset)
    if abs(offset - i) <= 1e-7:
        return x[i:i + count]
    base = math.floor(offset)
    radius = 48
    delta = offset - base - np.arange(1 - radius, radius + 1)
    weights = np.sinc(delta) * np.sinc(delta / radius)
    lo = base + 1 - radius
    hi = base + count + radius
    samples = x[max(lo, 0):min(hi, x.size)]
    pad = (max(-lo, 0), max(hi - x.size, 0))
    filt = weights[::-1]
    y = np.convolve(np.pad(samples, pad), filt, mode="valid")
    norm = np.convolve(np.pad(np.ones(samples.size), pad), filt, mode="valid")
    return y / norm
