import { useTranslations } from "next-intl";

import type { OrderStatus, PaymentMethod, PaymentStatus } from "@/lib/orders/schemas";
import { PAYMENT_TONE, STATUS_TONE, type Tone } from "@/lib/orders/status";
import { cn } from "@/lib/utils";

const TONES: Record<Tone, string> = {
  neutral: "bg-surface text-muted",
  info: "bg-info-soft text-info",
  success: "bg-success-soft text-success",
  warning: "bg-warning/10 text-warning",
  danger: "bg-danger-soft text-danger",
};

/** A rounded state chip (B8 StatusChip). */
export function Pill({ tone, children }: { tone: Tone; children: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-badge px-2 py-0.5 text-caption font-medium whitespace-nowrap",
        TONES[tone],
      )}
    >
      <span aria-hidden className="size-1.5 rounded-full bg-current" />
      {children}
    </span>
  );
}

/** The state of an order, in words and a colour (S17, S18, S10). */
export function OrderStatusBadge({ status }: { status: OrderStatus }) {
  const t = useTranslations("orders.status");
  return <Pill tone={STATUS_TONE[status]}>{t(status)}</Pill>;
}

/** "COD · Chưa thanh toán": the method and the state of the payment. */
export function PaymentBadge({
  method,
  status,
}: {
  method: PaymentMethod;
  status: PaymentStatus;
}) {
  const t = useTranslations("orders");
  return (
    <Pill tone={PAYMENT_TONE[status]}>
      {t("detail.paymentLine", { method: t(`method.${method}`), status: t(`payment.${status}`) })}
    </Pill>
  );
}
