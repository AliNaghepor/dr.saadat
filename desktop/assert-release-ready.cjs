const fs = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');

const root = path.resolve(__dirname, '..');
const required = [
  'desktop/package-lock.json',
  'frontend/package.json',
  'artifacts/offline/offline-prerequisites.manifest.json',
  'scripts/installer/Install-ClinicRuntime.ps1',
  'scripts/installer/Invoke-ClinicRuntimeInstaller.ps1',
  'scripts/installer/ClinicRuntime.Common.psm1',
  'scripts/installer/Test-OfflinePrerequisiteBundle.ps1',
  'scripts/installer/Remove-ClinicRuntime.ps1',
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
