"use client";

import Link from "next/link";
import { useTranslations } from "next-intl";

import { Banner } from "@/components/ui/banner";
import { Button } from "@/components/ui/button";
import { ApiError, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/auth/context";
import { useOrder } from "@/lib/orders/api";

import { CancelArea } from "./cancel-area";
import { OrderDetailView } from "./order-detail-view";

/** Screen S18 (UC09.2, UC10): one of the Customer's orders, with the way to cancel it. */
export function OrderScreen({ code }: { code: string }) {
  const t = useTranslations("orders");
  const errors = useTranslations("errors");
  const { user } = useSession();
  const order = useOrder(code, user?.role === "CUSTOMER" ? null : undefined);
  if (!user) return null;

  const back = (
    <Link href="/account/orders" className="w-fit text-small underline underline-offset-4">
      {t("backToList")}
    </Link>
  );
  if (user.role !== "CUSTOMER") {
    return (
      <div className="flex flex-col gap-4">
        <h1 className="text-title-mobile md:text-title">{t("code", { code })}</h1>
        <Banner tone="info">{t("customersOnly")}</Banner>
      </div>
    );
  }
  if (order.isPending) {
    return (
      <p role="status" className="text-small text-muted">
        {t("loading")}
      </p>
    );
  }
  if (order.error) {
    // Another customer's order looks like none at all (plan C5 rule 6).
    const missing = order.error instanceof ApiError && order.error.status === 404;
    return (
      <div className="flex flex-col items-start gap-4">
        {back}
        <Banner tone={missing ? "info" : "danger"}>
          {missing ? t("notFound") : `${t("loadFailed")} ${errorMessage(errors, order.error)}`}
        </Banner>
        {missing ? null : (
          <Button variant="outline" size="sm" onClick={() => void order.refetch()}>
            {t("retry")}
          </Button>
        )}
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-4">
      {back}
      <OrderDetailView detail={order.data} onReviewed={() => void order.refetch()}>
        <CancelArea detail={order.data} onChanged={() => void order.refetch()} />
      </OrderDetailView>
    </div>
  );
}
