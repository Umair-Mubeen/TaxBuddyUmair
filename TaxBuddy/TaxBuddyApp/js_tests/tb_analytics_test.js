const fs=require('fs'), assert=require('assert');
const base=fs.readFileSync(require('path').join(__dirname,'..','templates','base.html'),'utf8');
const fnSrc=base.match(/window\.tbCleanUrl = (function \(u\) \{[\s\S]*?\n  \});/)[1];
global.location={href:'https://www.taxbuddyumair.com/ai-chat/s/AbCdEf123456789xyzQW/?q=my+cnic+42101&utm_source=fb',origin:'https://www.taxbuddyumair.com',pathname:'/ai-chat/s/AbCdEf123456789xyzQW/'};
const clean=eval('('+fnSrc+')');
let u=clean(); console.log(u);
assert(!u.includes('AbCdEf')); assert(!u.includes('cnic')); assert(u.includes('utm_source=fb'));
assert.strictEqual(clean('https://www.taxbuddyumair.com/search/?q=4210112345671'),'https://www.taxbuddyumair.com/search/');
// analytics harness
const sent=[]; global.window={gtag:(...a)=>sent.push(a)};
global.document={addEventListener(){},querySelector(){return null},documentElement:{}};
global.location={pathname:'/SalaryCalculator/',href:'https://www.taxbuddyumair.com/SalaryCalculator/',origin:'https://www.taxbuddyumair.com'};
global.MutationObserver=function(){this.observe=()=>{}};
eval(fs.readFileSync(require('path').join(__dirname,'..','static','dist','js','tb-analytics.js'),'utf8'));
window.tbTrack('calculator_submit',{calculator_name:'salary',tax_year:'2026-2027',income:250000,amount:'250000',target:'Rs 250000',method:'me@x.com'});
const p=sent[0][2]; console.log(JSON.stringify(sent[0]));
assert.deepStrictEqual(Object.keys(p).sort(),['calculator_name','page_type','tax_year']);
window.tbTrack('x',{tax_year:'250000'}); assert(!('tax_year' in sent[1][2]));
console.log('ALL JS TESTS PASS');
