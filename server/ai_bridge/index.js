#!/usr/bin/env node
// Perecix Home's local bridge for Claude Desktop: the app talks MCP over stdio (one JSON-RPC message a line), this
// passes each message to the home's central (POST /api/v1/mcp on the local network, with the AI token) and its
// answer back. No logic of its own: the central decides everything (the AI levels, approvals, limits).
// Node's own modules only (Claude Desktop brings Node.js); nothing to install.
'use strict';

const readline = require('node:readline');

const rawAddress = String(process.env.GEORGE_HOME_URL || '').trim();
const rawToken = String(process.env.GEORGE_HOME_TOKEN || '').trim();
const address = rawAddress.replace(/\/+$/, '');
// What was pasted may carry more than the token (spaces, quotes, a label): the gh_… part is the token.
const token = (rawToken.match(/gh_[A-Za-z0-9_-]{20,}/) || [''])[0];
const TIMEOUT_MS = 20000;

// What the bridge got, for Claude Desktop's log (never the token itself: its length and first characters only).
process.stderr.write(`Perecix Home bridge: address ${address ? JSON.stringify(address) : 'missing'}; token ${
  rawToken ? `given (${rawToken.length} characters, starts with ${JSON.stringify(rawToken.slice(0, 3))})` : 'missing'}\n`);

function setupProblem() {
  if (!rawAddress) return 'The Perecix Home address is missing: set it in the extension\'s settings (e.g. http://192.168.0.10:8765).';
  if (!/^https?:\/\/[^\s/]+/.test(address)) return `The Perecix Home address is not an address: ${rawAddress} (it starts with http:// or https://).`;
  if (!rawToken) return 'The AI token is missing: paste it in the extension\'s settings (Perecix Home: Settings > Your own AI).';
  if (!token) return 'This is not a Perecix Home AI token: it starts with gh_. Make a new AI connection in Perecix Home (Settings > Your own AI) and paste its token.';
  return null;
}

function send(message) {
  process.stdout.write(JSON.stringify(message) + '\n');
}

function fail(id, message) {
  if (id !== undefined && id !== null) send({ jsonrpc: '2.0', id, error: { code: -32000, message } });
}

async function forward(message) {
  const problem = setupProblem();
  if (problem) return fail(message.id, problem);
  let response;
  try {
    response = await fetch(address + '/api/v1/mcp', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json', Authorization: 'Bearer ' + token },
      body: JSON.stringify(message),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch (error) {
    return fail(message.id, `Perecix Home cannot be reached at ${address} (${error.message}). Is this computer at home, on the same network?`);
  }
  if (response.status === 202) return; // a notification: nothing comes back
  let body = null;
  try { body = JSON.parse(await response.text()); } catch { /* not JSON */ }
  if (response.ok && body) return send(body);
  if (response.status === 401) return fail(message.id, 'Perecix Home did not accept the AI token: it expired or was revoked. Make a new one in Perecix Home.');
  return fail(message.id, (body && body.error) || `Perecix Home answered ${response.status}.`);
}

const lines = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
const pending = new Set();
let closed = false;
lines.on('line', line => {
  if (!line.trim()) return;
  let message;
  try {
    message = JSON.parse(line);
  } catch {
    return send({ jsonrpc: '2.0', id: null, error: { code: -32700, message: 'Parse error' } });
  }
  const work = forward(message).catch(error => fail(message.id, String(error && error.message || error)));
  pending.add(work);
  work.finally(() => {
    pending.delete(work);
    if (closed && !pending.size) process.exit(0);
  });
});
// Claude Desktop closed the pipe: the answers still on their way are written first.
lines.on('close', () => {
  closed = true;
  if (!pending.size) process.exit(0);
});
