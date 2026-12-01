import { AccountMenu } from "./account-menu";
import { Logo } from "./logo";

// Categories, search and cart join the header with their screens (roadmap C2-C4).
export function Header() {
  return (
    <header className="border-b border-border">
      <div className="container-page grid h-14 grid-cols-[1fr_auto_1fr] items-center md:flex md:h-16 md:justify-between">
        <span aria-hidden className="md:hidden" />
        <Logo />
        <div className="flex justify-end">
          <AccountMenu />
        </div>
      </div>
    </header>
  );
}
