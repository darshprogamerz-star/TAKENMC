const crypto = require('node:crypto');
const { EmbedBuilder } = require('discord.js');

const MAX_JSON_BYTES = 10 * 1024 * 1024;
const MAX_IMAGE_BYTES = 7 * 1024 * 1024;
const ALLOWED_IMAGE_TYPES = new Map([
  ['image/png', 'png'],
  ['image/jpeg', 'jpg'],
  ['image/webp', 'webp']
]);

function sendJson(response, statusCode, data) {
  response.writeHead(statusCode, {
    'content-type': 'application/json; charset=utf-8',
    'cache-control': 'no-store',
    'x-content-type-options': 'nosniff'
  });
  response.end(JSON.stringify(data));
}

function readJsonBody(request) {
  return new Promise((resolve, reject) => {
    const declaredLength = Number(request.headers['content-length'] || 0);
    if (declaredLength > MAX_JSON_BYTES) {
      reject(Object.assign(new Error('Request body is too large.'), { statusCode: 413 }));
      request.resume();
      return;
    }

    const chunks = [];
    let totalBytes = 0;
    let tooLarge = false;
    request.on('data', (chunk) => {
      totalBytes += chunk.length;
      if (totalBytes > MAX_JSON_BYTES) {
        tooLarge = true;
        chunks.length = 0;
        request.resume();
        return;
      }
      if (!tooLarge) chunks.push(chunk);
    });
    request.on('end', () => {
      if (tooLarge) {
        reject(Object.assign(new Error('Request body is too large.'), { statusCode: 413 }));
        return;
      }
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString('utf8')));
      } catch {
        reject(Object.assign(new Error('Request body must be valid JSON.'), { statusCode: 400 }));
      }
    });
    request.on('error', reject);
  });
}

function getImage(body) {
  const supplied = typeof body.screenshotBase64 === 'string'
    ? body.screenshotBase64
    : typeof body.screenshot === 'string' ? body.screenshot : '';
  if (!supplied) throw Object.assign(new Error('Add the screenshot as screenshotBase64.'), { statusCode: 400 });

  // Accept a data URL or raw base64, but only allow known image formats and strict base64 characters.
  const dataUrlMatch = supplied.match(/^data:(image\/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=\r\n]+)$/i);
  const mimeType = dataUrlMatch ? dataUrlMatch[1].toLowerCase() : String(body.screenshotMimeType || 'image/png').toLowerCase();
  const encoded = dataUrlMatch ? dataUrlMatch[2] : supplied;
  if (!ALLOWED_IMAGE_TYPES.has(mimeType) || !/^[A-Za-z0-9+/=\r\n]+$/.test(encoded)) {
    throw Object.assign(new Error('Screenshot must be a PNG, JPEG, or WEBP image encoded as base64.'), { statusCode: 400 });
  }

  const normalized = encoded.replace(/\s/g, '');
  const approximateBytes = Math.floor(normalized.length * 3 / 4);
  if (!normalized || approximateBytes > MAX_IMAGE_BYTES) {
    throw Object.assign(new Error(`Screenshot is too large. Maximum decoded image size is ${MAX_IMAGE_BYTES / 1024 / 1024} MB.`), { statusCode: 413 });
  }
  const buffer = Buffer.from(normalized, 'base64');
  if (!buffer.length || buffer.length > MAX_IMAGE_BYTES || buffer.toString('base64').replace(/=+$/, '') !== normalized.replace(/=+$/, '')) {
    throw Object.assign(new Error('Screenshot base64 data is invalid or too large.'), { statusCode: 400 });
  }
  verifyImageSignature(buffer, mimeType);
  return { buffer, extension: ALLOWED_IMAGE_TYPES.get(mimeType) };
}

function verifyImageSignature(buffer, expectedMimeType) {
  let detectedMimeType = null;
  if (buffer.subarray(0, 8).equals(Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]))) detectedMimeType = 'image/png';
  else if (buffer[0] === 0xff && buffer[1] === 0xd8 && buffer[2] === 0xff) detectedMimeType = 'image/jpeg';
  else if (buffer.toString('ascii', 0, 4) === 'RIFF' && buffer.toString('ascii', 8, 12) === 'WEBP') detectedMimeType = 'image/webp';
  if (detectedMimeType !== expectedMimeType) {
    throw Object.assign(new Error('The uploaded file contents do not match the declared image type.'), { statusCode: 400 });
  }
}

function safeText(value, maxLength = 100) {
  return String(value || '').replace(/[\u0000-\u001f\u007f]/g, ' ').trim().slice(0, maxLength);
}

function authorized(request, expectedSecret) {
  const header = request.headers.authorization || '';
  const match = header.match(/^Bearer\s+(.+)$/i);
  if (!match || !expectedSecret) return false;
  const supplied = Buffer.from(match[1]);
  const expected = Buffer.from(expectedSecret);
  return supplied.length === expected.length && crypto.timingSafeEqual(supplied, expected);
}

async function handlePaymentProof(request, response, client, { secret, channelId }) {
  if (request.method !== 'POST') {
    response.setHeader('allow', 'POST');
    return sendJson(response, 405, { error: 'Use POST for payment proof submissions.' });
  }
  if (!secret || !channelId) {
    console.error('[Payment Proof] PAYMENT_WEBHOOK_SECRET or PAYMENT_CHANNEL_ID is not configured.');
    request.resume();
    return sendJson(response, 503, { error: 'Payment proof endpoint is not configured.' });
  }
  if (!authorized(request, secret)) {
    request.resume();
    return sendJson(response, 401, { error: 'Unauthorized.' });
  }
  if (!String(request.headers['content-type'] || '').toLowerCase().includes('application/json')) {
    request.resume();
    return sendJson(response, 415, { error: 'Content-Type must be application/json.' });
  }

  try {
    const body = await readJsonBody(request);
    if (!body || typeof body !== 'object' || Array.isArray(body)) {
      return sendJson(response, 400, { error: 'Request JSON must be an object.' });
    }
    const username = safeText(body.username, 64);
    if (!username) return sendJson(response, 400, { error: 'username is required.' });

    const { buffer, extension } = getImage(body);
    const channel = await client.channels.fetch(channelId);
    if (!channel || !channel.isTextBased() || typeof channel.send !== 'function') {
      console.error('[Payment Proof] Configured payment channel is missing or cannot receive messages.');
      return sendJson(response, 503, { error: 'Payment channel is unavailable.' });
    }

    const embed = new EmbedBuilder()
      .setColor(0x2B2D31)
      .setTitle('New Payment Proof')
      .addFields(
        { name: 'Minecraft Username', value: username, inline: true },
        { name: 'Payment Reference', value: safeText(body.paymentId || body.reference || 'Not provided', 100), inline: true }
      )
      .setImage(`attachment://payment-proof.${extension}`)
      .setTimestamp();

    const sent = await channel.send({
      embeds: [embed],
      files: [{ attachment: buffer, name: `payment-proof.${extension}` }],
      allowedMentions: { parse: [] }
    });
    return sendJson(response, 201, { ok: true, messageId: sent.id });
  } catch (error) {
    const statusCode = Number.isInteger(error.statusCode) ? error.statusCode : 500;
    if (statusCode >= 500) console.error('[Payment Proof] Submission failed:', error);
    return sendJson(response, statusCode, { error: statusCode === 500 ? 'Could not deliver the proof to Discord.' : error.message });
  }
}

module.exports = { handlePaymentProof };
