#!/usr/bin/env node
/**
 * 以 TypeDoc 生成瀏覽器端模組參考。
 *
 * 預設寫入 typedoc.json 的 out（Docs/reference/web）；--check 只生成到暫存
 * 目錄並比對已提交內容，供漂移測試使用。只涵蓋 web/js，不包含 Testing/ui
 * 的 Node 測試工具。
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Application } from 'typedoc';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
process.chdir(ROOT);
const EXPECTED_TYPEDOC = '0.28.20';
let typedocVersion = '';
try {
  typedocVersion = JSON.parse(fs.readFileSync(
    path.join(ROOT, 'node_modules', 'typedoc', 'package.json'), 'utf8')).version;
} catch {
  throw new Error('找不到 typedoc；請先執行 npm ci');
}
if (typedocVersion !== EXPECTED_TYPEDOC) {
  throw new Error(
    `TypeDoc ${typedocVersion} 與 package.json 固定的 ${EXPECTED_TYPEDOC} 不符；請執行 npm ci`,
  );
}
if (typeof Application.bootstrapWithPlugins !== 'function') {
  throw new Error(`TypeDoc ${typedocVersion} 不支援 bootstrapWithPlugins；請執行 npm ci`);
}
const config = JSON.parse(fs.readFileSync('typedoc.json', 'utf8'));
const output = path.resolve(ROOT, config.out);
const temporary = fs.mkdtempSync(path.join(os.tmpdir(), 'obn-typedoc-'));
const check = process.argv.includes('--check');

/** 遞迴列出目錄中的檔案，回傳相對路徑。 */
function listFiles(directory) {
  if (!fs.existsSync(directory)) return [];
  const result = [];
  for (const entry of fs.readdirSync(directory, { withFileTypes: true })) {
    const full = path.join(directory, entry.name);
    if (entry.isDirectory()) result.push(...listFiles(full).map(name => path.join(entry.name, name)));
    else result.push(entry.name);
  }
  return result.sort();
}

/** 比對兩個生成目錄；回傳差異說明。 */
function differences(expected, actual) {
  const expectedFiles = listFiles(expected);
  const actualFiles = listFiles(actual);
  const problems = [];
  for (const name of expectedFiles.filter(name => !actualFiles.includes(name)))
    problems.push(`缺少 ${name}`);
  for (const name of actualFiles.filter(name => !expectedFiles.includes(name)))
    problems.push(`多出 ${name}`);
  for (const name of expectedFiles.filter(name => actualFiles.includes(name))) {
    const before = fs.readFileSync(path.join(expected, name));
    const after = fs.readFileSync(path.join(actual, name));
    if (!before.equals(after)) problems.push(`內容不同 ${name}`);
  }
  return problems;
}

try {
  const app = await Application.bootstrapWithPlugins({ ...config, out: temporary });
  const project = await app.convert();
  if (!project) throw new Error('TypeDoc 沒有產生專案');
  await app.generateDocs(project, temporary);
  if (check) {
    if (!fs.existsSync(output)) throw new Error(`缺少生成目錄：${path.relative(ROOT, output)}`);
    const problems = differences(output, temporary);
    if (problems.length) {
      console.error(`前端參考已漂移（${problems.length} 項）：`);
      for (const problem of problems.slice(0, 20)) console.error(`- ${problem}`);
      process.exitCode = 1;
    } else {
      console.log('前端參考與程式註解一致');
    }
  } else {
    fs.rmSync(output, { recursive: true, force: true });
    fs.cpSync(temporary, output, { recursive: true });
    console.log(`已更新 ${path.relative(ROOT, output)}`);
  }
} finally {
  fs.rmSync(temporary, { recursive: true, force: true });
}
