const { app, BrowserWindow, ipcMain, session } = require('electron');
const { randomUUID, createHash, X509Certificate, createPrivateKey } = require('node:crypto');
const fs = require('node:fs');
const { spawnSync } = require('node:child_process');
const http = require('node:http');
const https = require('node:https');
const path = require('node:path');
const { hasTrustedRendererOrigin, isTrustedRendererUrl, desktopLogoutHeaders, sameRuntimeOrigin, localApiRedirect, trustedProxyHeaders } = require('./request-origin.cjs');

let mainWindow = null;
let localServer = null;
let localOrigin = null;
let initialRuntimeConfig = null;

const MIME_TYPES = {
  '.css': 'text/css; charset=utf-8',
  '.html': 'text/html; charset=utf-8',
  '.ico': 'image/x-icon',
  '.jpeg': 'image/jpeg',
  '.jpg': 'image/jpeg',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.svg': 'image/svg+xml',
  '.txt': 'text/plain; charset=utf-8',
  '.webp': 'image/webp',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
};

function runtimeConfigPath() {
  if (!app.isPackaged && process.env.DR_SAADAT_RUNTIME_CONFIG) {
    return path.resolve(process.env.DR_SAADAT_RUNTIME_CONFIG);
  }
  return path.join(process.env.ProgramData || 'C:\\ProgramData', 'SaadatClinic', 'config', 'client.json');
}

function decryptDeviceKey(protectedBytes) {
  if (process.platform !== 'win32') throw new Error('Windows DPAPI is required.');
  const executable = path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
  const command = "Add-Type -AssemblyName System.Security; " +
    "$inputBytes=[Convert]::FromBase64String([Console]::In.ReadToEnd()); " +
    "$plain=[Security.Cryptography.ProtectedData]::Unprotect($inputBytes,$null,[Security.Cryptography.DataProtectionScope]::CurrentUser); " +
    "try { [Console]::Write([Convert]::ToBase64String($plain)) } finally { [Array]::Clear($plain,0,$plain.Length) }";
  const result = spawnSync(executable, ['-NoLogo','-NoProfile','-NonInteractive','-Command',command], {
    input: protectedBytes.toString('base64'), encoding:'utf8', windowsHide:true, timeout:5000, maxBuffer:131072,
  });
  if (result.status !== 0 || !result.stdout || !/^[A-Za-z0-9+/=]+$/.test(result.stdout)) throw new Error('Device credential unavailable.');
  return Buffer.from(result.stdout,'base64');
}

function readRuntimeConfig() {
  let raw;
  try {
    raw = JSON.parse(fs.readFileSync(runtimeConfigPath(), 'utf8'));
  } catch {
    return { mode: 'unconfigured', apiBaseUrl: null };
  }

  if (!raw || !['host', 'client'].includes(raw.mode) || typeof raw.apiBaseUrl !== 'string') {
    throw new Error('Clinic runtime configuration is invalid.');
  }

  let parsed;
  try {
    parsed = new URL(raw.apiBaseUrl);
  } catch {
    throw new Error('Clinic API address is invalid.');
  }

  if (parsed.username || parsed.password || parsed.search || parsed.hash || parsed.pathname !== '/') {
    throw new Error('Clinic API address must be an origin without credentials, path, query, or fragment.');
  }

  if (raw.mode === 'host') {
    const loopbackHosts = new Set(['127.0.0.1', 'localhost']);
    if (parsed.protocol !== 'http:' || !loopbackHosts.has(parsed.hostname)) {
      throw new Error('Host API must use HTTP on loopback only.');
    }
  } else if (parsed.protocol !== 'https:') {
    throw new Error('Client API connections must use HTTPS.');
  }

  let ca;
  let caSha256 = null;
  if (raw.caSha256 !== undefined) {
    if (raw.mode !== 'client' || typeof raw.caSha256 !== 'string' || !/^[a-f0-9]{64}$/.test(raw.caSha256)) throw new Error('Invalid clinic CA configuration.');
    const caPath = path.join(path.dirname(runtimeConfigPath()), 'lan-ca-' + raw.caSha256 + '.pem');
    const info = fs.lstatSync(caPath);
    if (!info.isFile() || info.isSymbolicLink() || info.size > 65536) throw new Error('Invalid clinic CA file.');
    ca = fs.readFileSync(caPath);
    if (createHash('sha256').update(ca).digest('hex') !== raw.caSha256 || !new X509Certificate(ca).ca) throw new Error('Clinic CA verification failed.');
    caSha256 = raw.caSha256;
  }
  let cert, key, deviceFingerprint = null, deviceKeyDigest = null;
  if (raw.mode === 'client') {
    const deviceRoot = path.join(process.env.LOCALAPPDATA || app.getPath('userData'), 'SaadatClinic', 'device-credentials');
    const deviceConfig = JSON.parse(fs.readFileSync(path.join(deviceRoot, 'device.json'), 'utf8'));
    if (deviceConfig.origin !== parsed.origin || !/^[a-f0-9]{64}$/.test(deviceConfig.fingerprint)) throw new Error('Invalid device enrollment.');
    const credential = path.join(deviceRoot, deviceConfig.fingerprint);
    const readCredential = name => {
      const file = path.join(credential, name);
      const info = fs.lstatSync(file);
      if (!info.isFile() || info.isSymbolicLink() || info.size > 65536) throw new Error('Invalid device credential file.');
      return fs.readFileSync(file);
    };
    cert = readCredential('client.pem');
    const protectedKey = readCredential('client-key.dpapi');
    deviceKeyDigest = createHash('sha256').update(protectedKey).digest('hex');
    const leaf = new X509Certificate(cert);
    deviceFingerprint = createHash('sha256').update(leaf.raw).digest('hex');
    if (initialRuntimeConfig) {
      if (initialRuntimeConfig.deviceFingerprint !== deviceFingerprint || initialRuntimeConfig.deviceKeyDigest !== deviceKeyDigest) throw new Error('Device credential changed; restart required.');
      key = initialRuntimeConfig.key;
    } else {
      key = decryptDeviceKey(protectedKey);
    }
    if (leaf.ca || deviceFingerprint !== deviceConfig.fingerprint || !leaf.checkPrivateKey(createPrivateKey(key)) ||
        Date.now() < Date.parse(leaf.validFrom) || Date.now() >= Date.parse(leaf.validTo)) throw new Error('Invalid or expired device credential.');
  }
  return { mode: raw.mode, apiBaseUrl: parsed.origin, caSha256, ca, cert, key, deviceFingerprint, deviceKeyDigest };
}

function sendJson(response, statusCode, payload) {
  const body = Buffer.from(JSON.stringify(payload));
  response.writeHead(statusCode, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': body.length,
    'cache-control': 'no-store',
    'x-content-type-options': 'nosniff',
  });
  response.end(body);
}

function proxyApiRequest(request, response) {
  if (!hasTrustedRendererOrigin(request, localOrigin)) {
    sendJson(response, 403, { error: { code: 'UNTRUSTED_RENDERER_ORIGIN', message: 'درخواست از مبدأ معتبر برنامه ارسال نشده است.' } });
    return;
  }

  let config;
  try {
    config = readRuntimeConfig();
  } catch (error) {
    sendJson(response, 503, { error: { code: 'API_CONFIGURATION_INVALID', message: 'تنظیمات اتصال یا گواهی دستگاه معتبر نیست؛ با مسئول نصب تماس بگیرید.' } });
    return;
  }

  if (!config.apiBaseUrl) {
    sendJson(response, 503, {
      error: {
        code: 'API_NOT_CONFIGURED',
        message: 'اتصال به سرور مطب هنوز پیکربندی نشده است.',
      },
    });
    return;
  }

  if (!sameRuntimeOrigin(initialRuntimeConfig, config)) {
    sendJson(response, 503, { error: { code: 'API_RESTART_REQUIRED', message: 'آدرس Host تغییر کرده است؛ برنامه را ببندید و دوباره وارد شوید.' } });
    return;
  }
  const upstream = new URL(config.apiBaseUrl);
  let target;
  try {
    target = new URL(request.url, upstream);
  } catch {
    sendJson(response, 400, { error: { code: 'INVALID_REQUEST_TARGET', message: 'مسیر درخواست معتبر نیست.' } });
    return;
  }
  if (target.origin !== upstream.origin || !target.pathname.startsWith('/api/')) {
    sendJson(response, 404, { error: { code: 'NOT_FOUND', message: 'مسیر درخواست معتبر نیست.' } });
    return;
  }

  const headers = trustedProxyHeaders(request.headers, upstream);

  const transport = upstream.protocol === 'https:' ? https : http;
  const proxyRequest = transport.request({
    protocol: upstream.protocol,
    hostname: upstream.hostname,
    port: upstream.port || (upstream.protocol === 'https:' ? 443 : 80),
    method: request.method,
    path: target.pathname + target.search,
    headers,
    timeout: 30000,
    // Re-resolve the configured hostname on each connection. HTTPS keeps
    // normal CA and hostname verification; never trust a different origin.
    agent: false,
    ...(upstream.protocol === 'https:' ? { rejectUnauthorized: true, ...(config.ca ? { ca: config.ca } : {}), ...(config.cert ? { cert: config.cert, key: config.key } : {}) } : {}),
  }, (proxyResponse) => {
    const responseHeaders = { ...proxyResponse.headers };
    if (typeof responseHeaders.location === 'string') {
      const location = localApiRedirect(responseHeaders.location, upstream, localOrigin);
      if (!location) {
        proxyResponse.resume();
        sendJson(response, 502, { error: { code: 'API_REDIRECT_REFUSED', message: 'تغییر مقصد سرویس مطب مجاز نیست.' } });
        return;
      }
      responseHeaders.location = location;
    }
    responseHeaders['cache-control'] = 'no-store';
    proxyResponse.on('error', error => response.destroy(error));
    response.writeHead(proxyResponse.statusCode || 502, responseHeaders);
    proxyResponse.pipe(response);
  });

  proxyRequest.on('timeout', () => proxyRequest.destroy(new Error('Clinic API request timed out.')));
  proxyRequest.on('error', (error) => {
    if (response.headersSent) {
      response.destroy(error);
      return;
    }
    sendJson(response, 503, {
      error: {
        code: ['CERT_HAS_EXPIRED','ERR_TLS_CERT_ALTNAME_INVALID','DEPTH_ZERO_SELF_SIGNED_CERT','SELF_SIGNED_CERT_IN_CHAIN','UNABLE_TO_VERIFY_LEAF_SIGNATURE','UNABLE_TO_GET_ISSUER_CERT_LOCALLY'].includes(error.code) ? 'API_TLS_INVALID' : 'API_UNAVAILABLE',
        message: 'ارتباط با سرور مطب برقرار نشد. وضعیت سرویس میزبان را بررسی کنید.',
      },
    });
  });
  request.on('aborted', () => proxyRequest.destroy());
  response.on('close', () => { if (!response.writableEnded) proxyRequest.destroy(); });
  request.pipe(proxyRequest);
}

function resolveStaticFile(urlPath) {
  const appRoot = app.isPackaged
    ? path.join(process.resourcesPath, 'app')
    : path.resolve(__dirname, '..', 'frontend', 'dist');
  let requestedPath;
  try {
    requestedPath = decodeURIComponent(urlPath.split('?')[0]);
  } catch {
    return null;
  }
  const relativePath = requestedPath === '/' ? 'index.html' : requestedPath.replace(/^\/+/, '');
  const candidate = path.resolve(appRoot, relativePath);
  if (candidate !== appRoot && !candidate.startsWith(appRoot + path.sep)) return null;
  if (!fs.existsSync(candidate) || !fs.statSync(candidate).isFile()) {
    if (!path.extname(relativePath)) return path.join(appRoot, 'index.html');
    return null;
  }
  return candidate;
}

function createLocalServer() {
  return http.createServer((request, response) => {
    let requestUrl;
    try {
      requestUrl = new URL(request.url || '/', localOrigin || 'http://127.0.0.1');
    } catch {
      sendJson(response, 400, { error: { code: 'INVALID_REQUEST_TARGET', message: 'مسیر درخواست معتبر نیست.' } });
      return;
    }
    if (localOrigin && requestUrl.origin !== new URL(localOrigin).origin) {
      sendJson(response, 400, { error: { code: 'INVALID_REQUEST_TARGET', message: 'مقصد درخواست معتبر نیست.' } });
      return;
    }
    if (requestUrl.pathname === '/__desktop/health') {
      let config;
      try {
        config = readRuntimeConfig();
      } catch {
        config = { mode: 'invalid', apiBaseUrl: null };
      }
      sendJson(response, 200, { status: 'ok', mode: config.mode, apiConfigured: Boolean(config.apiBaseUrl) });
      return;
    }

    if (requestUrl.pathname === '/api' || requestUrl.pathname.startsWith('/api/')) {
      proxyApiRequest(request, response);
      return;
    }

    if (request.method !== 'GET' && request.method !== 'HEAD') {
      sendJson(response, 405, { error: { code: 'METHOD_NOT_ALLOWED', message: 'Method not allowed.' } });
      return;
    }

    const filePath = resolveStaticFile(request.url || '/');
    if (!filePath) {
      sendJson(response, 404, { error: { code: 'NOT_FOUND', message: 'File not found.' } });
      return;
    }

    const contentType = MIME_TYPES[path.extname(filePath).toLowerCase()] || 'application/octet-stream';
    response.writeHead(200, {
      'content-type': contentType,
      'content-length': fs.statSync(filePath).size,
      'cache-control': path.basename(filePath) === 'index.html' ? 'no-store' : 'public, max-age=31536000, immutable',
      'x-content-type-options': 'nosniff',
    });
    if (request.method === 'HEAD') response.end();
    else fs.createReadStream(filePath).pipe(response);
  });
}

function getSenderWindow(event) {
  if (event.senderFrame !== event.sender.mainFrame) return null;
  const window = BrowserWindow.fromWebContents(event.sender);
  if (!window || window !== mainWindow || window.isDestroyed()) return null;
  return window;
}

ipcMain.on('clinic-window:minimize', (event) => getSenderWindow(event)?.minimize());
ipcMain.on('clinic-window:toggle-maximize', (event) => {
  const window = getSenderWindow(event);
  if (!window) return;
  if (window.isMaximized()) window.unmaximize();
  else window.maximize();
});
ipcMain.on('clinic-window:close', (event) => getSenderWindow(event)?.close());

async function startLocalServer() {
  localServer = createLocalServer();
  await new Promise((resolve, reject) => {
    localServer.once('error', reject);
    localServer.listen(0, '127.0.0.1', () => {
      const address = localServer.address();
      if (!address || typeof address === 'string') {
        reject(new Error('Could not bind the desktop loopback server.'));
        return;
      }
      localOrigin = 'http://127.0.0.1:' + address.port;
      resolve();
    });
  });
}

async function logoutDesktopSession(desktopSession, origin, signal) {
  const url = origin + '/api/v1/auth/logout/';
  const cookies = await desktopSession.cookies.get({ url });
  if (signal.aborted) return;
  const headers = desktopLogoutHeaders(cookies, origin);
  if (!headers) return;
  // Only the local trusted proxy is contacted; do not follow redirects or
  // log any credentials. The backend invalidates just this session.
  const response = await fetch(url, { method: 'POST', headers, redirect: 'error', signal });
  if (response.body) await response.body.cancel();
}

async function createWindow() {
  // A fresh in-memory partition cannot inherit the old persistent cookie jar.
  const desktopSession = session.fromPartition('clinic-window-' + randomUUID());
  desktopSession.setPermissionRequestHandler((_webContents, _permission, callback) => callback(false));
  const preloadPath = path.join(__dirname, 'preload.cjs');
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1080,
    minHeight: 720,
    show: false,
    frame: false,
    autoHideMenuBar: true,
    backgroundColor: '#171821',
    webPreferences: {
      preload: preloadPath,
      session: desktopSession,
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      allowRunningInsecureContent: false,
    },
  });

  mainWindow.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  mainWindow.webContents.on('will-navigate', (event, url) => {
    if (!isTrustedRendererUrl(url, localOrigin)) event.preventDefault();
  });
  const window = mainWindow;
  let closing = false;
  let closeAllowed = false;
  window.on('close', (event) => {
    if (closeAllowed) return;
    event.preventDefault();
    if (closing) return;
    closing = true;
    window.hide();
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 2000);
    const deadline = new Promise(resolve => controller.signal.addEventListener('abort', resolve, { once: true }));
    // Local relaunch is protected even if logout fails, the Host is offline,
    // or the process crashes. Remote revocation is best effort on clean exit.
    void Promise.race([
      logoutDesktopSession(desktopSession, localOrigin, controller.signal).catch(() => undefined),
      deadline,
    ]).finally(() => {
      clearTimeout(timeout);
      controller.abort();
      closeAllowed = true;
      if (!window.isDestroyed()) window.close();
    });
  });
  mainWindow.once('ready-to-show', () => { if (!closing) window.show(); });
  mainWindow.on('closed', () => { mainWindow = null; });
  await mainWindow.loadURL(localOrigin + '/');
}

app.whenReady().then(async () => {
  session.defaultSession.setPermissionRequestHandler((_webContents, _permission, callback) => callback(false));
  try { initialRuntimeConfig = readRuntimeConfig(); } catch { initialRuntimeConfig = null; }
  await startLocalServer();
  await createWindow();
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) void createWindow();
  });
}).catch((error) => {
  console.error('Desktop startup failed:', error);
  app.quit();
});

app.on('will-quit', () => {
  if (localServer) localServer.close();
});
