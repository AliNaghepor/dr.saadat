import test, { afterEach, mock } from 'node:test';
import assert from 'node:assert/strict';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

const calls: unknown[]=[];
const movementCalls: unknown[]=[];
const itemCalls: unknown[]=[];
const item={id:7,code:'GLOVE',name:'دستکش',is_active:true};
const receipt={id:'mov-1',item:7,item_code:'GLOVE',item_name:'دستکش',warehouse:8,warehouse_code:'MAIN',kind:'inbound',signed_quantity:'10',movement_date:'2026-12-11',reason:'ورود آزمایشی'};
const issue={...receipt,id:'mov-2',kind:'outbound',signed_quantity:'-2',reason:'خروج آزمایشی'};
let grants=['inventory.stock.view'];
mock.module('../context/ClinicContext',{namedExports:{useClinic:()=>({currentUser:{apiPermissionCodes:grants}})}});
mock.module('../components/auth/ApiLicenseActivation',{namedExports:{useApiLicenseStatus:()=>null}});
mock.module('../api/inventory',{namedExports:{inventoryApi:{
  items:async(params:unknown)=>{itemCalls.push(params);return {count:1,next:null,results:[item]};},
  warehouses:async()=>[{id:8,name:'انبار اصلی',code:'MAIN'}],
  movements:async(params:unknown)=>{movementCalls.push(params);return {count:2,next:null,results:[receipt,issue]};},
  balances:async(params:unknown)=>{calls.push(params);return {count:0,next:null,results:[]};},
}}});
const {ApiInventoryPage}=await import('./ApiInventoryPage');
afterEach(()=>{cleanup();calls.length=0;itemCalls.length=0;movementCalls.length=0;grants=['inventory.stock.view'];});

test('inventory low and depleted use distinct server filters and reset the page', async()=>{
  render(<ApiInventoryPage/>);
  fireEvent.click(screen.getByRole('button',{name:'موجودی فعلی'}));
  await waitFor(()=>assert.equal(calls.length,1));
  assert.deepEqual(calls[0],{page:1,page_size:20,stock_state:undefined});
  fireEvent.click(screen.getByRole('button',{name:/رو به اتمام/}));
  await waitFor(()=>assert.deepEqual(calls.at(-1),{page:1,page_size:20,stock_state:'low'}));
  fireEvent.click(screen.getByRole('button',{name:/ناموجود/}));
  await waitFor(()=>assert.deepEqual(calls.at(-1),{page:1,page_size:20,stock_state:'depleted'}));
  assert.equal(screen.queryByRole('button',{name:'ثبت ورود'}),null);
});

test('can open inventory receipt directly from the page header',async()=>{
  grants.push('inventory.catalog.view','inventory.stock.receive','inventory.warehouse.view');
  render(<ApiInventoryPage/>);
  fireEvent.click(screen.getByRole('button',{name:'ثبت ورود'}));
  assert.ok(screen.getByRole('region',{name:'فرم عملیات انبار'}));
  fireEvent.click(screen.getByRole('button',{name:'بستن فرم'}));
  assert.equal(screen.queryByRole('region',{name:'فرم عملیات انبار'}),null);
});

test('movement search and filters use live server identifiers and render signed directions',async()=>{
  grants.push('inventory.catalog.view','inventory.warehouse.view');
  render(<ApiInventoryPage/>);
  await screen.findByText('ورود آزمایشی');
  assert.equal(screen.getByText('ورود',{selector:'.warehouse-movement-pill'}).classList.contains('is-inbound'),true);
  assert.equal(screen.getByText('خروج',{selector:'.warehouse-movement-pill'}).classList.contains('is-outbound'),true);
  fireEvent.change(screen.getByRole('searchbox',{name:'جست‌وجوی کالا'}),{target:{value:'GLOVE'}});
  await screen.findByRole('button',{name:/دستکش.*GLOVE/});
  assert.deepEqual(itemCalls.at(-1),{search:'GLOVE',page:1,page_size:10,include_inactive:true});
  fireEvent.click(screen.getByRole('button',{name:/دستکش.*GLOVE/}));
  await screen.findByRole('option',{name:/انبار اصلی/});
  fireEvent.change(screen.getByRole('combobox',{name:'انبار'}),{target:{value:'8'}});
  fireEvent.change(screen.getByRole('combobox',{name:'نوع گردش'}),{target:{value:'outbound'}});
  await waitFor(()=>assert.deepEqual(movementCalls.at(-1),{page:1,page_size:20,kind:'outbound',item_id:7,warehouse_id:8}));
  assert.deepEqual(calls.at(-1),{page:1,page_size:20,item_id:7,warehouse_id:8});
  fireEvent.click(screen.getByRole('button',{name:'هشدار موجودی'}));
  await waitFor(()=>assert.deepEqual(calls.at(-1),{page:1,page_size:20,stock_state:'low'}));
});
