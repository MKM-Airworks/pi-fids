const test=require('node:test'),assert=require('node:assert/strict');
const {validValue}=require('../pifids/static/manager-controls.js');
test('locale-independent dates preserve ISO values and reject impossible dates',()=>{
 for(const value of ['2026-11-30','2026-12-01','2028-02-29',''])assert.equal(validValue(value),true,value);
 for(const value of ['2026-02-29','2026-04-31','2026-13-01','2026/11/30','30/11/2026','2026-11-30T12:30:00','invalid'])assert.equal(validValue(value),false,value);
});
test('clock control accepts local ISO date/time without changing timezones',()=>{
 for(const value of ['2026-11-30T00:00:00','2026-11-30T23:59:59','2026-11-30T12:34'])assert.equal(validValue(value,'datetime-local'),true,value);
 for(const value of ['2026-11-30','2026-11-30T24:00:00','2026-11-30T12:60:00','2026-11-30T12:00:60'])assert.equal(validValue(value,'datetime-local'),false,value);
});
test('calendar respects seasonal preview date boundaries',()=>{
 assert.equal(validValue('2026-12-01','date','2026-12-01','2027-03-31'),true);
 assert.equal(validValue('2027-03-31','date','2026-12-01','2027-03-31'),true);
 assert.equal(validValue('2026-11-30','date','2026-12-01','2027-03-31'),false);
 assert.equal(validValue('2027-04-01','date','2026-12-01','2027-03-31'),false);
});
