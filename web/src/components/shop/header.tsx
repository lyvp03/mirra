import { LanguageSwitch } from "./language-switch";
import { Logo } from "./logo";

// Categories, search, account and cart join the header with their screens (roadmap C1-C4).
export function Header() {
  return (
    <header className="border-b border-border">
      <div className="container-page flex h-16 items-center justify-between">
        <Logo />
        <LanguageSwitch />
      </div>
    </header>
  );
}
