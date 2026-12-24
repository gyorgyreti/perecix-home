# ESPHome Bluetooth proxy – notes

[Magyar változat](NOTES.hu.md)

Why: the Triones LED strip (LEDBLE-14) may be far from the controller's machine; Home Assistant then reaches it through an ESPHome
Bluetooth proxy (on an ESP32 near the strip). The same with us: the proxy is a device of its own, and the
Bluetooth devices heard through it connect with their own driver, through the proxy. The owner's decision (2026-12-10): ESPHome proxy.

## Comparison

| | Home Assistant | ESPHome / aioesphomeapi | bleak-esphome | Shelly BLE proxy | Ours |
|---|---|---|---|---|---|
| Connection to the proxy | the `esphome` integration (aioesphomeapi) | native API, TCP 6053, plain or Noise | uses aioesphomeapi's client | Shelly RPC / script, passive only | our own code (`drivers/_core/ble_proxy.py`), plain and Noise; without a package (`cryptography` is there) |
| Discovery | mDNS `_esphomelib._tcp` | – | – | – | mDNS `_esphomelib._tcp`, by address too |
| Advertisements | as a scanner of the `bluetooth` integration | `SubscribeBluetoothLEAdvertisements` (raw: flags=1) | raw advertisements → bleak devices | passive advertisements | raw advertisements (it understands the old, processed form too) |
| Active connection | the Bluetooth integrations with bleak, through the proxy | `BluetoothDeviceRequest` V3 (with / without cache) | BleakClient backend | **none** (so it is no good for Triones, SHELLY-19) | V3 without cache; services, writing, notification (by writing the CCCD at REMOTE_CACHING) |
| The best proxy | the one with the strongest signal and a free place | – | – | – | the one with the strongest signal that heard it in the last 5 minutes |
| Pairing (bonding) | yes (`pair` / `unpair`) | `PAIR` / `UNPAIR` | yes | – | no (EBP-08) |

## Protocol (as knowledge: api.proto, aioesphomeapi `_frame_helper/noise.py`, bleak-esphome `backend/client.py`)

- **Frame, plain:** `0x00`, varint length, varint type, protobuf. **Noise:** `0x01`, 2-byte length, encrypted
  (2-byte type, 2-byte length, protobuf).
- **Noise handshake:** `Noise_NNpsk0_25519_ChaChaPoly_SHA256`, prologue `NoiseAPIInit\0\0`, the PSK is the API key (base64,
  32 bytes). The client: `01 00 00` (empty hello) + a frame `00` + the first message; the proxy: a frame `01` + name `\0` +
  MAC `\0` (the chosen protocol), then a frame `00` + the second message (or non-zero + an explanation, e.g.
  "Handshake MAC failure" with a wrong key). The nonce is 4 zero bytes + an 8-byte little-endian counter. Checked on
  cacophony's test vectors (`fixtures/noise_vector.json`, the official vectors of the Noise specification).
- **Signing in:** `HelloRequest` (1) → `HelloResponse` (2); then `AuthenticationRequest` (3) with an empty password, as HA does
  (old firmware asks for it, new firmware does not answer it); `DeviceInfoRequest` (9) → `DeviceInfoResponse` (10): its
  `bluetooth_proxy_feature_flags` (15) says whether it can do an active connection (2) and remote caching (4), raw
  advertisements (32).
- **Bluetooth:** `BluetoothDeviceRequest` (68: address uint64, type 5 = V3 without cache, `has_address_type`, address type) →
  `BluetoothDeviceConnectionResponse` (69); `BluetoothGATTGetServicesRequest` (70) → several `…ServicesResponse` (71), then
  `…DoneResponse` (72); writing (75, answer: 83), notification (78 → 84, the data: 79), writing a descriptor (77 → 83), error (82);
  free places (80 → 81). The UUID is two uint64 or a short (16/32-bit) number.
- **Keeping it alive:** the proxy sends a ping (7), we answer it (8); if nothing comes for 20 s, we ping.

## Uncertain (it has not run on a real proxy yet)

- We read both the "packed" and the one-by-one form of the repeated uint64 fields (UUID); which one ESPHome sends will turn out on a
  real proxy.
- The address type: if the advertisement does not say it, we connect as to a public address.
- On a simulated controller a strip heard by the simulated proxy (like the Shelly Range Extender) goes onto the simulated network,
  and lives there with its own mock; the whole way through the proxy is checked by a unit test and an integration test (the real
  `ProxyLink` over a socket with the simulated proxy, and Triones's own code through the proxy).
