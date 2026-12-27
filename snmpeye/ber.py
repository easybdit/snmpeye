"""The small part of ASN.1 BER that SNMP v1 and v2c need (RFC 1157, RFC 3416).

Decoding is strict about lengths, because trap packets come from the network:
every malformed packet raises BerError and nothing else.
"""

from __future__ import annotations

INTEGER = 0x02
OCTET_STRING = 0x04
NULL = 0x05
OID = 0x06
SEQUENCE = 0x30
IP_ADDRESS = 0x40
COUNTER32 = 0x41
GAUGE32 = 0x42
TIME_TICKS = 0x43
OPAQUE = 0x44
COUNTER64 = 0x46
NO_SUCH_OBJECT = 0x80
NO_SUCH_INSTANCE = 0x81
END_OF_MIB_VIEW = 0x82

GET = 0xA0
GET_NEXT = 0xA1
RESPONSE = 0xA2
TRAP_V1 = 0xA4
GET_BULK = 0xA5
INFORM = 0xA6
TRAP_V2 = 0xA7

MISSING = {
    NO_SUCH_OBJECT: "No Such Object available on this agent at this OID",
    NO_SUCH_INSTANCE: "No Such Instance currently exists at this OID",
    END_OF_MIB_VIEW: "No more variables left in this MIB View",
}


class BerError(ValueError):
    """The bytes are not a valid BER value."""


def tlv(tag: int, body: bytes) -> bytes:
    n = len(body)
    if n < 0x80:
        return bytes((tag, n)) + body
    size = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes((tag, 0x80 | len(size))) + size + body


def encode_int(value: int, tag: int = INTEGER) -> bytes:
    return tlv(tag, value.to_bytes(value.bit_length() // 8 + 1, "big", signed=True))


def encode_oid(oid: str) -> bytes:
    try:
        arcs = [int(x) for x in oid.strip(".").split(".")]
    except ValueError as exc:
        raise BerError(f"not a numeric OID: {oid!r}") from exc
    if len(arcs) < 2 or min(arcs) < 0 or arcs[0] > 2 or (arcs[0] < 2 and arcs[1] > 39):
        raise BerError(f"not a valid OID: {oid!r}")
    out = bytearray()
    for arc in [arcs[0] * 40 + arcs[1], *arcs[2:]]:
        chunk = [arc & 0x7F]
        arc >>= 7
        while arc:
            chunk.append(0x80 | (arc & 0x7F))
            arc >>= 7
        out += bytes(reversed(chunk))
    return tlv(OID, bytes(out))


def read(data: bytes, pos: int = 0) -> tuple[int, bytes, int]:
    """Read one value. Returns (tag, body, position after it)."""
    if pos + 2 > len(data):
        raise BerError("truncated value")
    tag, length = data[pos], data[pos + 1]
    pos += 2
    if length & 0x80:
        size = length & 0x7F
        if not 1 <= size <= 4 or pos + size > len(data):
            raise BerError("bad length")
        length = int.from_bytes(data[pos:pos + size], "big")
        pos += size
    if pos + length > len(data):
        raise BerError("truncated value")
    return tag, data[pos:pos + length], pos + length


def expect(data: bytes, pos: int, wanted: int) -> tuple[bytes, int]:
    tag, body, end = read(data, pos)
    if tag != wanted:
        raise BerError(f"expected tag {wanted:#x}, got {tag:#x}")
    return body, end


def decode_int(body: bytes, signed: bool = True) -> int:
    if not body or len(body) > 9:
        raise BerError("bad integer")
    return int.from_bytes(body, "big", signed=signed)


def decode_oid(body: bytes) -> str:
    if not body or body[-1] & 0x80:
        raise BerError("bad OID")
    arcs, value = [], 0
    for byte in body:
        value = (value << 7) | (byte & 0x7F)
        if value > 0xFFFFFFFFFF:
            raise BerError("bad OID")
        if not byte & 0x80:
            arcs.append(value)
            value = 0
    first = min(arcs[0] // 40, 2)
    return ".".join(str(a) for a in [first, arcs[0] - first * 40, *arcs[1:]])


def text(body: bytes) -> str:
    """Octets as text when they are printable, otherwise as hex ("00 1A 2B"), like net-snmp."""
    trimmed = body.rstrip(b"\x00") if len(body) != 6 else body  # six octets may be a MAC address
    try:
        value = trimmed.decode("utf-8")
    except UnicodeDecodeError:
        return body.hex(" ").upper()
    if all(ch.isprintable() or ch in "\r\n\t" for ch in value):
        return value
    return body.hex(" ").upper()


def value_text(tag: int, body: bytes) -> str:
    """One variable's value as text. Numbers stay plain numbers (TimeTicks in 1/100 s)."""
    if tag == INTEGER:
        return str(decode_int(body))
    if tag in (COUNTER32, GAUGE32, TIME_TICKS, COUNTER64):
        return str(decode_int(body, signed=False))
    if tag == OID:
        return "." + decode_oid(body)
    if tag == IP_ADDRESS and len(body) == 4:
        return ".".join(str(b) for b in body)
    if tag == NULL:
        return ""
    if tag in MISSING:
        return MISSING[tag]
    if tag == OCTET_STRING:
        return text(body)
    return body.hex(" ").upper()


def decode_varbinds(data: bytes) -> list[tuple[str, int, bytes]]:
    """The variable list of a PDU as (oid, tag, body)."""
    out, pos = [], 0
    while pos < len(data):
        item, pos = expect(data, pos, SEQUENCE)
        name, end = expect(item, 0, OID)
        tag, body, _ = read(item, end)
        out.append((decode_oid(name), tag, body))
    return out
