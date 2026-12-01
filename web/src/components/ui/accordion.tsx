"use client";

import { Minus, Plus } from "lucide-react";
import { Accordion as Primitive } from "radix-ui";
import type { ReactNode } from "react";

type Section = { id: string; title: string; content: ReactNode };

/** Sections that open and close on their own; the first one starts open. */
export function Accordion({ sections }: { sections: Section[] }) {
  return (
    <Primitive.Root
      type="multiple"
      defaultValue={sections.slice(0, 1).map((section) => section.id)}
      className="border-t border-border"
    >
      {sections.map((section) => (
        <Primitive.Item key={section.id} value={section.id} className="border-b border-border">
          <Primitive.Header>
            <Primitive.Trigger className="group flex min-h-12 w-full items-center justify-between gap-3 text-left text-body">
              {section.title}
              <Plus aria-hidden className="size-4 shrink-0 group-data-[state=open]:hidden" />
              <Minus aria-hidden className="hidden size-4 shrink-0 group-data-[state=open]:block" />
            </Primitive.Trigger>
          </Primitive.Header>
          <Primitive.Content className="pb-3 text-small text-muted">
            {section.content}
          </Primitive.Content>
        </Primitive.Item>
      ))}
    </Primitive.Root>
  );
}
