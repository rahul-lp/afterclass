"use client";

import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import type { ReactNode } from "react";
import styles from "./dialog.module.css";

export const Dialog = DialogPrimitive.Root;
export const DialogTrigger = DialogPrimitive.Trigger;
export const DialogTitle = DialogPrimitive.Title;

export function DialogContent({ children, container }: { children: ReactNode; container: HTMLElement }) {
  return <DialogPrimitive.Portal container={container}>
    <DialogPrimitive.Overlay className={styles.overlay} />
    <DialogPrimitive.Content className={styles.content} aria-describedby={undefined}>
      {children}
      <DialogPrimitive.Close className={styles.close} aria-label="Close dialog">
        <X size={18} aria-hidden="true" />
      </DialogPrimitive.Close>
    </DialogPrimitive.Content>
  </DialogPrimitive.Portal>;
}
