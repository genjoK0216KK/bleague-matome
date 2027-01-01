// Run with node --test tests/test_next_preview.cjs
const {test}=require('node:test'), assert=require('node:assert/strict');
const vm=require('node:vm'), fs=require('node:fs');
const code=fs.readFileSync(require.resolve('../next-preview.js'),'utf8');
const start='2027-01-02T14:05:00+09:00', end='2027-01-03T00:00:00+09:00';
function setup(at,deadline=end,home=false){
 const phase={textContent:'試合前 ／ 今季平均 EFF'}, rows=[{hidden:false},{hidden:false}], notes=[];
 let now=Date.parse(at)-1, tick;
 const box={dataset:{previewValidUntil:deadline,...(home?{}:{previewStart:start})},
 querySelector:s=>s==='.phase-label'?phase:null, querySelectorAll:()=>rows,
 insertAdjacentElement:(_,el)=>notes.push(el)};
 vm.runInNewContext(code,{document:{querySelectorAll:()=>[box],createElement:()=>({setAttribute(){}})},
 Date:{now:()=>now,parse:Date.parse},setTimeout:(fn,ms)=>{tick=()=>{now+=ms;fn()}}});
 return {advance:()=>tick(),check(label,hidden){
 assert.equal(phase.textContent,label);
 assert.ok(rows.every(r=>r.hidden===hidden));
 assert.equal(notes.length,Number(hidden));
 if(hidden&&!home)assert.match(notes[0].textContent,/開催日が終わったか、資料の有効期限を過ぎたため/);
 }};
}
const pre='試合前 ／ 今季平均 EFF', day='試合当日 ／ 今季平均 EFF', expired='次戦情報 ／ 再確認待ち';
test('初戦直前',()=>setup(start).check(pre,false));
test('初戦開始後も一覧と選手表を表示',()=>{const p=setup(start);p.advance();p.check(day,false)});
test('翌日0時の前後',()=>{const p=setup(end);p.check(day,false);p.advance();p.check(expired,true)});
test('取得36時間が先に来る場合',()=>{
 const limit=new Date(Date.parse('2027-01-01T00:00:00+09:00')+36*3600000).toISOString();
 const p=setup(limit,limit);p.check(pre,false);p.advance();p.check(expired,true);
});
test('トップは初戦開始で期限切れ',()=>{const p=setup(start,start,true);p.advance();p.check(expired,true)});
