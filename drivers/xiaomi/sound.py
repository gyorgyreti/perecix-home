"""Sound for a Xiaomi camera's speaker: the browser sends mu-law at 8 kHz; the camera takes what it sends itself,
A-law (G.711) or Opus. A-law is a table; Opus is made with PyAV (its libopus), which comes with the controller."""

import struct


def _mulaw_sample(byte):
    byte = ~byte & 0xFF
    sign, exponent, mantissa = byte & 0x80, (byte >> 4) & 0x07, byte & 0x0F
    sample = (((mantissa << 3) + 0x84) << exponent) - 0x84
    return -sample if sign else sample


def _alaw_byte(sample):
    sign = 0x00 if sample < 0 else 0x80
    sample = min(abs(sample), 32635)
    if sample >= 256:
        exponent = 7
        mask = 0x4000
        while not sample & mask and exponent > 1:
            exponent -= 1
            mask >>= 1
        mantissa = (sample >> (exponent + 3)) & 0x0F
        value = (exponent << 4) | mantissa
    else:
        value = sample >> 4
    return (value | sign) ^ 0x55


def _mulaw_byte(sample):
    sign = 0x80 if sample < 0 else 0
    magnitude = min(32635, abs(sample)) + 0x84
    exponent = 7
    mask = 0x4000
    while not magnitude & mask and exponent > 0:
        exponent -= 1
        mask >>= 1
    return ~(sign | (exponent << 4) | ((magnitude >> (exponent + 3)) & 0x0F)) & 0xFF


MULAW = [_mulaw_sample(byte) for byte in range(256)]
MULAW_TO_ALAW = bytes(_alaw_byte(sample) for sample in MULAW)


def mulaw_to_pcm(data):
    """mu-law bytes -> signed 16-bit little-endian samples."""
    return struct.pack("<%dh" % len(data), *(MULAW[byte] for byte in data))


def mulaw_to_alaw(data):
    return data.translate(MULAW_TO_ALAW)


def doubled(pcm, last=0):
    """8 kHz 16-bit samples -> 16 kHz (each sample, and the halfway point before it) and the last sample (the next
    piece's first step goes from it). A 16 kHz camera plays 8 kHz sound twice as fast (a high, quick voice)."""
    samples = struct.unpack("<%dh" % (len(pcm) // 2), pcm[:len(pcm) // 2 * 2])
    made = []
    for sample in samples:
        made += ((last + sample) // 2, sample)
        last = sample
    return struct.pack("<%dh" % len(made), *made), last


def pcm_to_g711(pcm, codec):
    """16-bit samples -> A-law ("PCMA") or mu-law ("PCMU") bytes."""
    samples = struct.unpack("<%dh" % (len(pcm) // 2), pcm[:len(pcm) // 2 * 2])
    encode = _alaw_byte if codec == "PCMA" else _mulaw_byte
    return bytes(encode(sample) for sample in samples)


class OpusEncoder:
    """8 kHz mono samples -> Opus packets as the cameras send their own (a CW100's, read on the real one): 16 kHz
    (wideband), CELT (libopus' "lowdelay"), 40 ms a packet (two 20 ms frames). A camera that sends Opus decodes that
    for sure; a browser's 8 kHz 20 ms packets were taken by a CW100 without a sound."""

    RATE = 16000
    FRAME_MS = 40

    def __init__(self):
        import av
        self.av = av
        self.FRAME = self.RATE * self.FRAME_MS // 1000  # samples of a packet
        self.codec = av.CodecContext.create("libopus", "w")
        self.codec.sample_rate = self.RATE
        self.codec.layout = "mono"
        self.codec.format = "s16"
        self.codec.bit_rate = 48000
        self.codec.options = {"frame_duration": str(self.FRAME_MS), "application": "lowdelay"}
        self.buffer = b""
        self.pts = 0
        self.last = 0  # the sample before this piece (the doubling's first step goes from it)

    def encode(self, pcm):
        """8 kHz 16-bit samples -> the whole packets they make (the rest waits for the next piece)."""
        samples = struct.unpack("<%dh" % (len(pcm) // 2), pcm[:len(pcm) // 2 * 2])
        doubled = []
        for sample in samples:  # 8 -> 16 kHz: each sample, and the halfway point before it
            doubled += ((self.last + sample) // 2, sample)
            self.last = sample
        self.buffer += struct.pack("<%dh" % len(doubled), *doubled)
        packets = []
        while len(self.buffer) >= self.FRAME * 2:
            chunk, self.buffer = self.buffer[:self.FRAME * 2], self.buffer[self.FRAME * 2:]
            frame = self.av.AudioFrame(format="s16", layout="mono", samples=self.FRAME)
            frame.planes[0].update(chunk)
            frame.sample_rate = self.RATE
            frame.pts = self.pts
            self.pts += self.FRAME
            packets += [bytes(packet) for packet in self.codec.encode(frame)]
        return packets
