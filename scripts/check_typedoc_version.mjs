#!/usr/bin/env node
/**
 * 阻擋 npm audit fix --force 把 TypeDoc 降級成不相容版本。
 *
 * 根目錄的 TypeDoc 只用於生成 Docs/reference/web，版本與生成腳本 API 綁定。
 * npm audit 對 minimatch 的建議會降級 typedoc 0.28.20 → 0.23.25；這會讓
 * bootstrapWithPlugins 消失。不要把這個專案的 audit 建議當成可自動套用的修正。
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const EXPECTED = '0.28.20';
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const packageJson = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'));
const lockfile = JSON.parse(fs.readFileSync(path.join(ROOT, 'package-lock.json'), 'utf8'));
const declared = packageJson.devDependencies?.typedoc;
const locked = lockfile.packages?.['node_modules/typedoc']?.version;

if (declared !== EXPECTED || locked !== EXPECTED) {
  console.error(`TypeDoc 版本必須固定為 ${EXPECTED}，目前 package.json=${declared}、lock=${locked}。`);
  console.error('這通常是 npm audit fix --force 造成的降級；請還原後重新安裝：');
  console.error('  git checkout -- package.json package-lock.json');
  console.error('  npm ci');
  process.exit(1);
}
