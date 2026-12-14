// Build an offline folder in a fresh location and keep only notices for actual inputs.
import {build,version} from 'esbuild';
import {copyFileSync,mkdirSync,readFileSync,readdirSync,writeFileSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

const root=fileURLToPath(new URL('../..',import.meta.url));
const here=fileURLToPath(new URL('.',import.meta.url));
if(process.argv.length!==3||version!=='0.28.2')throw Error('Use npm run example -- <new-directory> with the locked bundler.');
const dest=resolve(process.argv[2]);
mkdirSync(dest);
const info=await build({absWorkingDir:root,entryPoints:['examples/org-workspace/desk.tsx'],bundle:true,
  jsx:'automatic',outfile:join(dest,'desk.js'),metafile:true,minify:true,legalComments:'inline',target:'es2022',
  define:{'process.env.NODE_ENV':'"production"'}});
const dependencies=new Set(Object.keys(info.metafile.inputs)
  .filter(p=>p.startsWith('node_modules/')).map(p=>p.split('/')[1]));
const notices=[join(root,'LICENSE'),join(root,'NOTICE.md')];
for(const name of [...dependencies].sort()){
  const pkg=join(root,'node_modules',name);
  const files=readdirSync(pkg).filter(n=>/^(?:license|notice)(?:\.[a-z]+)?$/i.test(n));
  if(!files.length)throw Error('Add a reviewed notice for '+name);
  for(const file of files)notices.push(join(pkg,file));
  console.log(name,JSON.parse(readFileSync(join(pkg,'package.json'),'utf8')).version);
}
writeFileSync(join(dest,'NOTICES.txt'),notices.map(file=>file.slice(root.length)+'\n'+readFileSync(file,'utf8')).join('\n\n'));
for(const file of ['index.html','credits.txt'])copyFileSync(join(here,file),join(dest,file));
