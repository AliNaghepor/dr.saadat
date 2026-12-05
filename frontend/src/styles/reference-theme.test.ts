import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

const css = readFileSync(new URL('./reference-theme.css', import.meta.url), 'utf8');
const app = readFileSync(new URL('../App.tsx', import.meta.url), 'utf8');
const settings = readFileSync(new URL('../pages/SettingsPage.tsx', import.meta.url), 'utf8');

test('reference appearance keeps the workspace light and navigation deep indigo', () => {
  assert.match(css, /--app-bg:\s*#E9E8F8/i);
  assert.match(css, /--sidebar-bg:\s*#1B2045/i);
  assert.match(css, /--surface-1:\s*#FCFBFF/i);
  assert.match(css, /--primary:\s*#6D54D9/i);
  assert.match(css, /\.app-sidebar[\s\S]*?linear-gradient/);
  assert.match(css, /\.app-header[\s\S]*?linear-gradient/);
});

test('login screen receives the reference card, input, and violet action treatment', () => {
  assert.match(css, /\.app-auth-screen[\s\S]*?#E9E8F8/i);
  assert.match(css, /\.app-auth-screen > \.relative\.z-10[\s\S]*?#FCFBFF/i);
  assert.match(css, /button\[type='submit'\][\s\S]*?#765BE7/i);
});

test('application and settings use the reference appearance as the default migration target', () => {
  assert.match(app, /saved === 'soft-slate' \|\| saved === 'royal-navy' \? 'midnight-lavender'/);
  assert.match(app, /: 'midnight-lavender'\);/);
  assert.match(settings, /id: 'midnight-lavender', name: 'سرمه‌ای و یاسی'/);
  assert.match(settings, /return 'midnight-lavender';/);
});
