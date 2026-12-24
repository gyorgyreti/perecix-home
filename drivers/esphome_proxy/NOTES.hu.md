# ESPHome Bluetooth-proxy – jegyzetek

[English version](NOTES.md)

Miért: a Triones LED-szalag (LEDBLE-14) messze lehet a vezérlő gépétől; a Home Assistant ilyenkor egy ESPHome
Bluetooth-proxyn (egy ESP32-n a szalag közelében) át éri el. Nálunk ugyanígy: a proxy saját eszköz, a rajta át hallott
Bluetooth-eszközök a saját meghajtójukkal, a proxyn át kapcsolódnak. A tulajdonos döntése (2026-12-10): ESPHome-proxy.

## Összehasonlítás

| | Home Assistant | ESPHome / aioesphomeapi | bleak-esphome | Shelly BLE proxy | Nálunk |
|---|---|---|---|---|---|
| Kapcsolat a proxyval | az `esphome` integráció (aioesphomeapi) | natív API, TCP 6053, sima vagy Noise | az aioesphomeapi kliensét használja | Shelly RPC / szkript, csak passzív | saját kód (`drivers/_core/ble_proxy.py`), sima és Noise; csomag nélkül (a `cryptography` megvan) |
| Felderítés | mDNS `_esphomelib._tcp` | – | – | – | mDNS `_esphomelib._tcp`, cím alapján is |
| Hirdetések | a `bluetooth` integráció szkennereként | `SubscribeBluetoothLEAdvertisements` (nyers: flags=1) | nyers hirdetések → bleak eszközök | passzív hirdetések | nyers hirdetések (a régi, feldolgozott formát is érti) |
| Aktív kapcsolat | a Bluetooth-integrációk bleak-kel, proxyn át | `BluetoothDeviceRequest` V3 (with / without cache) | BleakClient-backend | **nincs** (ezért nem jó a Trionesnek, SHELLY-19) | V3 cache nélkül; szolgáltatások, írás, értesítés (CCCD-írással REMOTE_CACHING-nél) |
| A legjobb proxy | a legerősebb jelű, szabad helyű | – | – | – | a legerősebb jelű, amelyik az utolsó 5 percben hallotta |
| Párosítás (bonding) | igen (`pair` / `unpair`) | `PAIR` / `UNPAIR` | igen | – | nem (EBP-08) |

## Protokoll (ismeretként: api.proto, aioesphomeapi `_frame_helper/noise.py`, bleak-esphome `backend/client.py`)

- **Keret, sima:** `0x00`, varint hossz, varint típus, protobuf. **Noise:** `0x01`, 2 bájtos hossz, titkosítva
  (2 bájt típus, 2 bájt hossz, protobuf).
- **Noise-kézfogás:** `Noise_NNpsk0_25519_ChaChaPoly_SHA256`, prológus `NoiseAPIInit\0\0`, a PSK az API-kulcs (base64,
  32 bájt). A kliens: `01 00 00` (üres hello) + egy keret `00` + az első üzenet; a proxy: egy keret `01` + név `\0` +
  MAC `\0` (a választott protokoll), majd egy keret `00` + a második üzenet (vagy nem nulla + magyarázat, pl.
  „Handshake MAC failure” rossz kulcsnál). A nonce 4 nulla bájt + 8 bájtos little-endian számláló. Ellenőrizve a
  cacophony tesztvektorain (`fixtures/noise_vector.json`, a Noise-specifikáció hivatalos vektorai).
- **Belépés:** `HelloRequest` (1) → `HelloResponse` (2); utána `AuthenticationRequest` (3) üres jelszóval, ahogy a HA
  (a régi firmware kéri, az új nem válaszol rá); `DeviceInfoRequest` (9) → `DeviceInfoResponse` (10): a
  `bluetooth_proxy_feature_flags` (15) mondja meg, tud-e aktív kapcsolatot (2) és távoli gyorsítótárat (4), nyers
  hirdetést (32).
- **Bluetooth:** `BluetoothDeviceRequest` (68: cím uint64, típus 5 = V3 cache nélkül, `has_address_type`, címtípus) →
  `BluetoothDeviceConnectionResponse` (69); `BluetoothGATTGetServicesRequest` (70) → `…ServicesResponse` (71)-ek, majd
  `…DoneResponse` (72); írás (75, válasz: 83), értesítés (78 → 84, az adatok: 79), leíró írása (77 → 83), hiba (82);
  szabad helyek (80 → 81). Az UUID két uint64 vagy egy rövid (16/32 bites) szám.
- **Életben tartás:** a proxy pinget küld (7), arra válaszolunk (8); ha 20 s-ig nem jön semmi, mi pingelünk.

## Bizonytalan (valódi proxyn még nem futott)

- Az ismétlődő uint64 mezők (UUID) „packed” és egyenkénti formáját is olvassuk; hogy az ESPHome melyiket küldi, a
  valódi proxyn derül ki.
- A címtípus: ha a hirdetés nem mondja meg, nyilvános címként kapcsolódunk.
- A szimulált vezérlőn a szimulált proxy hallotta szalag (a Shelly Range Extender mintájára) a szimulált hálózatra kerül,
  és ott a saját mockjával él; a teljes, proxyn átmenő utat egységteszt és integrációs teszt ellenőrzi (a valódi
  `ProxyLink` socketen át a szimulált proxyval, és a Triones saját kódja a proxyn át).
