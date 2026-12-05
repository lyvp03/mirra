// The administration data of the browser tests, checked against the contract, for the component
// tests.
import {
  customerDetailSchema,
  customerRowSchema,
  staffRowSchema,
  type CustomerDetail,
  type CustomerRow,
  type StaffRow,
} from "@/lib/admin/account-schemas";
import { reportSummarySchema, type ReportSummary } from "@/lib/admin/report-schemas";
import { settingItemSchema, sizeChartDetailSchema, type SettingItem, type SizeChartDetail } from "@/lib/admin/settings-schemas";
import {
  adminReviewSchema,
  lineReviewSchema,
  reviewSchema,
  type AdminReview,
  type LineReview,
  type Review,
} from "@/lib/reviews/schemas";

import * as data from "./administration-data.mjs";

export {
  ADMIN_ID,
  CUSTOMER_ID,
  INVITED_ID,
  ORDER_ID,
  pageOf,
  PRODUCT_ID,
  SIZE_CHART_ID,
  STAFF_ID,
  VARIANT_ID,
} from "./administration-data.mjs";

export const customerRow = (change: Partial<CustomerRow> = {}): CustomerRow =>
  customerRowSchema.parse(data.customerRow(change));
export const customerDetail = (change: Partial<CustomerDetail> = {}): CustomerDetail =>
  customerDetailSchema.parse(data.customerDetail(change));
export const staffRow = (change: Partial<StaffRow> = {}): StaffRow => staffRowSchema.parse(data.staffRow(change));
export const STAFF_ROWS: StaffRow[] = data.STAFF_ROWS.map((row) => staffRowSchema.parse(row));
export const settingItems = (): SettingItem[] => data.settingItems().map((item) => settingItemSchema.parse(item));
export const sizeChart = (change: Partial<SizeChartDetail> = {}): SizeChartDetail =>
  sizeChartDetailSchema.parse(data.sizeChart(change));
export const reportSummary = (change: Partial<ReportSummary> = {}): ReportSummary =>
  reportSummarySchema.parse(data.reportSummary(change));
export const review = (change: Partial<Review> = {}): Review => reviewSchema.parse(data.review(change));
export const adminReview = (change: Partial<AdminReview> = {}): AdminReview =>
  adminReviewSchema.parse(data.adminReview(change));
export const lineReview = (change: Partial<LineReview> = {}): LineReview =>
  lineReviewSchema.parse(data.lineReview(change));
