import { redirect } from "next/navigation";

// The back office opens on the orders (A01).
export default function AdminPage() {
  redirect("/admin/orders");
}
