/** The home Wi-Fi's password on its way to the Pi. The Pi's own setup Wi-Fi is open and the page is plain HTTP, where the
 * browser's own cryptography is switched off, so the page brings its own: whoever listens nearby reads nothing.
 * boot/wifi/server.py opens it. It does not tell a false Pi from the real one: see docs/dev/boot.md. */
import { chacha20poly1305 } from '@noble/ciphers/chacha.js';
import { x25519 } from '@noble/curves/ed25519.js';
import { hkdf } from '@noble/hashes/hkdf.js';
import { sha256 } from '@noble/hashes/sha2.js';

const text = new TextEncoder();
const base64 = (bytes: Uint8Array) => btoa(String.fromCharCode(...bytes));
const bytes = (value: string) => Uint8Array.from(atob(value), char => char.charCodeAt(0));

export interface Sealed { key: string; data: string }

export function seal(message: unknown, serverKey: string): Sealed {
  const server = bytes(serverKey);
  const secret = crypto.getRandomValues(new Uint8Array(32));  // new for every message, so the nonce may be constant
  const mine = x25519.getPublicKey(secret);
  const salt = new Uint8Array([...server, ...mine]);
  const key = hkdf(sha256, x25519.getSharedSecret(secret, server), salt, text.encode('perecix wifi setup 1'), 32);
  return { key: base64(mine), data: base64(chacha20poly1305(key, new Uint8Array(12)).encrypt(text.encode(JSON.stringify(message)))) };
}
