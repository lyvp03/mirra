import { AccountFrame } from "@/components/account/account-frame";

// The account screens load their data in the browser (B5 2-1 point 5); the frame guards them.
export default function AccountLayout({ children }: LayoutProps<"/account">) {
  return <AccountFrame>{children}</AccountFrame>;
}
