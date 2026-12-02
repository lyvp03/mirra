import { redirect } from "next/navigation";

// "Tài khoản" opens on the profile.
export default function AccountPage() {
  redirect("/account/profile");
}
