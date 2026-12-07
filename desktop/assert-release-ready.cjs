const fs = require('node:fs');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const required = [
  'desktop/package-lock.json',
  'frontend/dist/index.html',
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
  process.exitCode = 1;
} else {
  process.stdout.write('Windows installer release inputs are present.\n');
}
