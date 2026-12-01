import fs from 'node:fs';
import path from 'node:path';
import { build } from 'esbuild';

const outDir = path.resolve('.output/chrome-mv3');
fs.rmSync(outDir, { recursive: true, force: true });
fs.mkdirSync(path.join(outDir, 'content-scripts'), { recursive: true });
fs.mkdirSync(path.join(outDir, 'popup'), { recursive: true });

await build({
  entryPoints: ['entrypoints/background.ts'],
  bundle: true,
  format: 'esm',
  target: 'es2022',
  outfile: path.join(outDir, 'background.js'),
});

await build({
  entryPoints: ['entrypoints/chaoxing.content.ts'],
  bundle: true,
  format: 'iife',
  target: 'es2022',
  outfile: path.join(outDir, 'content-scripts/chaoxing.js'),
});

await build({
  entryPoints: ['entrypoints/popup/main.ts'],
  bundle: true,
  format: 'esm',
  target: 'es2022',
  outfile: path.join(outDir, 'popup/main.js'),
});

const popupHtml = fs
  .readFileSync('entrypoints/popup/index.html', 'utf-8')
  .replace('./main.ts', './main.js');
fs.writeFileSync(path.join(outDir, 'popup/index.html'), popupHtml, 'utf-8');

const manifest = {
  manifest_version: 3,
  name: '校园信息聚合助手 - 学习通收件箱同步器',
  description:
    '后台静默拉取超星学习通（泛雅）收件箱作业与考试通知正文，自动同步至本地/云端校园信息聚合看板。',
  version: '0.1.0',
  permissions: ['alarms', 'storage'],
  host_permissions: [
    '*://*.chaoxing.com/*',
    'http://127.0.0.1/*',
    'http://localhost/*',
    'https://*/*',
  ],
  background: {
    service_worker: 'background.js',
    type: 'module',
  },
  action: {
    default_title: '学习通收件箱同步器',
    default_popup: 'popup/index.html',
  },
  content_scripts: [
    {
      matches: ['*://notice.chaoxing.com/*', '*://i.mooc.chaoxing.com/*'],
      js: ['content-scripts/chaoxing.js'],
      all_frames: true,
      run_at: 'document_idle',
    },
  ],
};

fs.writeFileSync(
  path.join(outDir, 'manifest.json'),
  JSON.stringify(manifest, null, 2),
  'utf-8',
);

console.log('✅ Edge Manifest V3 extension built at:', outDir);
