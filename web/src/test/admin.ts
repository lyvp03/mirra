// The staff data of the browser tests, checked against the contract, for the component tests.
import {
  adminOrderDetailSchema,
  adminOrderSummarySchema,
  ledgerRowSchema,
  refundRowSchema,
  stockRowSchema,
  type AdminOrderDetail,
  type AdminOrderSummary,
  type LedgerRow,
  type RefundRow,
  type StockRow,
} from "@/lib/admin/schemas";
import { userSchema, type User } from "@/lib/auth/schemas";

import * as data from "./admin-data.mjs";

const MEDIA = "http://media.test";

export { ORDER_ID, pageOf, PAYMENT_ID, staffActions } from "./admin-data.mjs";

export const STAFF: User = userSchema.parse(data.STAFF_USER);
export const ADMIN: User = userSchema.parse(data.ADMIN_USER);

export const adminOrderSummary = (change: Partial<AdminOrderSummary> = {}): AdminOrderSummary =>
  adminOrderSummarySchema.parse(data.adminOrderSummary(MEDIA, change));

type DetailChange = Partial<Omit<AdminOrderDetail, "payment">> & {
  payment?: Partial<AdminOrderDetail["payment"]>;
};

export const adminOrderDetail = (change: DetailChange = {}, role: User["role"] = "STAFF"): AdminOrderDetail =>
  adminOrderDetailSchema.parse(data.adminOrderDetail(MEDIA, change, role));

export const refundRow = (change: Partial<RefundRow> = {}): RefundRow =>
  refundRowSchema.parse(data.refundRow(change));

export const stockRow = (change: Partial<StockRow> = {}): StockRow =>
  stockRowSchema.parse(data.stockRow(change));

export const STOCK_ROWS: StockRow[] = data.STOCK_ROWS.map((row) => stockRowSchema.parse(row));

export const ledgerRow = (change: Partial<LedgerRow> = {}): LedgerRow =>
  ledgerRowSchema.parse(data.ledgerRow(change));
