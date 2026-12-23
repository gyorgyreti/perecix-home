"""H.265 (HEVC) for cameras, pure Python like video.py (nothing to install on a controller):

- the bitstream: NAL units (two-byte header), the SPS (picture size, profile, tier, level), the codec string a browser
  needs ("hvc1.1.6.L93.B0"), the `hvcC` box and an fMP4 init segment with an `hvc1` track – without re-encoding what
  a camera sends (a browser that decodes H.265 plays it: Safari, Chrome and Edge where the machine can);
- a tiny H.265 *encoder* for the simulated cameras: every 16 x 16 coding unit PCM (the samples as they are), with the
  few CABAC bins that needs (part_mode, pcm_flag, end_of_slice_segment_flag).

The RTP packetization (RFC 7798) is in rtsp.py.
"""

import struct

from . import video
from .video import BitReader, BitWriter, box, escape, unescape

NAL_IDR_W_RADL, NAL_VPS, NAL_SPS, NAL_PPS, NAL_AUD, NAL_SEI_PREFIX = 19, 32, 33, 34, 35, 39
PARAMETER_TYPES = (NAL_VPS, NAL_SPS, NAL_PPS)


def nal_type(nal):
    return (nal[0] >> 1) & 0x3F if nal else None


def is_keyframe(nals):
    """An IRAP picture (BLA, IDR, CRA: NAL types 16-23) starts here."""
    return any(16 <= nal_type(nal) <= 23 for nal in nals)


def _nal(kind, rbsp):
    return bytes([kind << 1, 1]) + escape(rbsp)  # nuh_layer_id 0, nuh_temporal_id_plus1 1


# ---- the SPS ----------------------------------------------------------------------------------------------------

def _profile_tier_level(reader, sub_layers):
    """Reads a profile_tier_level(1, sub_layers) -> its general part as bytes (12) and fields."""
    start = reader.position
    space, tier, profile = reader.bits(2), reader.bit(), reader.bits(5)
    compatibility = reader.bits(32)
    reader.bits(48)  # progressive, interlaced, non-packed, frame-only and the constraint flags
    level = reader.bits(8)
    general = bytes(reader.data[start // 8:start // 8 + 12])
    present = [(reader.bit(), reader.bit()) for _ in range(sub_layers)]
    if sub_layers:
        reader.bits(2 * (8 - sub_layers))
    for profile_present, level_present in present:
        if profile_present:
            reader.bits(88)
        if level_present:
            reader.bits(8)
    return general, {"space": space, "tier": tier, "profile": profile, "compatibility": compatibility, "level": level}


def parse_sps(sps):
    """An SPS -> {"width", "height" (conformance window applied), "chroma", "luma_bits", "chroma_bits", "general"
    (the 12 bytes of its general profile, tier and level), "space", "tier", "profile", "compatibility", "level"}."""
    data = unescape(sps[2:])
    reader = BitReader(data)
    reader.bits(4)                       # sps_video_parameter_set_id
    sub_layers = reader.bits(3)          # sps_max_sub_layers_minus1
    reader.bit()                         # sps_temporal_id_nesting_flag
    if reader.position % 8:
        raise ValueError("unexpected SPS layout")
    general, found = _profile_tier_level(reader, sub_layers)
    reader.ue()                          # sps_seq_parameter_set_id
    chroma = reader.ue()
    if chroma == 3:
        reader.bit()                     # separate_colour_plane_flag
    width, height = reader.ue(), reader.ue()
    if reader.bit():                     # conformance_window_flag
        left, right, top, bottom = reader.ue(), reader.ue(), reader.ue(), reader.ue()
        unit_x, unit_y = {1: (2, 2), 2: (2, 1)}.get(chroma, (1, 1))
        width -= (left + right) * unit_x
        height -= (top + bottom) * unit_y
    found.update(width=width, height=height, chroma=chroma, luma_bits=reader.ue() + 8, chroma_bits=reader.ue() + 8,
                 general=general)
    return found


def codec_string(sps):
    """'hvc1.<profile>.<compatibility>.<tier><level>.<constraints>' (ISO/IEC 14496-15, E.3): what
    MediaSource.isTypeSupported and an HLS playlist name."""
    info = parse_sps(sps)
    reversed_flags = int("{:032b}".format(info["compatibility"])[::-1], 2)
    constraints = list(info["general"][5:11])
    while constraints and constraints[-1] == 0:
        constraints.pop()
    return "hvc1.%s%d.%X.%s%d%s" % ("" if not info["space"] else "ABC"[info["space"] - 1], info["profile"],
                                    reversed_flags, "H" if info["tier"] else "L", info["level"],
                                    "".join(".%X" % byte for byte in constraints))


def hvcc(vps, sps, pps):
    """The HEVCDecoderConfigurationRecord box of the parameter sets (all of them in it: an `hvc1` track)."""
    info = parse_sps(sps)
    record = bytes([1]) + info["general"] + struct.pack(">HBBBBHB", 0xF000, 0xFC, 0xFC | info["chroma"],
                                                        0xF8 | (info["luma_bits"] - 8), 0xF8 | (info["chroma_bits"] - 8),
                                                        0, 0x0F)
    arrays = b"".join(bytes([0x80 | nal_type(nal)]) + struct.pack(">HH", 1, len(nal)) + nal for nal in (vps, sps, pps))
    return box(b"hvcC", record, bytes([3]), arrays)


def init_segment(vps, sps, pps):
    """ftyp + moov of one H.265 track (track 1, 90 kHz), for MSE / HLS / a recording file."""
    info = parse_sps(sps)
    return video.init_for(info["width"], info["height"], b"hvc1", hvcc(vps, sps, pps))


# ---- a tiny encoder: PCM coding units, CABAC -----------------------------------------------------------------------

# The arithmetic coder's tables (the same in H.264 and H.265): rangeTabLps[state][(range >> 6) & 3], transIdxLps.
RANGE_LPS = (
    (128, 176, 208, 240), (128, 167, 197, 227), (128, 158, 187, 216), (123, 150, 178, 205), (116, 142, 169, 195),
    (111, 135, 160, 185), (105, 128, 152, 175), (100, 122, 144, 166), (95, 116, 137, 158), (90, 110, 130, 150),
    (85, 104, 123, 142), (81, 99, 117, 135), (77, 94, 111, 128), (73, 89, 105, 122), (69, 85, 100, 116),
    (66, 80, 95, 110), (62, 76, 90, 104), (59, 72, 86, 99), (56, 69, 81, 94), (53, 65, 77, 89), (51, 62, 73, 85),
    (48, 59, 69, 80), (46, 56, 66, 76), (43, 53, 63, 72), (41, 50, 59, 69), (39, 48, 56, 65), (37, 45, 54, 62),
    (35, 43, 51, 59), (33, 41, 48, 56), (32, 39, 46, 53), (30, 37, 43, 50), (29, 35, 41, 48), (27, 33, 39, 45),
    (26, 31, 37, 43), (24, 30, 35, 41), (23, 28, 33, 39), (22, 27, 32, 37), (21, 26, 30, 35), (20, 24, 29, 33),
    (19, 23, 27, 31), (18, 22, 26, 30), (17, 21, 25, 28), (16, 20, 23, 27), (15, 19, 22, 25), (14, 18, 21, 24),
    (14, 17, 20, 23), (13, 16, 19, 22), (12, 15, 18, 21), (12, 14, 17, 20), (11, 14, 16, 19), (11, 13, 15, 18),
    (10, 12, 15, 17), (10, 12, 14, 16), (9, 11, 13, 15), (9, 11, 12, 14), (8, 10, 12, 14), (8, 9, 11, 13),
    (7, 9, 11, 12), (7, 9, 10, 12), (7, 8, 10, 11), (6, 8, 9, 11), (6, 7, 9, 10), (6, 7, 8, 9), (2, 2, 2, 2))
TRANS_LPS = (0, 0, 1, 2, 2, 4, 4, 5, 6, 7, 8, 9, 9, 11, 11, 12, 13, 13, 15, 15, 16, 16, 18, 18, 19, 19, 21, 21, 22,
             22, 23, 24, 24, 25, 26, 26, 27, 27, 28, 29, 29, 30, 30, 30, 31, 32, 32, 33, 33, 33, 34, 34, 35, 35, 35,
             36, 36, 36, 37, 37, 37, 38, 38, 63)


class Context:
    """One CABAC context, from its initValue at a slice QP (9.3.2.2)."""

    def __init__(self, init_value, qp=26):
        slope, offset = init_value >> 4, init_value & 15
        m, n = slope * 5 - 45, (offset << 3) - 16
        state = max(1, min(126, ((m * max(0, min(51, qp))) >> 4) + n))
        self.mps = 1 if state > 63 else 0
        self.state = state - 64 if self.mps else 63 - state


class Cabac:
    """The arithmetic encoder (9.3.4 of H.264, the same engine in H.265) writing into a BitWriter."""

    def __init__(self, writer):
        self.writer = writer
        self.start()

    def start(self):
        self.low, self.range, self.first, self.outstanding = 0, 510, True, 0

    def _put(self, bit):
        if self.first:
            self.first = False
        else:
            self.writer.bit(bit)
        while self.outstanding:
            self.writer.bit(1 - bit)
            self.outstanding -= 1

    def _renorm(self):
        while self.range < 256:
            if self.low < 256:
                self._put(0)
            elif self.low >= 512:
                self.low -= 512
                self._put(1)
            else:
                self.low -= 256
                self.outstanding += 1
            self.range <<= 1
            self.low <<= 1

    def decision(self, context, value):
        lps = RANGE_LPS[context.state][(self.range >> 6) & 3]
        self.range -= lps
        if value != context.mps:
            self.low += self.range
            self.range = lps
            if context.state == 0:
                context.mps = 1 - context.mps
            context.state = TRANS_LPS[context.state]
        else:
            context.state = min(context.state + 1, 62)
        self._renorm()

    def terminate(self, value):
        """A terminating bin; 1 ends the arithmetic code (the last bit written is a 1, then the stream is free)."""
        self.range -= 2
        if value:
            self.low += self.range
            self.range = 2
            self._renorm()
            self._put((self.low >> 9) & 1)
            self.writer.bits(((self.low >> 7) & 3) | 1, 2)
        else:
            self._renorm()


PART_MODE_INIT = 184  # part_mode's first bin in I slices (Table 9-11)


def encoder_parameters(width, height):
    """(VPS, SPS, PPS) of a Main-profile stream of this size: 16 x 16 coding tree blocks, PCM allowed, no SAO, no
    deblocking (PCM pictures, no reference pictures needed). The height and width are padded to 16 and cropped."""
    full_w, full_h = -(-width // 16) * 16, -(-height // 16) * 16

    def ptl(writer):
        writer.bits(0, 2)            # general_profile_space
        writer.bit(0)                # general_tier_flag: Main tier
        writer.bits(1, 5)            # general_profile_idc: Main
        writer.bits(0x60000000, 32)  # compatible with Main (1) and Main 10 (2)
        writer.bits(0b1001, 4)       # progressive, not interlaced, not non-packed, frame only
        writer.bits(0, 44)           # the other constraint flags
        writer.bits(93, 8)           # general_level_idc: 3.1

    vps = BitWriter()
    vps.bits(0, 4)                   # vps_video_parameter_set_id
    vps.bit(1)                       # vps_base_layer_internal_flag
    vps.bit(1)                       # vps_base_layer_available_flag
    vps.bits(0, 6)                   # vps_max_layers_minus1
    vps.bits(0, 3)                   # vps_max_sub_layers_minus1
    vps.bit(1)                       # vps_temporal_id_nesting_flag
    vps.bits(0xFFFF, 16)             # vps_reserved_0xffff_16bits
    ptl(vps)
    vps.bit(1)                       # vps_sub_layer_ordering_info_present_flag
    vps.ue(0)                        # vps_max_dec_pic_buffering_minus1
    vps.ue(0)                        # vps_max_num_reorder_pics
    vps.ue(0)                        # vps_max_latency_increase_plus1
    vps.bits(0, 6)                   # vps_max_layer_id
    vps.ue(0)                        # vps_num_layer_sets_minus1
    vps.bit(0)                       # vps_timing_info_present_flag
    vps.bit(0)                       # vps_extension_flag
    vps.trailing()

    sps = BitWriter()
    sps.bits(0, 4)                   # sps_video_parameter_set_id
    sps.bits(0, 3)                   # sps_max_sub_layers_minus1
    sps.bit(1)                       # sps_temporal_id_nesting_flag
    ptl(sps)
    sps.ue(0)                        # sps_seq_parameter_set_id
    sps.ue(1)                        # chroma_format_idc: 4:2:0
    sps.ue(full_w)                   # pic_width_in_luma_samples
    sps.ue(full_h)                   # pic_height_in_luma_samples
    if (full_w, full_h) != (width, height):
        sps.bit(1)                   # conformance_window_flag (in chroma units)
        sps.ue(0)
        sps.ue((full_w - width) // 2)
        sps.ue(0)
        sps.ue((full_h - height) // 2)
    else:
        sps.bit(0)
    sps.ue(0)                        # bit_depth_luma_minus8
    sps.ue(0)                        # bit_depth_chroma_minus8
    sps.ue(0)                        # log2_max_pic_order_cnt_lsb_minus4
    sps.bit(1)                       # sps_sub_layer_ordering_info_present_flag
    sps.ue(0)                        # sps_max_dec_pic_buffering_minus1
    sps.ue(0)                        # sps_max_num_reorder_pics
    sps.ue(0)                        # sps_max_latency_increase_plus1
    sps.ue(1)                        # log2_min_luma_coding_block_size_minus3: 16
    sps.ue(0)                        # log2_diff_max_min_luma_coding_block_size: CTB 16
    sps.ue(0)                        # log2_min_luma_transform_block_size_minus2: 4
    sps.ue(2)                        # log2_diff_max_min_luma_transform_block_size: 16
    sps.ue(0)                        # max_transform_hierarchy_depth_inter
    sps.ue(0)                        # max_transform_hierarchy_depth_intra
    sps.bit(0)                       # scaling_list_enabled_flag
    sps.bit(0)                       # amp_enabled_flag
    sps.bit(0)                       # sample_adaptive_offset_enabled_flag
    sps.bit(1)                       # pcm_enabled_flag
    sps.bits(7, 4)                   # pcm_sample_bit_depth_luma_minus1: 8 bits
    sps.bits(7, 4)                   # pcm_sample_bit_depth_chroma_minus1: 8 bits
    sps.ue(1)                        # log2_min_pcm_luma_coding_block_size_minus3: 16
    sps.ue(0)                        # log2_diff_max_min_pcm_luma_coding_block_size
    sps.bit(1)                       # pcm_loop_filter_disabled_flag
    sps.ue(0)                        # num_short_term_ref_pic_sets
    sps.bit(0)                       # long_term_ref_pics_present_flag
    sps.bit(0)                       # sps_temporal_mvp_enabled_flag
    sps.bit(0)                       # strong_intra_smoothing_enabled_flag
    sps.bit(0)                       # vui_parameters_present_flag
    sps.bit(0)                       # sps_extension_present_flag
    sps.trailing()

    pps = BitWriter()
    pps.ue(0)                        # pps_pic_parameter_set_id
    pps.ue(0)                        # pps_seq_parameter_set_id
    pps.bit(0)                       # dependent_slice_segments_enabled_flag
    pps.bit(0)                       # output_flag_present_flag
    pps.bits(0, 3)                   # num_extra_slice_header_bits
    pps.bit(0)                       # sign_data_hiding_enabled_flag
    pps.bit(0)                       # cabac_init_present_flag
    pps.ue(0)                        # num_ref_idx_l0_default_active_minus1
    pps.ue(0)                        # num_ref_idx_l1_default_active_minus1
    pps.se(0)                        # init_qp_minus26
    pps.bit(0)                       # constrained_intra_pred_flag
    pps.bit(0)                       # transform_skip_enabled_flag
    pps.bit(0)                       # cu_qp_delta_enabled_flag
    pps.se(0)                        # pps_cb_qp_offset
    pps.se(0)                        # pps_cr_qp_offset
    pps.bit(0)                       # pps_slice_chroma_qp_offsets_present_flag
    pps.bit(0)                       # weighted_pred_flag
    pps.bit(0)                       # weighted_bipred_flag
    pps.bit(0)                       # transquant_bypass_enabled_flag
    pps.bit(0)                       # tiles_enabled_flag
    pps.bit(0)                       # entropy_coding_sync_enabled_flag
    pps.bit(0)                       # pps_loop_filter_across_slices_enabled_flag
    pps.bit(1)                       # deblocking_filter_control_present_flag
    pps.bit(0)                       # deblocking_filter_override_enabled_flag
    pps.bit(1)                       # pps_deblocking_filter_disabled_flag
    pps.bit(0)                       # pps_scaling_list_data_present_flag
    pps.bit(0)                       # lists_modification_present_flag
    pps.ue(0)                        # log2_parallel_merge_level_minus2
    pps.bit(0)                       # slice_segment_header_extension_present_flag
    pps.bit(0)                       # pps_extension_present_flag
    pps.trailing()
    return _nal(NAL_VPS, bytes(vps.bytes)), _nal(NAL_SPS, bytes(sps.bytes)), _nal(NAL_PPS, bytes(pps.bytes))


def encode_idr(width, height, luma, cb, cr):
    """One IDR picture (one slice) of PCM coding units from 8-bit planes (luma width x height, chroma half each way;
    padded to whole 16 x 16 blocks by repeating the last row/column)."""
    full_w, full_h = -(-width // 16) * 16, -(-height // 16) * 16

    def padded(plane, plane_w, plane_h, want_w, want_h):
        rows = [bytes(plane[row * plane_w:(row + 1) * plane_w]) for row in range(plane_h)]
        rows = [row + row[-1:] * (want_w - plane_w) for row in rows]
        rows += [rows[-1]] * (want_h - plane_h)
        return rows

    y_rows = padded(luma, width, height, full_w, full_h)
    c_w, c_h = (width + 1) // 2, (height + 1) // 2
    cb_rows = padded(cb, c_w, c_h, full_w // 2, full_h // 2)
    cr_rows = padded(cr, c_w, c_h, full_w // 2, full_h // 2)
    writer = BitWriter()
    writer.bit(1)                    # first_slice_segment_in_pic_flag
    writer.bit(0)                    # no_output_of_prior_pics_flag
    writer.ue(0)                     # slice_pic_parameter_set_id
    writer.ue(2)                     # slice_type: I
    writer.se(0)                     # slice_qp_delta
    writer.trailing()                # byte_alignment(): a 1, then zeros
    cabac = Cabac(writer)
    part_mode = Context(PART_MODE_INIT)
    blocks = [(x, y) for y in range(0, full_h, 16) for x in range(0, full_w, 16)]
    for number, (x, y) in enumerate(blocks):
        cabac.decision(part_mode, 1)  # part_mode: PART_2Nx2N
        cabac.terminate(1)            # pcm_flag
        writer.align_zero()           # pcm_alignment_zero_bit
        writer.raw(b"".join(row[x:x + 16] for row in y_rows[y:y + 16]))
        cx, cy = x // 2, y // 2
        writer.raw(b"".join(row[cx:cx + 8] for row in cb_rows[cy:cy + 8]))
        writer.raw(b"".join(row[cx:cx + 8] for row in cr_rows[cy:cy + 8]))
        cabac.start()                 # the arithmetic coder starts anew after PCM samples (9.3.2.5)
        last = number == len(blocks) - 1
        cabac.terminate(1 if last else 0)  # end_of_slice_segment_flag
    writer.align_zero()               # the flush's last bit was the stop bit (rbsp_slice_segment_trailing_bits)
    return _nal(NAL_IDR_W_RADL, bytes(writer.bytes))


class H265:
    """What the camera gateway needs of H.265 (see video.H264): parameter sets in the `hvc1` init segment only."""
    name = "H265"
    parameter_types = PARAMETER_TYPES
    dropped = PARAMETER_TYPES + (NAL_AUD,)
    inband = False
    nal_type = staticmethod(nal_type)
    is_keyframe = staticmethod(is_keyframe)

    @staticmethod
    def ready(parameters):
        return all(kind in parameters for kind in PARAMETER_TYPES)

    @staticmethod
    def init(parameters):
        return init_segment(parameters[NAL_VPS], parameters[NAL_SPS], parameters[NAL_PPS])

    @staticmethod
    def codec(parameters):
        return codec_string(parameters[NAL_SPS])

    @staticmethod
    def ordered(parameters):
        return [parameters[kind] for kind in PARAMETER_TYPES]
