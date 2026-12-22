import assert from 'node:assert/strict';
import {test} from 'node:test';
import {parseOrg,answerPictures,orgPictures,pictureParts} from '../src/org-workspace/tools.js';
import {plan,printHTML} from '../src/org-workspace/export.js';
import {readPicture} from '../src/org-workspace/pictures';

const png='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=';
const ref='![A single point][image 1]',def='[Image 1]: <'+png+'>';
const pair=ref+'\n\n'+def;
const drawings=(s:string)=>[...orgPictures(parseOrg(s)).values()].flat().filter(x=>x.image);
test('Resolve an embedded Markdown reference without altering surrounding text',()=>{
  const text='Before\r\n'+ref+'\r\nAfter\r\n\r\n'+def;
  const spans=answerPictures(text);
  assert.deepEqual(spans.map(x=>[x.lineStart,x.lineEnd,x.image?.alt]),[[2,2,'A single point'],[5,5,undefined]]);
  assert.deepEqual(pictureParts(text.split('\r\n'),1,spans).map(x=>x.image?.src||x.text),['Before',png,'After\n']);
  assert.equal(drawings(text)[0].image?.width,1);
  assert.equal(drawings('![Dot]('+png+')')[0].image?.alt,'Dot');
  assert.equal(drawings(def+'\n'+ref+'\n'+ref).length,2);
});
test('Reject unresolved, duplicate, remote and cross-section image definitions',()=>{
  for (const text of [ref,def,pair+'\n'+def,ref+'\n* Next\n'+def,ref+'\n[image 1]: <https://example.invalid/>',
    ref+'\n[image 1]: ./figure.png\n'+def,'ordinary '+pair,pair+' dishonest','# '+ref+'\n'+def,': '+ref+'\n: '+def])
    assert.equal(drawings(text).length,0,text.slice(0,40));
});
test('Separate fixed AI output from Python, input and literal examples',()=>{
  const output='\n\n#+RESULTS: ai\n: '+pair.replaceAll('\n','\n: ');
  const ai='#+begin_ai\n'+pair+'\n#+end_ai';
  assert.equal(drawings(ai+output).length,1);
  for(const name of ['ai','example','comment','src python','quote','src text']){
    const block='#+begin_'+name+'\n'+pair+'\n#+end_'+name.split(' ')[0];
    assert.equal(drawings(block).length,0);
    if(name!=='ai')assert.equal(drawings(block+output).length,0);
  }
  assert.equal(answerPictures('~~~python\n'+pair+'\n~~~').length,0);
});
test('Bound embedded data and keep image selection independent of the file resolver',()=>{
  assert.equal(answerPictures(Array(40).fill(png).join('\n')).length,24);
  for(const s of ['data:image/png;base64,AA==',png+'!',png.slice(0,-8),png.replace('AAAAEAAAAB','AABAAAAE'),
    'data:image/svg+xml,%zz','file:/secret','<img src=x>',png.repeat(6000)]) assert.equal(readPicture(s),undefined);
  const a=plan('* Show\n'+pair+'\n* Hide :noexport:\n'+pair+'\n* COMMENT Archive\n'+pair,'a.org',()=>{throw Error('No file allowed.');});
  assert.equal(a.embedded,1);assert.deepEqual(a.files,[]);
  assert.throws(()=>printHTML(a,{title:'Check'}),/Prepare the embedded/);
  const b=plan('* Hidden :noexport:\n'+pair+'\n* Visible\nOrdinary note','b.org');
  assert.equal(b.embedded,0);
  const html=printHTML(b,{title:'Only visible'}).html;
  assert(html.includes('Ordinary note')&&!html.includes('iVBOR'));
});
