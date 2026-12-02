"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { AuthProvider } from "@/lib/auth/context";
import { CartProvider } from "@/lib/cart/context";
import { ChatProvider } from "@/lib/chat/context";
import { createQueryClient } from "@/lib/query-client";

export function Providers({ children }: { children: ReactNode }) {
  // One client per browser tab, never shared between server requests.
  const [client] = useState<QueryClient>(createQueryClient);
  return (
    <QueryClientProvider client={client}>
      <AuthProvider>
        <CartProvider>
          <ChatProvider>{children}</ChatProvider>
        </CartProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}
