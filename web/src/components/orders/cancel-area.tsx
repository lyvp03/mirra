"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { Banner } from "@/components/ui/banner";
import { errorMessage } from "@/lib/api";
import type { OrderDetail } from "@/lib/orders/schemas";
import { OPEN_STATUSES } from "@/lib/orders/status";

import { CancelOrder } from "./cancel-order";

/**
 * Under the items of S18 and S10: "Hủy đơn" while the buyer may cancel (UC10), the way to
 * contact the shop once the order is confirmed (UC10 1a), nothing once the order is over.
 */
export function CancelArea({
  detail,
  orderToken = null,
  onChanged,
}: {
  detail: OrderDetail;
  orderToken?: string | null;
  /** Reads the order again (after a cancel, or a refusal that shows the state moved on). */
  onChanged: () => void;
}) {
  const t = useTranslations("orders.cancel");
  const errors = useTranslations("errors");
  // What the last attempt ended with: cancelled, or refused (the state had moved on).
  const [outcome, setOutcome] = useState<{ done: true } | { refused: unknown } | null>(null);
  if (outcome && "done" in outcome && detail.status === "CANCELLED") {
    return <Banner tone="info">{t("done")}</Banner>;
  }
  const refusal =
    outcome && "refused" in outcome ? (
      <Banner tone="danger">{errorMessage(errors, outcome.refused)}</Banner>
    ) : null;
  if (detail.can_cancel) {
    return (
      <div className="flex flex-col items-start gap-3">
        {refusal}
        <CancelOrder
          code={detail.code}
          orderToken={orderToken}
          onCancelled={() => {
            setOutcome({ done: true });
            onChanged();
          }}
          onRefused={(error) => {
            setOutcome({ refused: error });
            onChanged();
          }}
        />
      </div>
    );
  }
  if (OPEN_STATUSES.includes(detail.status)) {
    return (
      <div className="flex flex-col items-start gap-3">
        {refusal}
        <p className="text-small text-muted">{t("cannot")}</p>
      </div>
    );
  }
  return refusal;
}
