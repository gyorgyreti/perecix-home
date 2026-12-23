"""A minimal protobuf codec for the drivers whose devices speak it (no generated code, no third-party library):
messages are {field number: value}; nested messages stay bytes until decoded."""


def _varint(value):
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def encode(message):
    """{field number: int | bool | str | bytes | dict | list} -> protobuf bytes (fields in number order)."""
    out = bytearray()
    for number in sorted(message):
        values = message[number] if isinstance(message[number], list) else [message[number]]
        for value in values:
            if isinstance(value, bool) or isinstance(value, int):
                out += _varint(number << 3) + _varint(int(value))
            else:
                data = encode(value) if isinstance(value, dict) else value.encode("utf-8") if isinstance(value, str) else value
                out += _varint(number << 3 | 2) + _varint(len(data)) + data
    return bytes(out)


def _read_varint(data, offset):
    result = shift = 0
    while True:
        byte = data[offset]
        offset += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, offset
        shift += 7


def decode(data):
    """protobuf bytes -> {field number: [int | bytes]}."""
    fields, offset = {}, 0
    while offset < len(data):
        tag, offset = _read_varint(data, offset)
        number, kind = tag >> 3, tag & 7
        if kind == 0:
            value, offset = _read_varint(data, offset)
        elif kind == 2:
            length, offset = _read_varint(data, offset)
            value, offset = data[offset:offset + length], offset + length
        elif kind == 5:
            value, offset = data[offset:offset + 4], offset + 4
        elif kind == 1:
            value, offset = data[offset:offset + 8], offset + 8
        else:
            raise ValueError("unknown protobuf wire type %d" % kind)
        fields.setdefault(number, []).append(value)
    return fields


def first(fields, number, default=None):
    return fields.get(number, [default])[0]


def text(value):
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else None
