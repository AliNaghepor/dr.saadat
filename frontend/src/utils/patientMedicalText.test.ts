import test from 'node:test';
import assert from 'node:assert/strict';
import { medicalTextPayload, medicalTextValues } from './patientMedicalText';

test('plain text editing preserves structured details of unchanged medical items', () => {
  const prior = {
    has_opg:true, confirmed_absent:['medications'],
    allergies:[{substance:'گرده',severity:'moderate',notes:'سابقهٔ ثبت‌شده'}],
    conditions:[{name:'فشار خون',diagnosed_on:'2020-03-20'}],
    medications:[],
  };
  const formatted = medicalTextValues(prior);
  const updated = medicalTextPayload(prior,{...formatted, allergies:formatted.allergies+'\nپنی‌سیلین', medications:'داروی نمونه'});
  assert.deepEqual(updated.allergies, [...prior.allergies,{substance:'پنی‌سیلین',severity:'unknown'}]);
  assert.deepEqual(updated.conditions, prior.conditions);
  assert.deepEqual(updated.medications,[{name:'داروی نمونه'}]);
  assert.deepEqual(updated.confirmed_absent,[]);
  assert.equal(updated.has_opg,true);
});
