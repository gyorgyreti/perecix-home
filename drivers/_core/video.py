"""Video for cameras, pure Python (no third-party package, nothing to install on a controller):

- H.264 bitstream: NAL units, the SPS (picture size, profile, the codec string a browser needs), Annex B;
- a tiny H.264 *encoder* for the simulated cameras: every macroblock I_PCM (the samples as they are, no compression),
  so a drawn picture becomes real H.264 any browser decodes; big, but only ever sent on the controller's own network;
- fragmented MP4 (fMP4): an init segment (ftyp + moov) and a fragment per frame group (moof + mdat), what a browser's
  Media Source Extensions, HLS and a recording file take, without re-encoding anything a camera sends.

The RTSP client and server (the camera link) are in rtsp.py; the gateway that runs them on a controller in streams.py.
"""

import struct

# ---- H.264 bitstream ---------------------------------------------------------------------------------------------

NAL_SLICE, NAL_IDR, NAL_SEI, NAL_SPS, NAL_PPS, NAL_AUD = 1, 5, 6, 7, 8, 9


class BitWriter:
    def __init__(self):
        self.bytes = bytearray()
        self.current = 0
        self.count = 0

    def bit(self, value):
        self.current = (self.current << 1) | (value & 1)
        self.count += 1
        if self.count == 8:
            self.bytes.append(self.current)
            self.current = self.count = 0

    def bits(self, value, width):
        for shift in range(width - 1, -1, -1):
            self.bit((value >> shift) & 1)

    def ue(self, value):
        value += 1
        width = value.bit_length()
        self.bits(0, width - 1)
        self.bits(value, width)

    def se(self, value):
        self.ue(2 * value - 1 if value > 0 else -2 * value)

    def align_zero(self):
        while self.count:
            self.bit(0)

    def trailing(self):
        """rbsp_trailing_bits: a stop bit, then zeros to the byte."""
        self.bit(1)
        self.align_zero()

    def raw(self, data):
        """Bytes at a byte boundary (I_PCM samples)."""
        assert self.count == 0
        self.bytes += data


class BitReader:
    def __init__(self, data):
        self.data, self.position = data, 0

    def bit(self):
        byte = self.data[self.position >> 3]
        value = (byte >> (7 - (self.position & 7))) & 1
        self.position += 1
        return value

    def bits(self, width):
        value = 0
        for _ in range(width):
            value = (value << 1) | self.bit()
        return value

    def ue(self):
        zeros = 0
        while self.bit() == 0:
            zeros += 1
        return (1 << zeros) - 1 + self.bits(zeros)

    def se(self):
        value = self.ue()
        return (value + 1) // 2 if value & 1 else -(value // 2)


def escape(rbsp):
    """RBSP -> NAL payload: an emulation prevention byte (3) after two zeros before a byte <= 3."""
    out = bytearray()
    zeros = 0
    for byte in rbsp:
        if zeros >= 2 and byte <= 3:
            out.append(3)
            zeros = 0
        out.append(byte)
        zeros = zeros + 1 if byte == 0 else 0
    return bytes(out)


def unescape(payload):
    out = bytearray()
    zeros = 0
    for byte in payload:
        if zeros >= 2 and byte == 3:
            zeros = 0
            continue
        out.append(byte)
        zeros = zeros + 1 if byte == 0 else 0
    return bytes(out)


def nal_type(nal):
    return nal[0] & 0x1F if nal else None


def split_annexb(data):
    """Annex B (00 00 01 / 00 00 00 01 start codes) -> [NAL units]."""
    found, start, index = [], None, 0
    length = len(data)
    while index + 3 <= length:
        if data[index] == 0 and data[index + 1] == 0 and (data[index + 2] == 1 or (
                index + 3 < length and data[index + 2] == 0 and data[index + 3] == 1)):
            code = 3 if data[index + 2] == 1 else 4
            if start is not None:
                found.append(bytes(data[start:index]).rstrip(b"\x00"))
            index += code
            start = index
            continue
        index += 1
    if start is not None and start < length:
        found.append(bytes(data[start:]))
    return [nal for nal in found if nal]


def parse_sps(sps):
    """The SPS's (width, height, profile_idc, constraint byte, level_idc) (cropping applied)."""
    data = unescape(sps[1:])
    profile, constraints, level = data[0], data[1], data[2]
    reader = BitReader(data[3:])
    reader.ue()  # seq_parameter_set_id
    chroma = 1
    if profile in (100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135):
        chroma = reader.ue()
        if chroma == 3:
            reader.bit()
        reader.ue()
        reader.ue()
        reader.bit()
        if reader.bit():  # seq_scaling_matrix_present_flag
            for index in range(8 if chroma != 3 else 12):
                if reader.bit():
                    size, last, following = (16 if index < 6 else 64), 8, 8
                    for _ in range(size):
                        if following:
                            following = (last + reader.se() + 256) % 256
                        last = following or last
    reader.ue()  # log2_max_frame_num_minus4
    order = reader.ue()
    if order == 0:
        reader.ue()
    elif order == 1:
        reader.bit()
        reader.se()
        reader.se()
        for _ in range(reader.ue()):
            reader.se()
    reader.ue()  # max_num_ref_frames
    reader.bit()
    width_mbs = reader.ue() + 1
    height_units = reader.ue() + 1
    frame_mbs_only = reader.bit()
    if not frame_mbs_only:
        reader.bit()
    reader.bit()
    width, height = width_mbs * 16, height_units * 16 * (2 - frame_mbs_only)
    if reader.bit():  # frame_cropping_flag
        left, right, top, bottom = reader.ue(), reader.ue(), reader.ue(), reader.ue()
        unit_x, unit_y = (2, 2 * (2 - frame_mbs_only)) if chroma == 1 else (1, 2 - frame_mbs_only)
        width -= (left + right) * unit_x
        height -= (top + bottom) * unit_y
    return width, height, profile, constraints, level


def codec_string(sps):
    """'avc1.PPCCLL', what MediaSource.isTypeSupported and an HLS playlist name."""
    return "avc1.%02X%02X%02X" % (sps[1], sps[2], sps[3])


def is_keyframe(nals):
    return any(nal_type(nal) == NAL_IDR for nal in nals)


class H264:
    """What the camera gateway needs of a codec (see hevc.H265): its NAL types, keyframes, the init segment and
    the codec string from the parameter sets ({NAL type: NAL}); `inband`: a keyframe carries them too."""
    name = "H264"
    parameter_types = (NAL_SPS, NAL_PPS)
    dropped = (NAL_SPS, NAL_PPS, NAL_AUD)
    inband = True
    nal_type = staticmethod(nal_type)
    is_keyframe = staticmethod(is_keyframe)

    @staticmethod
    def ready(parameters):
        return NAL_SPS in parameters and NAL_PPS in parameters

    @staticmethod
    def init(parameters):
        return init_segment(parameters[NAL_SPS], parameters[NAL_PPS])

    @staticmethod
    def codec(parameters):
        return codec_string(parameters[NAL_SPS])

    @staticmethod
    def ordered(parameters):
        return [parameters[NAL_SPS], parameters[NAL_PPS]]


# ---- a tiny encoder: I_PCM ---------------------------------------------------------------------------------------

def _nal(ref_idc, kind, rbsp):
    return bytes([(ref_idc << 5) | kind]) + escape(rbsp)


def encoder_parameters(width, height):
    """(SPS, PPS) of a constrained baseline stream of this size (I_PCM pictures, no reference frames needed)."""
    mbs_w, mbs_h = (width + 15) // 16, (height + 15) // 16
    sps = BitWriter()
    sps.bits(66, 8)          # profile_idc: baseline
    sps.bits(0xC0, 8)        # constraint_set0 and 1: constrained baseline
    sps.bits(31, 8)          # level 3.1
    sps.ue(0)                # seq_parameter_set_id
    sps.ue(0)                # log2_max_frame_num_minus4
    sps.ue(2)                # pic_order_cnt_type 2: the decoding order
    sps.ue(1)                # max_num_ref_frames
    sps.bit(0)               # gaps_in_frame_num_value_allowed_flag
    sps.ue(mbs_w - 1)
    sps.ue(mbs_h - 1)
    sps.bit(1)               # frame_mbs_only_flag
    sps.bit(1)               # direct_8x8_inference_flag
    crop_right, crop_bottom = (mbs_w * 16 - width) // 2, (mbs_h * 16 - height) // 2
    if crop_right or crop_bottom:
        sps.bit(1)
        sps.ue(0)
        sps.ue(crop_right)
        sps.ue(0)
        sps.ue(crop_bottom)
    else:
        sps.bit(0)
    sps.bit(0)               # vui_parameters_present_flag
    sps.trailing()
    pps = BitWriter()
    pps.ue(0)                # pic_parameter_set_id
    pps.ue(0)                # seq_parameter_set_id
    pps.bit(0)               # entropy_coding_mode_flag: CAVLC
    pps.bit(0)               # bottom_field_pic_order_in_frame_present_flag
    pps.ue(0)                # num_slice_groups_minus1
    pps.ue(0)
    pps.ue(0)
    pps.bit(0)
    pps.bits(0, 2)
    pps.se(0)                # pic_init_qp_minus26
    pps.se(0)
    pps.se(0)                # chroma_qp_index_offset
    pps.bit(1)               # deblocking_filter_control_present_flag
    pps.bit(0)               # constrained_intra_pred_flag
    pps.bit(0)               # redundant_pic_cnt_present_flag
    pps.trailing()
    return _nal(3, NAL_SPS, bytes(sps.bytes)), _nal(3, NAL_PPS, bytes(pps.bytes))


def encode_idr(width, height, luma, cb, cr, idr_id=0):
    """One IDR picture (one slice) of I_PCM macroblocks from 8-bit planes (luma width x height, chroma half each
    way; sizes rounded up to whole macroblocks by repeating the last row/column)."""
    mbs_w, mbs_h = (width + 15) // 16, (height + 15) // 16
    full_w, full_h = mbs_w * 16, mbs_h * 16

    def padded(plane, plane_w, plane_h, want_w, want_h):
        rows = [bytes(plane[row * plane_w:(row + 1) * plane_w]) for row in range(plane_h)]
        rows = [row + row[-1:] * (want_w - plane_w) for row in rows]
        rows += [rows[-1]] * (want_h - plane_h)
        return rows

    y_rows = padded(luma, width, height, full_w, full_h)
    c_w, c_h = (width + 1) // 2, (height + 1) // 2
    cb_rows = padded(cb, c_w, c_h, full_w // 2, full_h // 2)
    cr_rows = padded(cr, c_w, c_h, full_w // 2, full_h // 2)
    head = BitWriter()
    head.ue(0)               # first_mb_in_slice
    head.ue(7)               # slice_type: I (all slices)
    head.ue(0)               # pic_parameter_set_id
    head.bits(0, 4)          # frame_num
    head.ue(idr_id & 0xFFFF)  # idr_pic_id
    head.bit(0)              # no_output_of_prior_pics_flag
    head.bit(0)              # long_term_reference_flag
    head.se(0)               # slice_qp_delta
    head.ue(1)               # disable_deblocking_filter_idc: off
    parts = []
    writer = head
    for mb_y in range(mbs_h):
        for mb_x in range(mbs_w):
            writer.ue(25)    # mb_type I_PCM
            writer.align_zero()
            parts.append(bytes(writer.bytes))
            writer = BitWriter()
            x, y = mb_x * 16, mb_y * 16
            samples = b"".join(row[x:x + 16] for row in y_rows[y:y + 16])
            cx, cy = mb_x * 8, mb_y * 8
            samples += b"".join(row[cx:cx + 8] for row in cb_rows[cy:cy + 8])
            samples += b"".join(row[cx:cx + 8] for row in cr_rows[cy:cy + 8])
            parts.append(samples)
    writer.trailing()
    parts.append(bytes(writer.bytes))
    return _nal(3, NAL_IDR, b"".join(parts))


def planes_from_palette(width, height, palette, pixels):
    """8-bit Y, Cb, Cr planes (4:2:0) of a palette picture (drivers/_core/camera.py's scene), by lookup tables."""
    def table(component):
        values = bytearray(256)
        for index, (r, g, b) in enumerate(palette):
            if component == 0:
                value = 16 + (65.481 * r + 128.553 * g + 24.966 * b) / 255
            elif component == 1:
                value = 128 + (-37.797 * r - 74.203 * g + 112.0 * b) / 255
            else:
                value = 128 + (112.0 * r - 93.786 * g - 18.214 * b) / 255
            values[index] = max(16, min(240 if component else 235, round(value)))
        return bytes(values)
    luma = bytes(pixels).translate(table(0))
    sub = b"".join(bytes(pixels[row * width:(row + 1) * width:2]) for row in range(0, height, 2))
    return luma, sub.translate(table(1)), sub.translate(table(2))


# ---- fragmented MP4 ----------------------------------------------------------------------------------------------

TIMESCALE = 90000


def box(kind, *parts):
    payload = b"".join(parts)
    return struct.pack(">I", 8 + len(payload)) + kind + payload


def full_box(kind, version, flags, *parts):
    return box(kind, struct.pack(">I", (version << 24) | flags), *parts)


def init_segment(sps, pps):
    """ftyp + moov of one H.264 track (track 1, 90 kHz), for MSE / HLS / a recording file."""
    width, height, profile, constraints, level = parse_sps(sps)
    avcc = box(b"avcC", bytes([1, profile, constraints, level, 0xFF, 0xE1]), struct.pack(">H", len(sps)), sps,
               bytes([1]), struct.pack(">H", len(pps)), pps)
    return init_for(width, height, b"avc1", avcc)


def init_for(width, height, kind, config):
    """ftyp + moov of one video track (track 1, 90 kHz) of a sample entry `kind` (avc1, hvc1) with its decoder
    configuration box (avcC, hvcC)."""
    entry = box(kind, bytes(6), struct.pack(">H", 1), bytes(16), struct.pack(">HH", width, height),
                struct.pack(">II", 0x00480000, 0x00480000), bytes(4), struct.pack(">H", 1), bytes(32),
                struct.pack(">Hh", 0x18, -1), config)
    stbl = box(b"stbl", full_box(b"stsd", 0, 0, struct.pack(">I", 1), entry), full_box(b"stts", 0, 0, bytes(4)),
               full_box(b"stsc", 0, 0, bytes(4)), full_box(b"stsz", 0, 0, bytes(8)), full_box(b"stco", 0, 0, bytes(4)))
    dinf = box(b"dinf", full_box(b"dref", 0, 0, struct.pack(">I", 1), full_box(b"url ", 0, 1)))
    minf = box(b"minf", full_box(b"vmhd", 0, 1, bytes(8)), dinf, stbl)
    mdia = box(b"mdia", full_box(b"mdhd", 0, 0, bytes(8), struct.pack(">II", TIMESCALE, 0), struct.pack(">HH", 0x55C4, 0)),
               full_box(b"hdlr", 0, 0, bytes(4), b"vide", bytes(12), b"Perecix Home video\x00"), minf)
    matrix = struct.pack(">9I", 0x00010000, 0, 0, 0, 0x00010000, 0, 0, 0, 0x40000000)
    tkhd = full_box(b"tkhd", 0, 3, bytes(8), struct.pack(">I", 1), bytes(4), struct.pack(">I", 0), bytes(8),
                    struct.pack(">hhhh", 0, 0, 0, 0), matrix, struct.pack(">II", width << 16, height << 16))
    mvhd = full_box(b"mvhd", 0, 0, bytes(8), struct.pack(">II", 1000, 0), struct.pack(">IH", 0x00010000, 0x0100),
                    bytes(10), matrix, bytes(24), struct.pack(">I", 2))
    mvex = box(b"mvex", full_box(b"trex", 0, 0, struct.pack(">IIIII", 1, 1, 0, 0, 0)))
    ftyp = box(b"ftyp", b"isom", struct.pack(">I", 0x200), b"isomiso6mp41" + kind)
    return ftyp + box(b"moov", mvhd, box(b"trak", tkhd, mdia), mvex)


def fragment(sequence, frames, base_time):
    """moof + mdat of frames [(nals, duration in 90 kHz ticks, keyframe)], starting at base_time (ticks)."""
    samples = [b"".join(struct.pack(">I", len(nal)) + nal for nal in nals if nal_type(nal) not in (NAL_AUD,))
               for nals, _, _ in frames]
    entries = b"".join(struct.pack(">III", duration, len(sample), 0x02000000 if key else 0x01010000)
                       for sample, (_, duration, key) in zip(samples, frames))

    def moof(offset):
        trun = full_box(b"trun", 0, 0x000701, struct.pack(">Ii", len(frames), offset), entries)
        traf = box(b"traf", full_box(b"tfhd", 0, 0x020000, struct.pack(">I", 1)),
                   full_box(b"tfdt", 1, 0, struct.pack(">Q", base_time)), trun)
        return box(b"moof", full_box(b"mfhd", 0, 0, struct.pack(">I", sequence)), traf)
    size = len(moof(0))
    return moof(size + 8) + box(b"mdat", *samples)


# ---- the sound beside the picture (AAC-LC, track 2) --------------------------------------------------------------

AUDIO_TRACK = 2


def _descriptor(tag, payload):
    """An MPEG-4 descriptor (ISO/IEC 14496-1): its tag, its size (7 bits a byte), its payload."""
    size, encoded = len(payload), [len(payload) & 0x7F]
    while size > 0x7F:
        size >>= 7
        encoded.insert(0, 0x80 | (size & 0x7F))
    return bytes([tag, *encoded]) + payload


def audio_trak(rate, config):
    """The trak of an AAC-LC mono track (track 2, its timescale the sample rate); config: AudioSpecificConfig."""
    decoder = _descriptor(4, bytes([0x40, 0x15]) + bytes(3) + struct.pack(">II", 64000, 32000) + _descriptor(5, config))
    esds = full_box(b"esds", 0, 0, _descriptor(3, struct.pack(">HB", AUDIO_TRACK, 0) + decoder + _descriptor(6, b"\x02")))
    entry = box(b"mp4a", bytes(6), struct.pack(">H", 1), bytes(8), struct.pack(">HHHH", 1, 16, 0, 0),
                struct.pack(">I", rate << 16), esds)
    stbl = box(b"stbl", full_box(b"stsd", 0, 0, struct.pack(">I", 1), entry), full_box(b"stts", 0, 0, bytes(4)),
               full_box(b"stsc", 0, 0, bytes(4)), full_box(b"stsz", 0, 0, bytes(8)), full_box(b"stco", 0, 0, bytes(4)))
    dinf = box(b"dinf", full_box(b"dref", 0, 0, struct.pack(">I", 1), full_box(b"url ", 0, 1)))
    minf = box(b"minf", full_box(b"smhd", 0, 0, bytes(4)), dinf, stbl)
    mdia = box(b"mdia", full_box(b"mdhd", 0, 0, bytes(8), struct.pack(">II", rate, 0), struct.pack(">HH", 0x55C4, 0)),
               full_box(b"hdlr", 0, 0, bytes(4), b"soun", bytes(12), b"Perecix Home sound\x00"), minf)
    matrix = struct.pack(">9I", 0x00010000, 0, 0, 0, 0x00010000, 0, 0, 0, 0x40000000)
    tkhd = full_box(b"tkhd", 0, 3, bytes(8), struct.pack(">I", AUDIO_TRACK), bytes(4), struct.pack(">I", 0), bytes(8),
                    struct.pack(">hhhh", 0, 0, 0x0100, 0), matrix, struct.pack(">II", 0, 0))
    return box(b"trak", tkhd, mdia)


def _children(data):
    found, index = [], 0
    while index + 8 <= len(data):
        size = struct.unpack(">I", data[index:index + 4])[0]
        if size < 8:
            break
        found.append((data[index + 4:index + 8], data[index:index + size]))
        index += size
    return found


def with_audio(init, rate, config):
    """A video's init segment (ftyp + moov of track 1) with an AAC track beside it (track 2)."""
    parts = []
    for kind, whole in _children(init):
        if kind != b"moov":
            parts.append(whole)
            continue
        inner = []
        for child, content in _children(whole[8:]):
            if child == b"mvhd":
                content = content[:-4] + struct.pack(">I", AUDIO_TRACK + 1)  # its next track id
            elif child == b"mvex":
                content = box(b"mvex", content[8:], full_box(b"trex", 0, 0, struct.pack(">IIIII", AUDIO_TRACK, 1, 0, 0, 0)))
                inner.append(audio_trak(rate, config))
            inner.append(content)
        parts.append(box(b"moov", *inner))
    return b"".join(parts)


def audio_fragment(sequence, packets, base_time, samples=1024):
    """moof + mdat of AAC packets (`samples` each) of track 2, starting at base_time (in its sample rate)."""
    entries = b"".join(struct.pack(">II", samples, len(packet)) for packet in packets)

    def moof(offset):
        trun = full_box(b"trun", 0, 0x000301, struct.pack(">Ii", len(packets), offset), entries)
        traf = box(b"traf", full_box(b"tfhd", 0, 0x020000, struct.pack(">I", AUDIO_TRACK)),
                   full_box(b"tfdt", 1, 0, struct.pack(">Q", base_time)), trun)
        return box(b"moof", full_box(b"mfhd", 0, 0, struct.pack(">I", sequence)), traf)
    size = len(moof(0))
    return moof(size + 8) + box(b"mdat", *packets)
