import { apiRequest } from './client';
import type { ApiPage } from './patients';

export type InventoryUnit = { id: number; code: string; name: string; decimal_places: number; is_active: boolean };
export type InventoryWarehouse = { id: number; code: string; name: string; description: string; is_active: boolean };
export type InventoryItem = {
  id: number; code: string; name: string; category_code: string; category_label: string;
  unit: number; unit_code: string; unit_name: string; reorder_threshold: string; is_active: boolean;
};
export type InventoryBalance = {
  id: number; item: number; item_code: string; item_name: string; unit_code: string;
  warehouse: number; warehouse_code: string; current_quantity: string; below_reorder_threshold: boolean; updated_at: string;
};
export type InventoryMovement = {
  id: string; item: number; item_code: string; item_name: string; warehouse: number; warehouse_code: string;
  kind: string; quantity: string; signed_quantity: string; movement_date: string; reason: string;
  actor_username: string; actor_label_snapshot: string; created_at: string;
};

function query(params: Record<string, string | number | boolean | undefined>): string {
  const values = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) if (value !== undefined && value !== '') values.set(key, String(value));
  return values.size ? '?' + values.toString() : '';
}

export type InventoryItemInput = { code: string; name: string; category_code: string; category_label: string; unit_id: number; reorder_threshold: string };
export type StockMovementInput = { item_id: number; warehouse_id: number; quantity: string; movement_date: string; reason: string; idempotency_key: string };
export type StockTransferInput = Omit<StockMovementInput, 'warehouse_id' | 'movement_date'> & { from_warehouse_id: number; to_warehouse_id: number; transfer_date: string };

const post = <T>(path: string, input: unknown): Promise<T> =>
  apiRequest('api/v1/inventory/' + path, { method: 'POST', body: JSON.stringify(input) });

export const inventoryApi = {
  createUnit(input: { code: string; name: string; decimal_places: number }): Promise<InventoryUnit> { return post('units/', input); },
  createWarehouse(input: { code: string; name: string; description: string }): Promise<InventoryWarehouse> { return post('warehouses/', input); },
  createItem(input: InventoryItemInput): Promise<InventoryItem> { return post('items/', input); },
  updateItem(id: number, input: Partial<InventoryItemInput>): Promise<InventoryItem> {
    return apiRequest('api/v1/inventory/items/' + id + '/', { method: 'PATCH', body: JSON.stringify(input) });
  },
  deactivateItem(id: number): Promise<InventoryItem> { return post('items/' + id + '/', {}); },
  recordMovement(input: StockMovementInput & { kind: 'inbound' | 'outbound' }): Promise<InventoryMovement> { return post('movements/', input); },
  adjustStock(input: StockMovementInput & { direction: 'increase' | 'decrease' }): Promise<InventoryMovement> { return post('adjustments/', input); },
  transferStock(input: StockTransferInput): Promise<InventoryMovement[]> { return post('transfers/', input); },
  consumeForTreatment(input: StockMovementInput & { treatment_item_id: string }): Promise<InventoryMovement> { return post('treatment-consumptions/', input); },
  units(): Promise<InventoryUnit[]> { return apiRequest('api/v1/inventory/units/'); },
  warehouses(): Promise<InventoryWarehouse[]> { return apiRequest('api/v1/inventory/warehouses/'); },
  items(params: { page?: number; page_size?: number; search?: string; include_inactive?: boolean } = {}): Promise<ApiPage<InventoryItem>> {
    return apiRequest('api/v1/inventory/items/' + query(params));
  },
  balances(params: { page?: number; page_size?: number; item_id?: number; warehouse_id?: number; low_stock_only?: boolean; stock_state?: 'low' | 'depleted' } = {}): Promise<ApiPage<InventoryBalance>> {
    return apiRequest('api/v1/inventory/balances/' + query(params));
  },
  movements(params: { page?: number; page_size?: number; item_id?: number; warehouse_id?: number; kind?: string } = {}): Promise<ApiPage<InventoryMovement>> {
    return apiRequest('api/v1/inventory/movements/' + query(params));
  },
};
