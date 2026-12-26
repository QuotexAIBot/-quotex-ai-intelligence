// Production build with esbuild + the Tailwind CSS v4 compiler.  API_URL=https://your-backend npm run build
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { copyFile, mkdir, readFile, readdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const { compile } = require('tailwindcss');
await mkdir(path.join(root, 'dist'), { recursive: true });

await build({
  entryPoints: [path.join(root, 'src/main.tsx')], bundle: true, minify: true, format: 'iife', jsx: 'automatic',
  outfile: path.join(root, 'dist/app.js'), target: 'es2022', logLevel: 'warning',
  nodePaths: (process.env.NODE_PATH || '').split(path.delimiter).filter(Boolean),
  define: { 'process.env.NODE_ENV': '"production"', __API_URL__: JSON.stringify((process.env.API_URL || '').replace(/\/$/, '')) },
});

// Collect candidate class names from the sources and let Tailwind emit only what exists.
const files = (await readdir(path.join(root, 'src'), { recursive: true })).filter(f => f.endsWith('.tsx'));
const words = new Set();
for (const f of files) for (const w of (await readFile(path.join(root, 'src', f), 'utf8')).split(/[\s'"`{}<>=;]+/)) words.add(w);
const compiler = await compile(await readFile(path.join(root, 'src/styles.css'), 'utf8'), {
  base: root,
  loadStylesheet: async (id) => {
    const file = require.resolve(id === 'tailwindcss' ? 'tailwindcss/index.css' : id);
    return { path: file, base: path.dirname(file), content: await readFile(file, 'utf8') };
  },
});
await writeFile(path.join(root, 'dist/app.css'), compiler.build([...words]));
await copyFile(path.join(root, 'index.html'), path.join(root, 'dist/index.html'));
console.log('Built frontend/dist');
