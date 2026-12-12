import test from 'node:test';
import assert from 'node:assert/strict';
import { quoteTreatment } from './treatmentQuote';

test('quotes the insurer alternative using the remaining cap and ceiling Rial rounding',()=>{
  assert.deepEqual(quoteTreatment(10000,8000,'10.00',7000),{franchise:800,insurance:7000,patient:3000});
  assert.deepEqual(quoteTreatment(1000,809,'2.50',10000),{franchise:21,insurance:788,patient:212});
});
test('does not present a quote for a tariff above the treatment price',()=>{
  assert.equal(quoteTreatment(1000,1100,10,7000),null);
  assert.equal(quoteTreatment(1000,1000,101,7000),null);
  assert.deepEqual(quoteTreatment(0,0,10,200),{franchise:0,insurance:0,patient:0});
});
