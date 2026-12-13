"""Scope protocol data, independent of audio, widgets and the CAT command queue.

Frequency bounds come from the radio, never from the current GUI dial value.
CI-V sequence numbers are packed BCD (sequence eleven is 0x11).
"""
from dataclasses import dataclass
import time
import numpy as np

# Explicitly verified protocol families. Unlisted models remain audio-only.
CIV_SCOPES = {
    'IC-7300': (475, 160, 11), 'IC-7300MK2': (475, 160, 11),
    'IC-705': (475, 160, 11), 'IC-905': (475, 160, 11),
    'IC-9700': (475, 160, 11), 'IC-7610': (689, 200, 15),
}
RF_WIDTHS = (5000, 10000, 20000, 50000, 100000, 200000, 500000, 1000000)


def bcd(raw):
    if not raw or any(v >> 4 > 9 or v & 15 > 9 for v in raw):
        raise ValueError('Invalid scope BCD')
    return int(''.join(f'{v:02x}' for v in reversed(raw)))


def signed_frequency(raw):
    # Icom uses F in the most significant nibble for a negative lower edge.
    if raw[-1] >> 4 == 15:
        return -bcd(raw[:-1] + bytes([raw[-1] & 15]))
    return bcd(raw)


@dataclass(frozen=True)
class ScopeFrame:
    lower: int
    upper: int
    values: bytes
    maximum: int
    mode: int = 0
    receiver: int = 0
    out_of_range: bool = False

    def arrays(self):
        return np.linspace(self.lower, self.upper, len(self.values)), np.frombuffer(self.values, dtype=np.uint8)


class CivScopeAssembler:
    """Reject missing, duplicate, reordered, oversized and stale partial frames."""
    def __init__(self, model, clock=time.monotonic):
        self.points, self.maximum, self.divisions = CIV_SCOPES[model]
        self.model, self.clock = model, clock
        self.partial = {}

    def clear(self):
        self.partial.clear()

    def feed(self, payload):
        if len(payload) < 5 or payload[:2] != b'\x27\x00':
            return None
        receiver = payload[2]
        if receiver not in (0, 1):
            return None
        try:
            sequence, count = bcd(payload[3:4]), bcd(payload[4:5])
            if count not in (1, self.divisions) or not 1 <= sequence <= count:
                raise ValueError('Invalid scope divisions')
            now = self.clock()
            if sequence == 1:
                self.partial.pop(receiver, None)
                # USB header only: 17 bytes for 5-byte frequencies, 19 for 6.
                frequency_size = 6 if self.model == 'IC-905' and len(payload) in (19, 494) else 5
                end = 6 + 2 * frequency_size
                if len(payload) < end + 1 or payload[5] not in (0, 1, 2, 3) or payload[end] not in (0, 1):
                    raise ValueError('Invalid scope header')
                first = signed_frequency(payload[6:6+frequency_size])
                second = bcd(payload[6+frequency_size:end])
                mode, outside = payload[5], bool(payload[end])
                lower, upper = (first-second, first+second) if mode == 0 else (first, second)
                if not -1_000_000 <= lower < upper <= 100_000_000_000:
                    raise ValueError('Invalid scope bounds')
                frame = ScopeFrame(lower, upper, b'', self.maximum, mode, receiver, outside)
                if outside:
                    if len(payload) != end + 1:
                        raise ValueError('Unexpected out-of-range pixels')
                    return frame
                pixels = payload[end+1:]
                if count == 1:
                    return self.complete(frame, pixels)
                if pixels:
                    raise ValueError('Unexpected pixels in USB header')
                self.partial[receiver] = [frame, bytearray(), 2, now]
                return None
            current = self.partial.get(receiver)
            if current is None:
                return None
            frame, pixels, expected, started = current
            if sequence != expected or now-started > 2:
                raise ValueError('Incomplete scope sequence')
            chunk = payload[5:]
            remaining = self.points - len(pixels)
            expected_length = remaining if sequence == count else 50
            if len(chunk) != expected_length or any(v > self.maximum for v in chunk):
                raise ValueError('Invalid scope pixels')
            pixels.extend(chunk)
            current[2] += 1
            if sequence == count:
                self.partial.pop(receiver, None)
                return self.complete(frame, pixels)
        except (ValueError, IndexError):
            self.partial.pop(receiver, None)
        return None

    def complete(self, frame, pixels):
        if len(pixels) != self.points or any(v > self.maximum for v in pixels):
            raise ValueError('Invalid complete scope')
        return ScopeFrame(frame.lower, frame.upper, bytes(pixels), frame.maximum, frame.mode, frame.receiver)


def scope_kind(profile):
    if profile.get('backend') == 'civ' and profile.get('model') in CIV_SCOPES:
        return 'civ'
    if profile.get('model') == 'FT-710' and profile.get('backend') == 'hamlib_dll':
        return 'ft710'
    return 'af'
