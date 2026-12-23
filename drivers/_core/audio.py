"""A camera's sound in its live video: whatever the camera sends (G.711 A-law or mu-law, Opus, 16-bit PCM; 8 or
16 kHz) made AAC-LC, 16 kHz mono, the one sound every browser's Media Source Extensions play, with PyAV (FFmpeg's
libraries, as drivers/_core/frames.py). The stream gateway puts it beside the picture as a second track; where
PyAV is missing (the browser's Python) `available()` says so and the video goes without sound.
"""

RATE = 16000        # the AAC's samples a second
SAMPLES = 1024      # samples in one AAC packet (64 ms)
DECODERS = {"PCMA": "pcm_alaw", "PCMU": "pcm_mulaw", "OPUS": "opus", "PCM": "pcm_s16le"}


def available():
    try:
        import av  # noqa: F401
    except ImportError:
        return False
    return True


class AacStream:
    """The camera's sound in, AAC packets out (SAMPLES each): `add(codec, payload, rate)`, `silence(samples)`,
    `packets()`; `config`: the AudioSpecificConfig the MP4 track carries; `waiting`: samples not yet made AAC."""

    def __init__(self):
        import av
        self.av = av
        self.encoder = av.CodecContext.create("aac", "w")
        self.encoder.sample_rate, self.encoder.layout, self.encoder.format = RATE, "mono", "fltp"
        self.encoder.bit_rate = 32000
        self.encoder.open()
        self.config = bytes(self.encoder.extradata)
        self.resampler, self.taking = None, None  # made for the frames that come (their format and rate)
        self.fifo = av.AudioFifo()
        self.decoders = {}

    @property
    def waiting(self):
        return self.fifo.samples

    def add(self, codec, payload, rate):
        """A piece of the camera's sound (its codec as protocol.AUDIO_CODECS names it). -> samples added (0: a
        codec it cannot read, or a broken piece)."""
        name = DECODERS.get(codec)
        if name is None or not payload:
            return 0
        decoder = self.decoders.get((codec, rate))
        if decoder is None:
            decoder = self.av.CodecContext.create(name, "r")
            decoder.sample_rate, decoder.layout = rate, "mono"
            self.decoders = {(codec, rate): decoder}
        try:
            frames = decoder.decode(self.av.Packet(payload))
        except self.av.error.FFmpegError:
            return 0
        return self._write(frames)

    def silence(self, samples):
        """Quiet where the camera sent nothing (the picture would wait for its sound)."""
        if samples <= 0:
            return
        # Already the AAC's own form (float, 16 kHz): straight in, not through the resampler (it takes one form only,
        # the one of the camera's first sound).
        frame = self.av.AudioFrame(format="fltp", layout="mono", samples=samples)
        frame.planes[0].update(bytes(4 * samples))
        frame.sample_rate = RATE
        frame.pts = None
        self.fifo.write(frame)

    def _write(self, frames):
        added = 0
        for frame in frames:
            frame.pts = None
            form = (frame.format.name, frame.sample_rate, frame.layout.name)
            if form != self.taking:  # the first sound, or another codec or rate: a resampler for it
                self.resampler, self.taking = self.av.AudioResampler(format="fltp", layout="mono", rate=RATE), form
            for made in self.resampler.resample(frame):
                made.pts = None
                self.fifo.write(made)
                added += made.samples
        return added

    def packets(self):
        """The AAC packets of what came, SAMPLES each (the rest waits for more)."""
        made = []
        while self.fifo.samples >= SAMPLES:
            frame = self.fifo.read(SAMPLES)
            frame.pts = None
            made += [bytes(packet) for packet in self.encoder.encode(frame)]
        return made
