const fs = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const root = path.resolve(__dirname, '..');
const { assertSafeBuildPaths } = require('./build-path-security.cjs');

try {
  assertSafeBuildPaths([root, __dirname, process.cwd()]);
} catch {
  process.stderr.write('Windows installer build is blocked: use existing, accessible build paths without braces.\n');
  process.exit(1);
}

const required = [
  'desktop/package-lock.json',
  'frontend/package.json',
  'scripts/Refresh-OfflineBackendWheel.ps1',
  'artifacts/offline/license-policy.json',
  'artifacts/offline/offline-prerequisites.manifest.json',
  'scripts/installer/Install-ClinicRuntime.ps1',
  'scripts/installer/Invoke-ClinicRuntimeInstaller.ps1',
  'scripts/installer/ClinicRuntime.Common.psm1',
  'scripts/installer/Test-OfflinePrerequisiteBundle.ps1',
  'scripts/installer/Remove-ClinicRuntime.ps1',
  'scripts/installer/Read-ClinicSetupAuthorization.ps1',
  'scripts/installer/Prepare-LegacyLicenseMigration.ps1',
  'scripts/installer/Import-ClinicRevocations.ps1',
  'scripts/installer/Invoke-ClinicBackup.ps1',
  'scripts/installer/Enable-ClinicLan.ps1',
  'scripts/installer/Disable-ClinicLan.ps1',
  'scripts/installer/Set-ClinicClientTrust.ps1',
  'scripts/installer/Set-ClinicLanDevice.ps1',
  'scripts/installer/Set-ClinicClientDevice.ps1',
  'desktop/installer.nsh',
];

const missing = required.filter((relativePath) => !fs.existsSync(path.join(root, relativePath)));
if (missing.length > 0) {
  process.stderr.write(
    'Windows installer build is blocked. Missing release inputs:\n' +
    missing.map((item) => ' - ' + item).join('\n') +
    '\nThe Electron shell is not a distributable installer until all Host/Client setup and uninstall inputs exist.\n',
  );
  process.exit(1);
}

// Never package a stale or mock-mode frontend. npm run dist:win supplies
// npm_execpath; invoking its CLI through Node avoids Windows shell quoting.
const npmCli = process.env.npm_execpath;
if (!npmCli || !fs.existsSync(npmCli)) {
  process.stderr.write('Run this release check through npm run dist:win.\n');
  process.exit(1);
}

const releaseMode = process.env.DR_RELEASE_MODE || 'lab';
if (!['lab', 'production'].includes(releaseMode)) {
  process.stderr.write('DR_RELEASE_MODE must be lab or production.\n');
  process.exit(1);
}
if (releaseMode === 'lab') process.stdout.write('LAB BUILD: not approved for commercial delivery.\n');

// The release policy is public verification material, not private keys or
// per-installation credentials. Never silently choose commercial defaults.
try {
  const policyPath = path.join(root, 'artifacts/offline/license-policy.json');
  if (fs.statSync(policyPath).size > 16384) throw new Error('policy exceeds size limit');
  const policy = JSON.parse(fs.readFileSync(policyPath, 'utf8'));
  if (!policy || Array.isArray(policy) ||
      Object.keys(policy).sort().join(',') !== 'clock_tolerance_seconds,public_keys,revocation_maximum_lifetime_seconds' ||
      !Number.isInteger(policy.clock_tolerance_seconds) ||
      policy.clock_tolerance_seconds < 0 || policy.clock_tolerance_seconds > 999999999 ||
      !Number.isInteger(policy.revocation_maximum_lifetime_seconds) ||
      policy.revocation_maximum_lifetime_seconds < 1 ||
      policy.revocation_maximum_lifetime_seconds > 31536000 ||
      !policy.public_keys || typeof policy.public_keys !== 'object' ||
      Array.isArray(policy.public_keys) || !Object.keys(policy.public_keys).length) {
    throw new Error('invalid or incomplete vendor release policy');
  }
  if (releaseMode === 'production' && (policy.revocation_maximum_lifetime_seconds !== 31536000 || Object.keys(policy.public_keys).some(id => /(?:^|[-_.:])(test|lab|dev|poc)(?:$|[-_.:])/i.test(id)))) {
    throw new Error('Production requires the full annual policy and approved non-lab verification keys.');
  }
  for (const [id, value] of Object.entries(policy.public_keys)) {
    if (!/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/.test(id) ||
        typeof value !== 'string' || value.length !== 44 ||
        Buffer.from(value, 'base64').length !== 32 ||
        Buffer.from(value, 'base64').toString('base64') !== value) {
      throw new Error('invalid public verification key');
    }
  }
} catch {
  process.stderr.write('Windows installer build is blocked: configure valid vendor public keys and explicit clock tolerance. Production also requires the 365-day revocation policy and non-lab key IDs.\n');
  process.exit(1);
}

// Rebuild the backend wheel from this checkout, then recreate and verify the
// offline manifest. The build machine may need internet for setuptools;
// installation on the clinic machine remains offline.
process.stdout.write('Refreshing the offline backend wheel from current source.\n');
const backend = spawnSync('powershell.exe', [
  '-NoLogo', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
  '-File', path.join(root, 'scripts/Refresh-OfflineBackendWheel.ps1'),
], { cwd: root, stdio: 'inherit' });
if (backend.error || backend.status !== 0) {
  process.stderr.write('Windows installer build is blocked: backend wheel refresh failed.\n');
  process.exit(1);
}

process.stdout.write('Building fresh production API frontend.\n');
const build = spawnSync(process.execPath, [npmCli, 'run', 'build'], {
  cwd: path.join(root, 'frontend'),
  env: { ...process.env, NODE_ENV: 'production', VITE_DATA_MODE: 'api' },
  stdio: 'inherit',
});
if (build.error || build.status !== 0) {
  process.stderr.write('Windows installer build is blocked: production API frontend build failed.\n');
  if (build.error) process.stderr.write(build.error.message + '\n');
  process.exit(1);
}
if (!fs.existsSync(path.join(root, 'frontend/dist/index.html'))) {
  process.stderr.write('Windows installer build is blocked: frontend/dist/index.html is missing.\n');
  process.exit(1);
}
process.stdout.write('Windows installer release inputs are present.\n');
